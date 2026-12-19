---
title: "04 - Trouver un service sans adresse écrite en dur : la découverte avec Consul"
description: "Inscrire chaque exemplaire de pricing dans un registre, Consul, avec un signal de vie ; faire trouver pricing à rides par ce registre, répartir les appels entre deux exemplaires, voir ce qui se passe quand l'un d'eux s'arrête, et choisir par la configuration d'utiliser Consul ou non."
---

Le samedi soir, les demandes de course affluent, et un seul exemplaire de `pricing` ne suffit plus : Hopla en lance un **second**, sur un autre port. Mais `rides` ne connaît qu'une adresse, `127.0.0.1:28712`, écrite dans son code : le second exemplaire ne recevrait jamais rien. Et si le premier s'arrête, `rides` continue de l'appeler.

Il faut un **registre** : un annuaire où chaque exemplaire **s'inscrit** en démarrant, et que `rides` **consulte** avant chaque appel. C'est la **découverte de services**. Ici, le registre est **Consul**, et c'est `rides` qui le consulte et choisit l'exemplaire : la découverte se fait **côté client**.

```mermaid
flowchart LR
  P1[pricing :28712] -- "s'inscrit, signal de vie" --> C[(Consul)]
  P2[pricing :28713] -- "s'inscrit, signal de vie" --> C
  R[rides] -- "qui est en bonne santé ?" --> C
  R -- "TCP, un appel sur deux" --> P1
  R -- TCP --> P2
```

Pour savoir qu'un exemplaire est **en bonne santé**, Consul attend de lui un **signal de vie** régulier : c'est un *health check* de type **TTL** (*time to live*). Sans signal pendant 10 secondes, l'exemplaire passe en état **critique**, et Consul ne le donne plus.

Un projet tourne rarement dans une seule situation : sur la machine d'un développeur, dans des conteneurs, en production. Le code va donc prévoir **deux cas**, avec et sans Consul, et une variable d'environnement, `CONSUL_URL`, choisira : présente, les services passent par Consul ; absente, `rides` garde l'adresse fixe de l'étape 03.

**Cette étape est donnée** : le code qui parle à Consul est fourni, prêt à copier. Vous le lancez, vous l'expérimentez (🧪), et vous inscrivez vous-même `rides` à la section 04.6.

Vous partez de votre projet de fin d'étape 03. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 03` (voir l'introduction du lab). `pricing`, `rides` et `gateway` doivent tourner, chacun dans son terminal, et Kafka et Kong aussi (`docker compose up -d`) ; sur un Kafka neuf, recréez le topic avec le bloc de la section 02.2.

## 04.1 - Lancer Consul

<!-- goal: run -->

On va lancer Consul dans un conteneur, à côté de Kafka et de Kong. Ce contrôle vérifie d'abord que Docker répond et que Kong relaie toujours vers la gateway :

```verify
docker info >/dev/null 2>&1 || { echo "Docker ne répond pas : lancez Docker Desktop (ou le service docker), puis réessayez."; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -H 'apikey: passenger-app-key' http://127.0.0.1:28740/rides/x)
[ "$code" = 404 ] || { echo "Par Kong, on attend 404 (course inconnue) et on reçoit $code : Kong (docker compose up -d) et la gateway tournent-ils ?"; exit 1; }
echo "Docker, Kong et la gateway sont prêts."
```

Le bloc suivant réécrit `compose.yaml` : il garde Kafka et Kong, et ajoute Consul.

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
    ports:
      - "127.0.0.1:28730:9092"
    volumes:
      - kafka-data:/var/lib/kafka/data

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
    extra_hosts:
      - host.docker.internal:host-gateway
    volumes:
      - ./ops/kong:/kong:ro

  consul:
    image: hashicorp/consul:2.1.1
    command: agent -dev -client=0.0.0.0
    ports:
      - "127.0.0.1:28750:8500"

volumes:
  kafka-data:
EOF
```

| Réglage | Rôle |
|---|---|
| `hashicorp/consul:2.1.1` | l'image officielle de Consul, en version figée |
| `agent -dev` | un agent Consul seul, en mode **développement** : tout en mémoire, rien à configurer ; il perd ses inscriptions quand il s'arrête |
| `-client=0.0.0.0` | accepter les appels venus de l'extérieur du conteneur, donc de vos services |
| port 28750 | l'**API HTTP** de Consul, où les services s'inscrivent, et son **interface web** |

`docker compose up -d` démarre Consul ; Kafka et Kong, déjà lancés, ne bougent pas :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d
```

Ouvrez [http://localhost:28750](http://localhost:28750) : l'interface de Consul liste ses **Services**. Pour l'instant, la liste n'a qu'une ligne, `consul` : Consul s'inscrit lui-même comme service.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose ps --services --status running 2>/dev/null | grep -qx consul || { echo "Le conteneur consul ne tourne pas : lisez docker compose logs consul."; exit 1; }
curl -s http://127.0.0.1:28750/v1/status/leader | grep -q 8300 || { echo "Consul ne répond pas sur le port 28750 : attendez quelques secondes, ou lisez docker compose logs consul."; exit 1; }
echo "Consul répond sur le port 28750."
```

📖 [L'image Docker de Consul](https://hub.docker.com/r/hashicorp/consul).

## 04.2 - Créer une bibliothèque pour parler à Consul

<!-- goal: create -->

`pricing` va s'inscrire et `rides` va chercher : deux services ont besoin de parler à Consul. Comme les contrats à l'étape 00, ce code commun va dans une **bibliothèque** du monorepo. Créez-la avec la CLI de Nest :

```exec
cd ~/byte-layers/microservices/hopla && npx nest g lib registry --prefix @hopla
```

La CLI crée `libs/registry/` et déclare le nom `@hopla/registry` dans `tsconfig.json`. Elle y met aussi un module et un service d'exemple, dont on n'a pas besoin : Consul répond à de simples requêtes HTTP, deux fonctions suffisent : `register` pour s'inscrire, `resolve` pour chercher. Retirez ces fichiers d'exemple :

```exec
cd ~/byte-layers/microservices/hopla && rm libs/registry/src/registry.*
```

Les deux fonctions vont dans `libs/registry/src/consul.ts`. Sans adresse de Consul, s'inscrire ne fait rien, et chercher rend l'adresse fixe donnée par l'appelant :

```exec
cd ~/byte-layers/microservices/hopla && cat > libs/registry/src/consul.ts <<'EOF'
import { Logger } from '@nestjs/common';

// Inscription dans Consul et recherche des exemplaires en bonne santé, par son API HTTP.
// Sans CONSUL_URL, Consul n'est pas utilisé : rien à inscrire, et l'adresse fixe de l'appelant sert de réponse.
const CONSUL_URL = process.env.CONSUL_URL;
new Logger('registry').log(CONSUL_URL ? `Consul : ${CONSUL_URL}` : 'sans Consul : adresse fixe');

export interface Instance {
  host: string;
  port: number;
}

async function consul(method: 'GET' | 'PUT', path: string, body?: unknown): Promise<unknown> {
  const res = await fetch(`${CONSUL_URL}${path}`, {
    method,
    headers: body ? { 'content-type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`Consul ${method} ${path} : ${res.status} ${await res.text()}`);
  const text = await res.text();
  return text ? JSON.parse(text) : undefined;
}

// Inscrit un exemplaire, puis envoie son signal de vie toutes les 3 s ; renvoie la fonction qui le désinscrit.
export async function register(name: string, host: string, port: number): Promise<() => Promise<void>> {
  if (!CONSUL_URL) return async () => undefined;

  const id = `${name}-${port}`;
  const checkId = `${id}-ttl`;
  await consul('PUT', '/v1/agent/service/register', {
    ID: id,
    Name: name,
    Address: host,
    Port: port,
    Check: { CheckID: checkId, TTL: '10s', DeregisterCriticalServiceAfter: '1m' },
  });
  const heartbeat = () => consul('PUT', `/v1/agent/check/pass/${checkId}`).catch(() => undefined);
  await heartbeat();
  const timer = setInterval(heartbeat, 3000);
  return async () => {
    clearInterval(timer);
    await consul('PUT', `/v1/agent/service/deregister/${id}`).catch(() => undefined);
  };
}

// Les exemplaires d'un service dont le health check passe ; sans Consul, l'adresse fixe donnée par l'appelant.
export async function resolve(name: string, fixed: Instance): Promise<Instance[]> {
  if (!CONSUL_URL) return [fixed];

  const entries = (await consul('GET', `/v1/health/service/${name}?passing`)) as { Service: { Address: string; Port: number } }[];
  return entries.map((e) => ({ host: e.Service.Address, port: e.Service.Port }));
}
EOF
```

| Élément | Ce qu'il fait | API de Consul |
|---|---|---|
| `CONSUL_URL` | l'adresse de Consul, lue dans l'environnement, **sans valeur par défaut** ; au démarrage, une ligne `[registry]` du journal dit quel cas s'applique | |
| `register(name, host, port)` | inscrit un exemplaire, nommé `<service>-<port>`, avec un health check TTL de 10 s | `PUT /v1/agent/service/register` |
| le minuteur dans `register` | envoie le signal de vie toutes les 3 s | `PUT /v1/agent/check/pass/<check>` |
| la fonction renvoyée par `register` | arrête le signal et désinscrit l'exemplaire | `PUT /v1/agent/service/deregister/<id>` |
| `resolve(name, fixed)` | renvoie les exemplaires d'un service dont le health check passe ; sans Consul, une liste d'une seule adresse, `fixed` | `GET /v1/health/service/<nom>?passing` |

`DeregisterCriticalServiceAfter: '1m'` demande à Consul d'effacer un exemplaire resté critique plus d'une minute. Pourquoi un signal de vie, et pas Consul qui appelle le service pour vérifier ? Consul vérifierait l'adresse que le service inscrit, `127.0.0.1` ; or, dans le conteneur de Consul, `127.0.0.1` désigne le conteneur lui-même. Le service, lui, joint Consul sans peine.

`libs/registry/src/index.ts` est le point d'entrée de la bibliothèque, ce qu'un service importe avec `@hopla/registry`. Il exporte les deux fonctions :

```exec
cd ~/byte-layers/microservices/hopla && cat > libs/registry/src/index.ts <<'EOF'
export * from './consul.js';
EOF
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
[ -f libs/registry/src/consul.ts ] || { echo "libs/registry/src/consul.ts n'existe pas : relancez les blocs de cette section."; exit 1; }
grep -q '"@hopla/registry"' tsconfig.json || { echo "tsconfig.json ne déclare pas @hopla/registry : relancez npx nest g lib registry --prefix @hopla."; exit 1; }
npx tsc --noEmit -p libs/registry/tsconfig.lib.json || { echo "Le projet ne compile pas : lisez les erreurs ci-dessus."; exit 1; }
echo "La bibliothèque @hopla/registry est prête."
```

📖 [Inscrire un service par l'API de l'agent](https://developer.hashicorp.com/consul/api-docs/agent/service), [les health checks TTL](https://developer.hashicorp.com/consul/docs/register/health-check/vm#ttl-checks).

## 04.3 - Inscrire pricing, puis lancer un second exemplaire

<!-- goal: configure, run -->

Les services lancés sur votre machine vont utiliser Consul. Un **fichier d'environnement** le leur dira, `config/local.env` :

```exec
cd ~/byte-layers/microservices/hopla && mkdir -p config && cat > config/local.env <<'EOF'
# Les services lancés sur votre machine : nest start <service> --env-file config/local.env
CONSUL_URL=http://127.0.0.1:28750
EOF
```

`pricing` s'inscrit une fois qu'il écoute, et se désinscrit quand on l'arrête. Son `main.ts` devient (son terminal peut afficher une erreur d'ici à sa relance, plus bas) :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/pricing/src/main.ts <<'EOF'
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { register } from '@hopla/registry';
import { PricingModule } from './pricing.module.js';

const host = process.env.PRICING_HOST ?? '127.0.0.1';
const port = Number(process.env.PRICING_PORT ?? PORTS.pricing);

const app = await NestFactory.createMicroservice<MicroserviceOptions>(PricingModule, {
  transport: Transport.TCP,
  options: { host, port },
});
await app.listen();

const deregister = await register('pricing', host, port);
// Ctrl+C : se désinscrire de Consul avant de s'arrêter. Le signal d'arrêt arrive deux fois (du terminal, puis relayé
// par la CLI Nest) : on ne s'arrête qu'une fois.
let stopping = false;
const stop = async () => {
  if (stopping) return;
  stopping = true;
  await deregister();
  await app.close();
  process.exit(0);
};
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
EOF
```

| Ligne | Rôle |
|---|---|
| `host`, `port` | lus une fois, puis utilisés à deux endroits : pour écouter, et pour dire à Consul où joindre cet exemplaire |
| `register('pricing', host, port)` | l'inscription, après `app.listen()` : on ne s'annonce qu'une fois prêt à répondre |
| `stop`, sur `SIGINT` et `SIGTERM` | les signaux d'arrêt, envoyés par Ctrl+C et par le système : se désinscrire **avant** de s'arrêter, pour que Consul ne donne plus cet exemplaire |
| `stopping` | Ctrl+C envoie le signal d'arrêt deux fois : du terminal, puis relayé par la CLI de Nest ; on ne s'arrête qu'une fois |

Dans le contrôleur de `pricing`, `apps/pricing/src/pricing.controller.ts`, on ajoute une ligne de journal qui dit **quel exemplaire** a répondu, par son port :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/pricing/src/pricing.controller.ts <<'EOF'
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
    this.logger.log(`estimation de ${data.distanceKm} km sur le port ${process.env.PRICING_PORT ?? 28712}`);
    await sleep(Number(process.env.PRICING_DELAY_MS ?? 0));
    return this.pricingService.estimate(data.distanceKm);
  }
}
EOF
```

Dans le terminal de `pricing`, arrêtez-le (Ctrl+C) et relancez-le avec ce fichier :

```exec
label: "pricing (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start pricing --watch --env-file config/local.env
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `--watch` | reconstruire `pricing` à chaque fichier modifié ; une bibliothèque ajoutée au projet, ici `@hopla/registry`, n'est vue qu'au démarrage, d'où la relance |
> | `--env-file config/local.env` | donner au service les variables du fichier ; une variable écrite devant la commande l'emporte sur le fichier |

Au démarrage, `pricing` affiche `Consul : http://127.0.0.1:28750` : c'est le fichier, pas le code, qui lui dit que Consul existe. Dans l'interface de Consul, un service `pricing` apparaît, avec **1 instance**. Ouvrez maintenant un **nouveau terminal** et lancez un second exemplaire sur le port 28713, avec la variable d'environnement `PRICING_PORT`, que `main.ts` lit pour choisir son port. Comme à l'étape 01, il part du code déjà compilé dans `dist/apps/pricing` ; `node` a la même option `--env-file` :

```exec
label: "pricing, exemplaire 2 (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && PRICING_PORT=28713 node --env-file=config/local.env dist/apps/pricing/main.js
```

Le service `pricing` a maintenant **2 instances**, chacune marquée **All checks passing** : son health check TTL reçoit bien le signal de vie.

```gallery
- src: assets/04-consul-services.png
  caption: "Services : consul lui-même, et pricing avec ses deux exemplaires"
- src: assets/04-consul-pricing.png
  caption: "Les deux exemplaires de pricing, pricing-28712 et pricing-28713, en bonne santé"
```

Une autre adresse est encore écrite en dur : celle de Kafka, dans `libs/contracts/src/index.ts`. Elle aussi changera selon l'endroit où tournent les services. Faites-la lire dans la variable `KAFKA_BROKERS`, avec l'adresse actuelle comme valeur par défaut :

```exec
cd ~/byte-layers/microservices/hopla && sed -i.bak "s|brokers: \['127.0.0.1:28730'\],|brokers: (process.env.KAFKA_BROKERS ?? '127.0.0.1:28730').split(','),|" libs/contracts/src/index.ts && rm libs/contracts/src/index.ts.bak
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `sed -i.bak "s\|avant\|après\|" fichier` | remplacer `avant` par `après` dans le fichier, en gardant une copie `.bak` (la forme `-i.bak` marche sous macOS comme sous Linux) |
> | `\[`, `\]` | des crochets à prendre tels quels, pas comme un motif |
> | `rm ….bak` | supprimer la copie une fois le remplacement fait |

```verify
for i in $(seq 1 15); do # le premier pricing redémarre après chaque fichier modifié
  n=$(curl -s 'http://127.0.0.1:28750/v1/health/service/pricing?passing' | grep -o '"ID": *"pricing-287[0-9]*"' | sort -u | wc -l | tr -d ' ')
  [ "$n" = 2 ] && break; sleep 1
done
[ "$n" = 2 ] || { echo "Consul connaît $n exemplaire(s) de pricing en bonne santé, on en attend 2 : les deux pricing ont-ils été lancés avec --env-file config/local.env, et le second avec PRICING_PORT=28713 ?"; exit 1; }
grep -q 'KAFKA_BROKERS' ~/byte-layers/microservices/hopla/libs/contracts/src/index.ts || { echo "libs/contracts/src/index.ts ne lit pas KAFKA_BROKERS : relancez le bloc sed."; exit 1; }
echo "Deux exemplaires de pricing sont inscrits et en bonne santé."
```

## 04.4 - Faire trouver pricing à rides par Consul

<!-- goal: connect, observe -->

`rides` ne doit plus appeler une adresse fixe, mais demander à Consul les exemplaires de `pricing` en bonne santé, et en choisir un **à tour de rôle**. Trois fichiers changent, un bloc pour chacun. D'ici au dernier, le terminal de `rides` peut afficher des erreurs : c'est normal, vous relancerez `rides` après le troisième.

Un nouveau fichier, `apps/rides/src/pricing.client.ts`, trouve un exemplaire de `pricing` :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/pricing.client.ts <<'EOF'
import { Injectable, type OnApplicationShutdown } from '@nestjs/common';
import { type ClientProxy, ClientProxyFactory, RpcException, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { type Instance, resolve } from '@hopla/registry';

// L'adresse de pricing quand on n'utilise pas Consul.
const FIXED: Instance = {
  host: process.env.PRICING_HOST ?? '127.0.0.1',
  port: Number(process.env.PRICING_PORT ?? PORTS.pricing),
};

// Cherche un exemplaire de pricing à chaque appel, et garde un client TCP par exemplaire.
@Injectable()
export class PricingClient implements OnApplicationShutdown {
  private readonly clients = new Map<string, ClientProxy>();
  private next = 0;

  async pick(): Promise<ClientProxy> {
    const instances = await resolve('pricing', FIXED);
    if (instances.length === 0) {
      throw new RpcException({ status: 503, message: 'Consul ne connaît aucun exemplaire de pricing en bonne santé' });
    }
    const { host, port } = instances[this.next++ % instances.length];
    const key = `${host}:${port}`;
    let client = this.clients.get(key);
    if (!client) {
      client = ClientProxyFactory.create({ transport: Transport.TCP, options: { host, port } });
      this.clients.set(key, client);
    }
    return client;
  }

  async onApplicationShutdown() {
    await Promise.all([...this.clients.values()].map((c) => c.close()));
  }
}
EOF
```

| Élément | Rôle |
|---|---|
| `FIXED` | l'adresse de l'étape 03, celle que `resolve` rend sans Consul |
| `resolve('pricing', FIXED)` | à chaque demande de prix, la liste des exemplaires en bonne santé |
| `this.next++ % instances.length` | le **tourniquet** (*round robin*) : le premier exemplaire de la liste, puis le suivant, puis de nouveau le premier… |
| `ClientProxyFactory.create(…)` | le client TCP de Nest, créé pour l'adresse choisie |
| `clients`, une `Map` | un client par exemplaire, gardé et réutilisé : il garde sa connexion ouverte |
| `onApplicationShutdown` | fermer ces connexions quand `rides` s'arrête |

Dans `apps/rides/src/rides.module.ts`, `PRICING_CLIENT`, le client à adresse fixe enregistré jusqu'ici, disparaît ; `PricingClient` est déclaré comme fournisseur :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/rides.module.ts <<'EOF'
import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { KAFKA } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';
import { PricingClient } from './pricing.client.js';
import { RidesService } from './rides.service.js';

@Module({
  imports: [
    ClientsModule.register([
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
  providers: [RidesService, PricingClient],
})
export class RidesModule {}
EOF
```

Dans `apps/rides/src/rides.service.ts`, le constructeur reçoit `PricingClient` à la place de `PRICING_CLIENT`, et `request` choisit d'abord un exemplaire avec `this.pricing.pick()` avant de lui envoyer la demande de prix ; le reste ne change pas :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/rides.service.ts <<'EOF'
import { randomUUID } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import { type ClientProxy, RpcException } from '@nestjs/microservices';
import { catchError, lastValueFrom, throwError, timeout } from 'rxjs';
import { PricingClient } from './pricing.client.js';
import { KAFKA, PRICING, type EstimateRequest, type RideCompleted, type PriceEstimate, type Ride, type RideRequest } from '@hopla/contracts';

@Injectable()
export class RidesService {
  private readonly rides = new Map<string, Ride>();

  constructor(
    private readonly pricing: PricingClient,
    @Inject('EVENTS_CLIENT') private readonly events: ClientProxy,
  ) {}

  async request(data: RideRequest): Promise<Ride> {
    const pricing = await this.pricing.pick();
    const estimate = await lastValueFrom(
      pricing.send<PriceEstimate, EstimateRequest>(PRICING.estimate, { distanceKm: data.distanceKm }).pipe(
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

`rides` tourne en `--watch`, mais il utilise maintenant la bibliothèque `@hopla/registry`, et `--watch` ne voit une bibliothèque ajoutée qu'au démarrage : arrêtez-le (Ctrl+C) et relancez-le dans son terminal, avec le fichier d'environnement :

```exec
label: "rides (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start rides --watch --env-file config/local.env
```

Demandez quatre courses par Kong, avec la clé de l'appli passager :

```exec
for i in 1 2 3 4; do curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'; echo; done
```

Les quatre courses sont créées. Regardez les terminaux des deux exemplaires de `pricing`, ports 28712 et 28713 : chacun affiche deux lignes `estimation de 4 km sur le port …`, l'un `28712`, l'autre `28713`. `rides` a demandé la liste à Consul, et pris chaque exemplaire à son tour.

```verify
for i in 1 2 3 4; do code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'); [ "$code" = 201 ] || { echo "Une demande de course répond $code au lieu de 201 : rides a-t-il été relancé, et Consul a-t-il deux pricing en bonne santé ?"; exit 1; }; done
grep -q 'PricingClient' ~/byte-layers/microservices/hopla/apps/rides/src/rides.module.ts || { echo "rides.module.ts ne déclare pas PricingClient."; exit 1; }
# Les exemplaires de pricing passent une seconde en maintenance dans Consul : si rides passe bien par Consul, il n'en trouve plus.
M=http://127.0.0.1:28750/v1/agent/service/maintenance
for id in pricing-28712 pricing-28713; do curl -s -o /dev/null -X PUT "$M/$id?enable=true"; done
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
for id in pricing-28712 pricing-28713; do curl -s -o /dev/null -X PUT "$M/$id?enable=false"; done
[ "$code" = 503 ] || { echo "rides appelle pricing sans passer par Consul : relancez-le avec --env-file config/local.env."; exit 1; }
echo "rides trouve pricing par Consul."
```

📖 [L'API health de Consul](https://developer.hashicorp.com/consul/api-docs/health), [les clients des micro-services Nest](https://docs.nestjs.com/microservices/basics).

## 04.5 - 🧪 Arrêter un exemplaire

<!-- goal: observe -->

### 🧪 Un arrêt propre

Dans le terminal du second `pricing` (port 28713), faites Ctrl+C. Dans l'interface de Consul, `pricing` repasse à **1 instance** aussitôt : l'exemplaire s'est désinscrit avant de s'arrêter. Demandez de nouveau quatre courses par Kong :

```exec
for i in 1 2 3 4; do curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'; echo; done
```

Les quatre courses sont créées, et seul le terminal de `pricing` 28712 affiche de nouvelles lignes `estimation de 4 km…`.

### 🧪 Un arrêt brutal

Un programme ne s'arrête pas toujours proprement : une panne, une machine qui tombe. Relancez le second exemplaire (la même commande, dans le terminal où il tournait), attendez qu'il soit inscrit, puis **tuez-le** sans lui laisser le temps de se désinscrire :

```exec
kill -9 $(lsof -ti tcp:28713 -sTCP:LISTEN)
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `lsof -ti tcp:28713 -sTCP:LISTEN` | le numéro du processus qui écoute sur le port 28713 (`-t` : rien que le numéro) |
> | `$(…)` | remplacer par ce numéro |
> | `kill -9` | arrêter ce processus de force : il ne peut rien faire avant de s'arrêter |

Sous Windows, dans Git Bash, `lsof` n'existe pas : fermez plutôt la **fenêtre** du terminal de ce second `pricing`. Le processus est arrêté sans recevoir Ctrl+C, donc sans se désinscrire, comme avec `kill -9`.

Tout de suite après, demandez une course par seconde pendant quinze secondes :

```exec
for i in $(seq 1 15); do curl -s -o /dev/null -w '%{http_code} ' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'; sleep 1; done; echo
```

Les premières secondes, une demande sur deux répond `503` : Consul donne encore l'exemplaire tué, qui n'envoie plus de signal de vie mais dont le TTL de 10 secondes n'a pas expiré, et `rides` l'appelle en vain : plus rien n'écoute sur le port 28713. Puis il n'y a plus que des `201` : sans signal depuis 10 secondes, l'exemplaire est passé **critique**, et Consul ne le donne plus à `rides`.

```gallery
- src: assets/04-consul-critical.png
  caption: "pricing passe en Critical : l'interface range le TTL de pricing-28713 dans la colonne Node health, qui affiche All checks failing"
```

Environ une minute plus tard, Consul l'efface tout à fait (`DeregisterCriticalServiceAfter`).

> ⚖️ **Le délai de la découverte.** Pendant le TTL, le registre a un temps de retard sur la réalité. Un TTL plus court réduit cette fenêtre, au prix de signaux de vie plus fréquents. Dans un vrai système, le client ne compte pas que sur le registre : il **réessaie** sur un autre exemplaire quand un appel échoue. Ici aussi, `rides` interroge Consul à chaque appel, une requête de plus à chaque fois ; un client réel garde la liste en mémoire et la rafraîchit, par exemple avec les *blocking queries* de Consul, qui répondent dès que la liste change.

```verify
curl -s 'http://127.0.0.1:28750/v1/health/service/pricing?passing' | grep -q '"ID": *"pricing-28712"' || { echo "pricing-28712 n'est pas en bonne santé dans Consul : le premier pricing tourne-t-il toujours ?"; exit 1; }
curl -s 'http://127.0.0.1:28750/v1/health/service/pricing?passing' | grep -q '"ID": *"pricing-28713"' && { echo "pricing-28713 est encore en bonne santé : avez-vous tué le second exemplaire (kill -9), puis attendu 10 secondes ?"; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
[ "$code" = 201 ] || { echo "Une demande de course répond $code au lieu de 201."; exit 1; }
echo "Seul pricing-28712 est donné par Consul, et les courses passent."
```

> 💡 **Consul, en vrai.** Consul a toute sa place là où aucune plateforme ne fait la découverte : des **machines virtuelles** ou physiques, une infrastructure **hybride** (des machines et un cluster Kubernetes, plusieurs centres de données), souvent avec Nomad. Il offre aussi un stockage clé-valeur et un maillage de services (*service mesh*). Dans un cluster Kubernetes seul, le DNS des *Services* suffit. Consul est maintenu par HashiCorp, racheté par IBM, sous licence **BSL** (code lisible, usage commercial encadré) depuis 2023. Autres registres : **etcd** (celui de Kubernetes), **ZooKeeper**, **Nacos**, **Eureka** (Spring Cloud).

## 04.6 - À compléter : inscrire rides

<!-- goal: configure -->

`pricing` est inscrit, `rides` ne l'est pas encore : personne ne le cherche aujourd'hui, mais la gateway pourrait trouver `rides` de la même manière. Ici, c'est à vous : il s'agit de **remplir des valeurs**, le reste est donné.

🚧 **À compléter** : remplacez `apps/rides/src/main.ts` par le code ci-dessous, et remplacez les trois `____` de l'appel à `register` :

```typescript
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { register } from '@hopla/registry';
import { RidesModule } from './rides.module.js';

const host = process.env.RIDES_HOST ?? '127.0.0.1';
const port = Number(process.env.RIDES_PORT ?? PORTS.rides);

const app = await NestFactory.createMicroservice<MicroserviceOptions>(RidesModule, {
  transport: Transport.TCP,
  options: { host, port },
});
await app.listen();

const deregister = await register('____', ____, ____); // le nom du service, puis l'hôte et le port lus plus haut
// Ctrl+C : se désinscrire de Consul avant de s'arrêter. Le signal d'arrêt arrive deux fois (du terminal, puis relayé
// par la CLI Nest) : on ne s'arrête qu'une fois.
let stopping = false;
const stop = async () => {
  if (stopping) return;
  stopping = true;
  await deregister();
  await app.close();
  process.exit(0);
};
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
```

Une fois le fichier enregistré, arrêtez `rides` (Ctrl+C) et relancez-le avec la même commande, `--env-file` compris : un service `rides` apparaît dans l'interface de Consul.

```hint
Comparez avec `apps/pricing/src/main.ts` : `register('pricing', host, port)`. Ici, `host` et `port` sont déjà lus juste au-dessus, depuis `RIDES_HOST` et `RIDES_PORT`.
```

````solution
`apps/rides/src/main.ts` :

```typescript
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { register } from '@hopla/registry';
import { RidesModule } from './rides.module.js';

const host = process.env.RIDES_HOST ?? '127.0.0.1';
const port = Number(process.env.RIDES_PORT ?? PORTS.rides);

const app = await NestFactory.createMicroservice<MicroserviceOptions>(RidesModule, {
  transport: Transport.TCP,
  options: { host, port },
});
await app.listen();

const deregister = await register('rides', host, port);
// Ctrl+C : se désinscrire de Consul avant de s'arrêter. Le signal d'arrêt arrive deux fois (du terminal, puis relayé
// par la CLI Nest) : on ne s'arrête qu'une fois.
let stopping = false;
const stop = async () => {
  if (stopping) return;
  stopping = true;
  await deregister();
  await app.close();
  process.exit(0);
};
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
```
````

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q '____' apps/rides/src/main.ts && { echo "Il reste des ____ dans apps/rides/src/main.ts."; exit 1; }
curl -s 'http://127.0.0.1:28750/v1/health/service/rides?passing' | grep -q '"ID": *"rides-28711"' || { echo "Consul ne connaît pas rides-28711 en bonne santé : rides a-t-il été relancé après la modification, avec --env-file config/local.env ?"; exit 1; }
echo "rides est inscrit dans Consul."
```

## 04.7 - 🧪 Relancer rides sans Consul

<!-- goal: run, observe -->

Le code prévoit deux cas, vous n'en avez vu qu'un. Pour voir la différence, il faut deux exemplaires : relancez le second `pricing` dans son terminal.

```exec
label: "pricing, exemplaire 2 (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && PRICING_PORT=28713 node --env-file=config/local.env dist/apps/pricing/main.js
```

Dans le terminal de `rides`, arrêtez-le (Ctrl+C) et relancez-le **sans** le fichier d'environnement :

```exec
label: "rides (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start rides --watch
```

`rides` affiche cette fois `sans Consul : adresse fixe`, et il a disparu de l'interface de Consul. Demandez quatre courses :

```exec
for i in 1 2 3 4; do curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'; echo; done
```

Deux `pricing` tournent, mais les quatre estimations arrivent dans le terminal du port 28712 : sans Consul, `rides` n'en connaît qu'un. Le code est le même, il manque une variable.

Remettez `rides` dans le premier cas : Ctrl+C, puis la commande avec le fichier. Arrêtez aussi le second `pricing` (Ctrl+C), un seul suffit pour la suite.

```exec
label: "rides (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start rides --watch --env-file config/local.env
```

> ⚖️ **La configuration vit hors du code.** Un même programme sert dans plusieurs situations, et chacune lui donne ses variables : un fichier sur votre machine, le fichier Compose dans des conteneurs. On change de situation sans modifier ni relire le code. Le prix : chaque cas prévu est à tester, et un cas choisi par erreur doit se voir, d'où la ligne affichée au démarrage.

```verify
curl -s 'http://127.0.0.1:28750/v1/health/service/rides?passing' | grep -q '"ID": *"rides-28711"' || { echo "rides n'est pas inscrit dans Consul : relancez-le avec --env-file config/local.env."; exit 1; }
curl -s 'http://127.0.0.1:28750/v1/health/service/pricing?passing' | grep -q '"ID": *"pricing-28712"' || { echo "pricing-28712 n'est pas en bonne santé dans Consul : tourne-t-il toujours ?"; exit 1; }
echo "rides et pricing utilisent de nouveau Consul."
```

📖 [La configuration dans l'environnement, une règle des *twelve-factor apps*](https://12factor.net/config).

## 04.8 - Committer l'étape

Enregistrez votre travail :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 04 : découverte de services avec Consul"
```

Consul est en mode développement : à chaque redémarrage (`docker compose up -d` après un `stop`), il repart vide. Un service ne s'inscrit qu'au démarrage : relancez alors `pricing` et `rides` après Consul, sinon `rides` ne trouve plus personne et répond `503`.

## Récap

- La **découverte de services** remplace les adresses écrites en dur : chaque exemplaire **s'inscrit** dans un **registre**, et l'appelant le **consulte**. Ici, **Consul**, et la découverte se fait **côté client** : c'est `rides` qui choisit l'exemplaire, à tour de rôle.
- Un **health check TTL** attend un **signal de vie** : sans signal pendant le TTL, l'exemplaire passe **critique** et n'est plus donné (`?passing`).
- Un arrêt propre **désinscrit** l'exemplaire aussitôt ; un arrêt brutal laisse une fenêtre, la durée du TTL, pendant laquelle des appels échouent.
- Le code commun à plusieurs services va dans une **bibliothèque** du monorepo : `@hopla/registry`.
- Le code prévoit **deux cas**, et la **configuration** choisit : avec `CONSUL_URL`, le registre ; sans elle, une adresse fixe.

L'étape suivante fait savoir **qui** appelle : un jeton par utilisateur, vérifié à la porte, avec Keycloak.
