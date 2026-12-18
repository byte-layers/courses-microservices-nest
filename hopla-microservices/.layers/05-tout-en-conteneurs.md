---
title: "05 - Tout en conteneurs : Compose trouve les services par leur nom"
description: "Construire une image par service avec un seul Dockerfile, décrire toute l'application dans Compose, et voir le DNS de Docker remplacer le registre : la découverte de services passe côté serveur."
---

Jusqu'ici, les services de Hopla tournent sur votre machine, chacun dans son terminal, et seuls les outils tiers (Kafka, Kong, Consul) sont dans des conteneurs. En production, on ne lance pas six terminaux : chaque service est une **image** Docker, et une plateforme d'exécution de conteneurs démarre les conteneurs, les relance, en ajoute : ici **Docker Compose**, en production un orchestrateur comme Swarm ou Kubernetes.

Cette plateforme fait aussi la **découverte de services**. Dans un réseau Compose, chaque service est joignable **par son nom** : `rides` appelle `pricing` à l'adresse `pricing`, et le **DNS de Docker** donne l'adresse du conteneur, ou de chaque exemplaire s'il y en a plusieurs. C'est la plateforme, et non plus chaque service, qui tient la liste des exemplaires : le code de `rides` n'interroge plus de registre, et Consul n'a plus de raison d'être. On parle de découverte **côté serveur** : sur Swarm ou Kubernetes, une seule adresse IP virtuelle, placée devant tous les exemplaires, choisit en plus l'exemplaire à chaque connexion ; Compose, lui, ne donne que les adresses des exemplaires, et on verra en 05.5 ce que ce manque change.

```mermaid
flowchart LR
  A[appli passager] -- "clé, port 28740" --> K[kong]
  subgraph réseau Compose
    K -- "http://gateway:28700" --> G[gateway]
    G -- "rides:28711" --> R[rides]
    R -- "pricing:28712" --> P[pricing]
    R -- "kafka:9094" --> KF[(kafka)]
    KF --> I[invoicing, notifications, analytics]
  end
```

**Cette étape est à écrire**, avec des indices et une solution pour chaque partie : un Dockerfile de référence est donné pour `pricing`, vous en tirez le Dockerfile de tous les services (05.3), puis vous écrivez dans Compose les services `pricing`, `rides` et `gateway` (05.4). Le reste est fourni.

Vous partez de votre projet de fin d'étape 04. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 04` (voir l'introduction du lab).

## 05.1 - Préparer le code pour les conteneurs

Cette section prépare le projet : tout y est fourni. Les services vont tourner dans des conteneurs, Compose les lancera : arrêtez ceux qui tournent sur votre machine (Ctrl+C dans chaque terminal de `pricing`, `rides` et `gateway`), puis arrêtez les conteneurs de l'étape 04 :

```exec
cd ~/byte-layers/microservices/hopla && docker compose down
```

**Retirer Consul.** Le DNS de Docker va trouver `pricing` : `rides` garde un client à adresse fixe, comme à l'étape 03, mais cette adresse sera un **nom**, `pricing`, donné par la variable `PRICING_HOST`. Quatre fichiers de `pricing` et de `rides` reviennent à leur état de la fin de l'étape 03, sans inscription ni recherche.

`apps/pricing/src/main.ts` ne s'inscrit plus :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/pricing/src/main.ts <<'EOF'
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { PricingModule } from './pricing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(PricingModule, {
  transport: Transport.TCP,
  options: {
    host: process.env.PRICING_HOST ?? '127.0.0.1',
    port: Number(process.env.PRICING_PORT ?? PORTS.pricing),
  },
});
await app.listen();
EOF
```

Même chose pour `rides`, dans `apps/rides/src/main.ts` :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/main.ts <<'EOF'
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { RidesModule } from './rides.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(RidesModule, {
  transport: Transport.TCP,
  options: {
    host: process.env.RIDES_HOST ?? '127.0.0.1',
    port: Number(process.env.RIDES_PORT ?? PORTS.rides),
  },
});
await app.listen();
EOF
```

`apps/rides/src/rides.module.ts` enregistre de nouveau `PRICING_CLIENT`, le client à adresse fixe :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/rides.module.ts <<'EOF'
import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { KAFKA, PORTS } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';
import { RidesService } from './rides.service.js';

@Module({
  imports: [
    ClientsModule.register([
      {
        name: 'PRICING_CLIENT',
        transport: Transport.TCP,
        options: {
          host: process.env.PRICING_HOST ?? '127.0.0.1',
          port: Number(process.env.PRICING_PORT ?? PORTS.pricing),
        },
      },
      {
        name: 'EVENTS_CLIENT',
        transport: Transport.KAFKA,
        options: {
          client: { clientId: 'rides', brokers: [...KAFKA.brokers] },
          producerOnlyMode: true,
        },
      },
    ]),
  ],
  controllers: [RidesController],
  providers: [RidesService],
})
export class RidesModule {}
EOF
```

`apps/rides/src/rides.service.ts` appelle `pricing` par ce client :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/rides.service.ts <<'EOF'
import { randomUUID } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import { type ClientProxy, RpcException } from '@nestjs/microservices';
import { catchError, lastValueFrom, throwError, timeout } from 'rxjs';
import { KAFKA, PRICING, type EstimateRequest, type RideCompleted, type PriceEstimate, type Ride, type RideRequest } from '@hopla/contracts';

@Injectable()
export class RidesService {
  private readonly rides = new Map<string, Ride>();

  constructor(
    @Inject('PRICING_CLIENT') private readonly pricing: ClientProxy,
    @Inject('EVENTS_CLIENT') private readonly events: ClientProxy,
  ) {}

  async request(data: RideRequest): Promise<Ride> {
    const estimate = await lastValueFrom(
      this.pricing.send<PriceEstimate, EstimateRequest>(PRICING.estimate, { distanceKm: data.distanceKm }).pipe(
        timeout(2000),
        catchError((err: unknown) => throwError(() => new RpcException(pricingFailure(err)))),
      ),
    );
    const ride: Ride = {
      ...data,
      id: randomUUID(),
      status: 'requested',
      priceCents: estimate.priceCents,
      requestedAt: new Date().toISOString(),
    };
    this.rides.set(ride.id, ride);
    return ride;
  }

  findOne(id: string): Ride {
    const ride = this.rides.get(id);
    if (!ride) throw new RpcException({ status: 404, message: `Course ${id} inconnue` });
    return ride;
  }

  complete(id: string): Ride {
    const ride = this.findOne(id);
    ride.status = 'completed';
    const event: RideCompleted = {
      rideId: ride.id,
      riderId: ride.riderId,
      priceCents: ride.priceCents,
      completedAt: new Date().toISOString(),
    };
    this.events.emit(KAFKA.rideEvents, { key: ride.id, value: event });
    return ride;
  }
}

// Traduit l'échec d'un appel à pricing en { status, message }.
function pricingFailure(err: unknown) {
  const e = err as { name?: string; code?: string; status?: number; message?: string };
  if (typeof e.status === 'number') return { status: e.status, message: e.message };
  if (e.name === 'TimeoutError') return { status: 504, message: 'pricing ne répond pas à temps' };
  return { status: 503, message: `pricing est injoignable (${e.code ?? e.message})` };
}
EOF
```

Plus rien dans le code n'appelle Consul : supprimez `pricing.client.ts` et la bibliothèque `@hopla/registry` :

```exec
cd ~/byte-layers/microservices/hopla && rm apps/rides/src/pricing.client.ts && rm -rf libs/registry
```

La bibliothèque est encore déclarée dans deux fichiers JSON, et la CLI de Nest sait créer une bibliothèque, pas la retirer. La commande `node -e` lit `nest-cli.json`, en retire le projet `registry`, et réécrit le fichier :

```exec
cd ~/byte-layers/microservices/hopla && node -e "
const fs = require('fs');
const cli = JSON.parse(fs.readFileSync('nest-cli.json', 'utf8'));
delete cli.projects.registry;
fs.writeFileSync('nest-cli.json', JSON.stringify(cli, null, 2) + '\n');
"
```

De même pour les deux chemins `@hopla/registry` de `tsconfig.json` :

```exec
cd ~/byte-layers/microservices/hopla && node -e "
const fs = require('fs');
const ts = JSON.parse(fs.readFileSync('tsconfig.json', 'utf8'));
delete ts.compilerOptions.paths['@hopla/registry'];
delete ts.compilerOptions.paths['@hopla/registry/*'];
fs.writeFileSync('tsconfig.json', JSON.stringify(ts, null, 2) + '\n');
"
```

**Quatre réglages pour le réseau Compose.** Dans `libs/contracts/src/index.ts`, l'adresse de Kafka se lit maintenant dans la variable `KAFKA_BROKERS` :

```exec
cd ~/byte-layers/microservices/hopla && sed -i.bak "s|brokers: \['127.0.0.1:28730'\],|brokers: (process.env.KAFKA_BROKERS ?? '127.0.0.1:28730').split(','),|" libs/contracts/src/index.ts && rm libs/contracts/src/index.ts.bak
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `sed -i.bak "s\|avant\|après\|" fichier` | remplacer `avant` par `après` dans le fichier, en gardant une copie `.bak` (la forme `-i.bak` marche sous macOS comme sous Linux) |
> | `\|` | le séparateur du remplacement, à la place du `/` habituel, qui gênerait dans une adresse comme `http://gateway:28700`, plus bas |
> | `\[`, `\]` | des crochets à prendre tels quels, pas comme un motif |
> | `rm ….bak` | supprimer la copie une fois le remplacement fait |

Pour savoir en 05.5 quel exemplaire a répondu, `apps/pricing/src/pricing.controller.ts` écrit maintenant dans le journal, à la place du port, le nom de la machine où `pricing` tourne (`hostname()` de Node.js). Dans un conteneur, c'est l'identifiant du conteneur, différent pour chaque exemplaire :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/pricing/src/pricing.controller.ts <<'EOF'
import { hostname } from 'node:os';
import { setTimeout as sleep } from 'node:timers/promises';
import { Controller, Logger } from '@nestjs/common';
import { MessagePattern, Payload } from '@nestjs/microservices';
import { PRICING, type EstimateRequest, type PriceEstimate } from '@hopla/contracts';
import { PricingService } from './pricing.service.js';

@Controller()
export class PricingController {
  private readonly logger = new Logger('pricing');

  constructor(private readonly pricingService: PricingService) {}

  @MessagePattern(PRICING.estimate)
  async estimate(@Payload() data: EstimateRequest): Promise<PriceEstimate> {
    this.logger.log(`estimation de ${data.distanceKm} km sur ${hostname()}`);
    await sleep(Number(process.env.PRICING_DELAY_MS ?? 0));
    return this.pricingService.estimate(data.distanceKm);
  }
}
EOF
```

Dans `ops/kong/kong.yml`, la même commande `sed` remplace l'adresse de la gateway par son nom de service, `gateway` :

```exec
cd ~/byte-layers/microservices/hopla && sed -i.bak 's|url: http://host.docker.internal:28700|url: http://gateway:28700|' ops/kong/kong.yml && rm ops/kong/kong.yml.bak
```

La gateway ne sera plus joignable directement : l'outil `tools/complete-rides.sh` passe par Kong, avec la clé de l'appli passager :

```exec
cd ~/byte-layers/microservices/hopla && cat > tools/complete-rides.sh <<'EOF'
#!/bin/sh
# Crée puis termine N courses par Kong (une par défaut), et affiche le temps de chaque fin de course.
# Usage : sh tools/complete-rides.sh [N]
KONG=http://127.0.0.1:28740
KEY='apikey: passenger-app-key'
for i in $(seq 1 "${1:-1}"); do
  ID=$(curl -s -X POST "$KONG/rides" -H "$KEY" -H 'Content-Type: application/json' \
    -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}' \
    | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
  curl -s -o /dev/null -w "course $ID terminée : %{http_code} en %{time_total} s\n" -X POST "$KONG/rides/$ID/complete" -H "$KEY"
done
EOF
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
[ -d libs/registry ] && { echo "libs/registry existe encore : relancez le bloc qui la supprime."; exit 1; }
grep -q 'KAFKA_BROKERS' libs/contracts/src/index.ts || { echo "libs/contracts/src/index.ts ne lit pas KAFKA_BROKERS : relancez le bloc qui modifie ce fichier."; exit 1; }
grep -q 'http://gateway:28700' ops/kong/kong.yml || { echo "kong.yml ne joint pas la gateway par son nom : relancez le bloc qui modifie ce fichier."; exit 1; }
npx tsc --noEmit -p tsconfig.json || { echo "Le projet ne compile pas : lisez les erreurs ci-dessus."; exit 1; }
echo "Le code est prêt pour les conteneurs."
```

## 05.2 - Construire l'image de pricing

<!-- goal: create, run -->

Une image contient tout ce qu'il faut pour lancer un service : Node.js, les dépendances, le code construit. On va d'abord écrire celle de `pricing`, qui servira de **modèle** aux autres, et la lancer seule.

Le fichier `.dockerignore` liste ce que Docker ne doit pas copier dans l'image, c'est-à-dire les dépendances installées sur votre machine, le code déjà construit et l'historique Git :

```exec
cd ~/byte-layers/microservices/hopla && cat > .dockerignore <<'EOF'
node_modules
dist
.git
EOF
```

Le `Dockerfile` décrit l'image en **deux étapes** (*multi-stage*) :

```exec
cd ~/byte-layers/microservices/hopla && cat > Dockerfile <<'EOF'
# L'image de pricing : docker build -t hopla/pricing .
# 1. Construire : toutes les dépendances, puis le code d'un seul service.
FROM node:24.24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npx nest build pricing

# 2. Exécuter : les seules dépendances de production, et le code construit.
FROM node:24.24-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY package.json package-lock.json ./
RUN npm ci --omit=dev
COPY --from=build /app/dist/apps/pricing ./dist
USER node
CMD ["node", "dist/main.js"]
EOF
```

| Instruction | Rôle |
|---|---|
| `FROM node:24.24-alpine AS build` | la première étape, `build`, part d'une image Node.js 24 légère (Alpine Linux), en version figée |
| `COPY package.json package-lock.json ./` puis `RUN npm ci` | installer toutes les dépendances, outils de construction compris ; copiées avant le code, elles forment une **couche** que Docker garde en cache tant que ces deux fichiers ne changent pas |
| `COPY . .` puis `RUN npx nest build pricing` | copier le code et construire `pricing` : `dist/apps/pricing/main.js`, qui embarque aussi `@hopla/contracts` |
| le second `FROM node:24.24-alpine` | l'image finale repart d'une image Node.js neuve : rien de l'étape `build` n'y entre, sauf ce qu'on copie |
| `RUN npm ci --omit=dev` | les seules dépendances de production : celles que `main.js` importe à l'exécution (`@nestjs/core`, `kafkajs`…) |
| `COPY --from=build …` | prendre le code construit dans l'étape `build` |
| `USER node` | lancer le service avec l'utilisateur `node` de l'image, pas `root` |
| `CMD ["node", "dist/main.js"]` | la commande que lance le conteneur |

Construisez l'image. La première construction télécharge l'image de Node.js et les dépendances : comptez quelques minutes.

```exec
cd ~/byte-layers/microservices/hopla && docker build -t hopla/pricing .
```

Lancez-la seule, en publiant son port sur votre machine, et envoyez-lui un message avec l'outil `tools/tcp.mjs` de l'étape 00 :

```exec
cd ~/byte-layers/microservices/hopla && docker run -d --rm --name pricing-test -e PRICING_HOST=0.0.0.0 -p 127.0.0.1:28712:28712 hopla/pricing && until docker logs pricing-test 2>&1 | grep -q 'successfully started'; do sleep 1; done && node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":4}'
```

| Option | Rôle |
|---|---|
| `-d --rm` | lancer en arrière-plan, et supprimer le conteneur quand il s'arrête |
| `-e PRICING_HOST=0.0.0.0` | écouter sur toutes les interfaces du conteneur : `127.0.0.1` n'y serait joignable que depuis le conteneur lui-même |
| `-p 127.0.0.1:28712:28712` | publier le port 28712 du conteneur sur le port 28712 de votre machine |
| `until docker logs … \| grep -q 'successfully started'; do sleep 1; done` | attendre que le journal du conteneur annonce le démarrage de Nest : Docker accepte les connexions sur le port publié avant que le service écoute |

`pricing` répond, depuis son conteneur : `reçu : …{"distanceKm":4,"priceCents":730,"currency":"EUR"}…`. Arrêtez ce conteneur d'essai :

```exec
docker stop pricing-test
```

```verify
docker image inspect hopla/pricing >/dev/null 2>&1 || { echo "L'image hopla/pricing n'existe pas : relancez docker build -t hopla/pricing ."; exit 1; }
docker ps --format '{{.Names}}' | grep -qx pricing-test && { echo "Le conteneur pricing-test tourne encore : docker stop pricing-test."; exit 1; }
echo "L'image de pricing est construite."
```

📖 [Les constructions en plusieurs étapes](https://docs.docker.com/build/building/multi-stage/), [l'image Docker de Node.js](https://hub.docker.com/_/node).

## 05.3 - À écrire : construire tous les services avec un seul Dockerfile

<!-- goal: configure, create -->

Les six services de Hopla (`pricing`, `rides`, `gateway`, `invoicing`, `notifications`, `analytics`) se construisent de la même façon : seul le nom passé à `nest build`, et le dossier copié depuis `dist/apps/`, changent. Plutôt que six Dockerfile presque identiques, on en écrit **un seul**, qui reçoit le nom du service à la construction.

🚧 **À écrire** : modifiez le `Dockerfile` pour qu'il construise le service dont le nom arrive dans un **argument de construction** `APP`, déclaré par l'instruction `ARG APP` et lu par `${APP}`. Puis construisez l'image de `rides` :

```exec
cd ~/byte-layers/microservices/hopla && docker build --build-arg APP=rides -t hopla/rides .
```

📖 [L'instruction `ARG`](https://docs.docker.com/reference/dockerfile/#arg), [`--build-arg`](https://docs.docker.com/reference/cli/docker/buildx/build/#build-arg).

```hint
Dans le Dockerfile de `pricing`, deux instructions nomment le service : `RUN npx nest build pricing` et `COPY --from=build /app/dist/apps/pricing ./dist`. C'est là qu'il faut `${APP}`. Un `ARG` ne vaut que dans l'étape de construction où il est déclaré (le bloc qui commence par `FROM`) : il en faut un dans chacune des deux. Placez-les **après** `RUN npm ci` et `RUN npm ci --omit=dev` : une valeur d'argument différente invalide le cache à partir de l'instruction qui le déclare, et les six images partageront ainsi les couches de dépendances.
```

````solution
`Dockerfile` :

```dockerfile
# Une image par service : docker build --build-arg APP=<service> -t hopla/<service> .
# 1. Construire : toutes les dépendances, puis le code d'un seul service.
FROM node:24.24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG APP
RUN npx nest build ${APP}

# 2. Exécuter : les seules dépendances de production, et le code construit.
FROM node:24.24-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY package.json package-lock.json ./
RUN npm ci --omit=dev
ARG APP
COPY --from=build /app/dist/apps/${APP} ./dist
USER node
CMD ["node", "dist/main.js"]
```
````

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'ARG APP' Dockerfile || { echo "Le Dockerfile ne déclare pas d'argument APP."; exit 1; }
grep -q 'nest build pricing' Dockerfile && { echo "Le Dockerfile construit encore pricing en dur : remplacez par \${APP}."; exit 1; }
docker image inspect hopla/rides >/dev/null 2>&1 || { echo "L'image hopla/rides n'existe pas : relancez docker build --build-arg APP=rides -t hopla/rides ."; exit 1; }
docker run --rm hopla/rides ls dist | grep -q main.js || { echo "L'image hopla/rides ne contient pas dist/main.js."; exit 1; }
echo "Un seul Dockerfile construit chaque service."
```

## 05.4 - À écrire : décrire toute l'application dans Compose

<!-- goal: configure, connect, run -->

Les six services doivent maintenant tourner ensemble, dans un même réseau. Compose construit chaque image avec le `Dockerfile` et l'argument `APP`, et démarre les conteneurs **dans l'ordre** : un service ne démarre que lorsque ceux dont il dépend sont prêts.

Le bloc suivant réécrit `compose.yaml` : Kafka, la création du topic, Kong et les trois services qui lisent Kafka sont écrits ; `pricing`, `rides` et `gateway` sont à écrire.

```exec
cd ~/byte-layers/microservices/hopla && cat > compose.yaml <<'EOF'
name: hopla

services:
  kafka:
    image: apache/kafka:4.4.0
    hostname: kafka
    environment:
      KAFKA_NODE_ID: 1
      KAFKA_PROCESS_ROLES: broker,controller
      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@kafka:9093
      KAFKA_LISTENERS: HOST://:9092,DOCKER://:9094,CONTROLLER://:9093
      KAFKA_ADVERTISED_LISTENERS: HOST://127.0.0.1:28730,DOCKER://kafka:9094
      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: HOST:PLAINTEXT,DOCKER:PLAINTEXT,CONTROLLER:PLAINTEXT
      KAFKA_CONTROLLER_LISTENER_NAMES: CONTROLLER
      KAFKA_INTER_BROKER_LISTENER_NAME: DOCKER
      KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_MIN_ISR: 1
      KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS: 0
      KAFKA_AUTO_CREATE_TOPICS_ENABLE: "false"
      KAFKA_LOG_DIRS: /var/lib/kafka/data
    volumes:
      - kafka-data:/var/lib/kafka/data
    healthcheck:
      test: ["CMD", "/opt/kafka/bin/kafka-topics.sh", "--bootstrap-server", "kafka:9094", "--list"]
      interval: 5s
      timeout: 10s
      retries: 20

  kafka-init:
    image: apache/kafka:4.4.0
    command: /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --create --if-not-exists --topic ride-events --partitions 3
    depends_on:
      kafka:
        condition: service_healthy

  pricing:
    # 🚧 À écrire : build (avec l'argument APP), environment, healthcheck

  rides:
    # 🚧 À écrire : build (avec l'argument APP), environment, healthcheck, depends_on

  gateway:
    # 🚧 À écrire : build (avec l'argument APP), environment, healthcheck, depends_on

  invoicing:
    build:
      context: .
      args:
        APP: invoicing
    environment:
      KAFKA_BROKERS: kafka:9094
    depends_on:
      kafka-init:
        condition: service_completed_successfully

  notifications:
    build:
      context: .
      args:
        APP: notifications
    environment:
      KAFKA_BROKERS: kafka:9094
    depends_on:
      kafka-init:
        condition: service_completed_successfully

  analytics:
    build:
      context: .
      args:
        APP: analytics
    environment:
      KAFKA_BROKERS: kafka:9094
    depends_on:
      kafka-init:
        condition: service_completed_successfully

  kong:
    image: kong:3.9.5
    environment:
      KONG_DATABASE: "off"
      KONG_DECLARATIVE_CONFIG: /kong/kong.yml
      KONG_PROXY_LISTEN: 0.0.0.0:8000
      KONG_ADMIN_LISTEN: 0.0.0.0:8001
      KONG_ADMIN_GUI_LISTEN: 0.0.0.0:8002
      KONG_ADMIN_GUI_API_URL: http://127.0.0.1:28741
    ports:
      - "127.0.0.1:28740:8000"
      - "127.0.0.1:28741:8001"
      - "127.0.0.1:28742:8002"
    volumes:
      - ./ops/kong:/kong:ro
    depends_on:
      gateway:
        condition: service_healthy

volumes:
  kafka-data:
EOF
```

Ce qui change par rapport à l'étape 04 :

| Élément | Rôle |
|---|---|
| plus de `consul` | le DNS de Docker le remplace |
| `kafka` sans `ports` | Kafka n'est plus joignable depuis votre machine, seulement depuis le réseau Compose, à `kafka:9094` |
| `healthcheck` de `kafka` | Kafka est **prêt** quand il répond à `kafka-topics.sh --list` |
| `kafka-init` | un conteneur qui crée le topic `ride-events` puis s'arrête ; `--if-not-exists` le rend rejouable |
| `depends_on` avec `condition` | `service_healthy` : attendre que le healthcheck passe ; `service_completed_successfully` : attendre qu'un conteneur ait fini sans erreur |
| `kong` sans `extra_hosts` | Kong joint la gateway par son nom, dans le réseau Compose ; c'est le **seul** service publié sur votre machine |

🚧 **À écrire** : les services `pricing`, `rides` et `gateway`, sur le modèle d'`invoicing`. Écrivez d'abord `pricing` en vous aidant de la liste et de l'indice ; `rides` et `gateway` suivent le même motif, avec moins d'aide. Chacun a :

- un `build` avec `context: .` et l'argument `APP` ;
- un `environment` : l'adresse d'écoute, `0.0.0.0`, dans la variable du service (`PRICING_HOST` pour `pricing`, `RIDES_HOST` pour `rides`, `GATEWAY_HOST` pour `gateway`) ; pour `rides`, en plus, `KAFKA_BROKERS`, et `PRICING_HOST` pour l'adresse de `pricing`, par son **nom** ; pour `gateway`, `RIDES_HOST` pour l'adresse de `rides` ;
- un `healthcheck` qui ouvre une connexion TCP sur le port du service (28712 pour `pricing`, 28711 pour `rides`, 28700 pour `gateway`) ; un test TCP, car `pricing` et `rides` ne parlent pas HTTP ; la commande est en Node.js, car l'image Alpine n'a pas `curl` :

```text
["CMD", "node", "-e", "require('net').connect(28712, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))"]
```

- pour `rides` et `gateway`, un `depends_on` : `rides` attend que `pricing` soit en bonne santé et que `kafka-init` ait créé le topic `ride-events` ; `gateway` attend que `rides` soit en bonne santé.

Puis construisez les images et démarrez tout. `--remove-orphans` supprime le conteneur `consul` de l'étape 04, que `compose.yaml` ne décrit plus ; `--wait` rend la main quand tous les services sont démarrés et en bonne santé, Kong compris (comptez une à deux minutes) :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --build --remove-orphans --wait
```

📖 [Les healthchecks dans Compose](https://docs.docker.com/reference/compose-file/services/#healthcheck), [`depends_on`](https://docs.docker.com/reference/compose-file/services/#depends_on), [le réseau de Compose](https://docs.docker.com/compose/how-tos/networking/).

```hint
Dans le conteneur `rides`, `RIDES_HOST: 0.0.0.0` dit où écouter, et `PRICING_HOST: pricing` où joindre `pricing` : chaque conteneur a ses propres variables. Pour le healthcheck, remplacez 28712 par le port du service, et ajoutez `interval: 5s` : sans lui, Docker attend 30 secondes entre deux tests, et chaque démarrage s'allonge. Un `depends_on` avec condition s'écrit `pricing:` puis, en dessous, `condition: service_healthy`. Si un service reste `unhealthy`, lisez ses journaux : `docker compose logs rides`.
```

````solution
`compose.yaml`, les trois services (à leur place, entre `kafka-init` et `invoicing`) :

```yaml
  pricing:
    build:
      context: .
      args:
        APP: pricing
    environment:
      PRICING_HOST: 0.0.0.0
    healthcheck:
      test: ["CMD", "node", "-e", "require('net').connect(28712, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))"]
      interval: 5s
      retries: 10
  rides:
    build:
      context: .
      args:
        APP: rides
    environment:
      KAFKA_BROKERS: kafka:9094
      RIDES_HOST: 0.0.0.0
      PRICING_HOST: pricing
    healthcheck:
      test: ["CMD", "node", "-e", "require('net').connect(28711, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))"]
      interval: 5s
      retries: 10
    depends_on:
      pricing:
        condition: service_healthy
      kafka-init:
        condition: service_completed_successfully
  gateway:
    build:
      context: .
      args:
        APP: gateway
    environment:
      GATEWAY_HOST: 0.0.0.0
      RIDES_HOST: rides
    healthcheck:
      test: ["CMD", "node", "-e", "require('net').connect(28700, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))"]
      interval: 5s
      retries: 10
    depends_on:
      rides:
        condition: service_healthy
```
````

Demandez puis terminez une course **par Kong**, avec l'outil `tools/complete-rides.sh`, et lisez la fin du journal d'`invoicing` :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh && sleep 3 && docker compose logs invoicing --tail 2
```

`course … terminée : 201`, et le journal d'`invoicing` affiche sa facture : la chaîne qui va de Kong à `pricing` en passant par la gateway et `rides`, puis de `rides` à `invoicing` par Kafka, tourne entièrement dans des conteneurs. La gateway, elle, n'est plus joignable directement : `curl http://127.0.0.1:28700/rides/x` échoue, seul Kong est ouvert.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
for s in kafka pricing rides gateway kong invoicing notifications analytics; do docker compose ps --services --status running 2>/dev/null | grep -qx $s || { echo "Le service $s ne tourne pas : lisez docker compose logs $s."; exit 1; }; done
for s in pricing rides gateway; do h=$(docker inspect -f '{{.State.Health.Status}}' $(docker compose ps -q $s | head -1) 2>/dev/null); [ "$h" = healthy ] || { echo "Le service $s est « $h », pas healthy : vérifiez son healthcheck et lisez docker compose logs $s."; exit 1; }; done
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
[ "$code" = 201 ] || { echo "Une demande de course par Kong répond $code au lieu de 201."; exit 1; }
curl -s -o /dev/null --max-time 2 http://127.0.0.1:28700/rides/x && { echo "La gateway répond encore sur le port 28700 de votre machine : un service local tourne-t-il encore, ou gateway a-t-il des ports ?"; exit 1; }
echo "Toute l'application tourne dans Compose, derrière Kong."
```

## 05.5 - Lancer trois exemplaires de pricing 🧪

<!-- goal: observe -->

Avec Compose, ajouter des exemplaires est une option : `--scale`. Lancez-en trois :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --scale pricing=3
```

Le nom `pricing` désigne maintenant trois conteneurs. Demandez au DNS de Docker, depuis le conteneur `rides`, les adresses derrière ce nom :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec rides node -e "require('dns').promises.lookup('pricing', { all: true }).then(console.log)"
```

Trois adresses : le DNS **trouve** les trois exemplaires, sans registre ni code. Demandez six courses, puis regardez quels conteneurs ont fait les estimations :

```exec
for i in 1 2 3 4 5 6; do curl -s -o /dev/null -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'; done; cd ~/byte-layers/microservices/hopla && docker compose logs pricing --since 30s | grep estimation
```

Compose commence chaque ligne du journal par le nom du conteneur : les six lignes commencent par `pricing-1`, **un seul** exemplaire a travaillé. Le client TCP de Nest ouvre **une** connexion à `pricing` au premier appel, et la garde : le DNS n'est interrogé qu'à cette ouverture. Arrêtez le conteneur `hopla-pricing-1` (Compose nomme ses conteneurs projet-service-numéro), puis redemandez six courses :

```exec
docker stop hopla-pricing-1 && t=$(date +%s) && for i in 1 2 3 4 5 6; do curl -s -o /dev/null -w '%{http_code} ' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'; done; echo; cd ~/byte-layers/microservices/hopla && docker compose logs pricing --since $t | grep estimation
```

`docker stop` affiche le nom du conteneur arrêté ; `t=$(date +%s)` retient l'heure de l'arrêt, pour ne lire ensuite que les journaux écrits après. Six `201` : la connexion vers `pricing-1` s'est fermée avec lui, `rides` en a ouvert une autre, le DNS donne un exemplaire vivant, et les estimations viennent maintenant de `pricing-2` ou de `pricing-3`, d'un seul des deux.

> ⚖️ **Trouver n'est pas répartir.** Le DNS trouve les exemplaires, mais avec une connexion gardée ouverte, un seul travaille. Pour répartir la charge, il faut répartir **les appels**, pas les connexions : un répartiteur devant les exemplaires, ou un protocole où chaque requête peut partir ailleurs (HTTP, gRPC avec un répartiteur côté client). Le tourniquet de l'étape 04, dans `rides`, répartissait les appels de cette façon : un exemplaire différent à chaque appel.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
n=$(docker compose ps -q pricing 2>/dev/null | wc -l | tr -d ' ')
[ "$n" -ge 2 ] || { echo "On attend au moins deux conteneurs pricing (docker compose up -d --scale pricing=3), on en trouve $n."; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
[ "$code" = 201 ] || { echo "Une demande de course répond $code au lieu de 201."; exit 1; }
echo "Plusieurs exemplaires de pricing, et les courses passent."
```

## 05.6 - Comparer la découverte par registre et par DNS

<!-- goal: observe -->

Repassez `pricing` à un seul exemplaire :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --scale pricing=1
```

La découverte de services côté client (étape 04) et côté serveur (cette étape), côte à côte :

| | Côté client (étape 04, Consul) | Côté serveur (étape 05, DNS de Docker) |
|---|---|---|
| qui tient la liste | un registre, Consul | la plateforme, ici Compose |
| qui s'inscrit | chaque service, dans son code | personne : la plateforme connaît ses conteneurs |
| qui choisit l'exemplaire | l'appelant, `rides` | le DNS donne les adresses ; le client TCP garde une connexion vers une seule d'entre elles |
| code dans les services | inscription, signal de vie, recherche | aucun : une adresse par **nom** |
| où on rencontre ce modèle | machines virtuelles, services hors conteneurs | Compose, et les orchestrateurs de conteneurs comme Swarm ou Kubernetes |

## 05.7 - Committer l'étape

Committez votre travail dans Git :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 05 : tout en conteneurs, découverte par le DNS"
```

Pour arrêter l'application : `docker compose stop` ; pour la relancer : `docker compose up -d`.

## Récap

- Une **image** par service, construite par un seul `Dockerfile` en deux étapes (*multi-stage*), qui reçoit le nom du service dans un argument `APP`. Les dépendances, copiées avant le code, restent en **cache**.
- **Compose** décrit toute l'application : chaque service, son environnement, son **healthcheck**, et l'ordre de démarrage (`depends_on` avec `condition`). Seul Kong est publié.
- Dans le réseau Compose, chaque service est joignable **par son nom** : le **DNS de Docker** fait la découverte, **côté serveur**, sans registre ni code.
- `--scale` ajoute des exemplaires que le DNS trouve ; mais une connexion TCP gardée ouverte envoie tout au même : **trouver n'est pas répartir**.

L'étape suivante fait savoir **qui** appelle : un jeton par utilisateur, vérifié à la porte, avec Keycloak.
