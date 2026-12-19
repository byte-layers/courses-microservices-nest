---
title: "06 - Une base par service : PostgreSQL pour les courses et les factures, MongoDB pour les statistiques"
description: "Donner à chaque service sa propre base, choisie selon son besoin : rides et invoicing dans PostgreSQL, analytics dans MongoDB, sans base partagée ; les données survivent au redémarrage, et relire un événement ne compte pas deux fois."
---

Jusqu'ici, chaque service garde ses données **en mémoire** : `rides` range ses courses dans une `Map`, `analytics` additionne dans deux variables. Un redémarrage, une nouvelle version, un programme qui tombe, et tout est perdu.

Chaque service qui garde des données va avoir **sa propre base de données**, que lui seul ouvre : c'est le modèle *database per service*. Un autre service n'y lit jamais directement ; il demande par un message (TCP, comme la gateway à `rides`) ou il écoute les événements (Kafka, comme `invoicing`). Ainsi, chaque service peut changer ses tables sans casser les autres.

Chacun choisit aussi la base **selon son besoin** :

| Service | Ce qu'il garde | Base | Pourquoi |
|---|---|---|---|
| `rides` | les courses, qui changent d'état | **PostgreSQL** | des lignes de forme fixe, mises à jour une par une, avec des contraintes (une clé primaire, des colonnes obligatoires) |
| `invoicing` | une facture par course | **PostgreSQL**, sa propre base | la clé primaire empêche de facturer deux fois la même course |
| `analytics` | les courses terminées, pour des totaux | **MongoDB** | des **documents** JSON, qu'on ajoute et qu'on agrège ; leur forme peut évoluer sans migration |

```mermaid
flowchart LR
  R[rides] --> PR[(PostgreSQL : base rides)]
  I[invoicing] --> PI[(PostgreSQL : base invoicing)]
  A[analytics] --> M[(MongoDB : base analytics)]
  R -- "ride-events" --> KF[(Kafka)]
  KF --> I
  KF --> A
```

Un seul serveur PostgreSQL porte ici les deux bases relationnelles, chacune avec son utilisateur : c'est la séparation des données qui compte ici. En production, des serveurs distincts évitent en plus qu'une panne ou une surcharge de l'un touche tous les services.

**Cette étape est donnée** : les bases et le code sont fournis. Vous les lancez, et vous vérifiez par des expériences (🧪) ce qu'ils changent ; une seule requête SQL est à compléter vous-même, en 06.6.

Vous partez de votre projet de fin d'étape 05. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 05` (voir l'introduction du lab). Lancez d'abord les conteneurs (`docker compose up -d`), puis trois services, chacun dans son terminal :

| Terminal | Commande |
|---|---|
| `pricing` | `npx nest start pricing --env-file config/local.env` |
| `rides` | `npx nest start rides --env-file config/local.env` |
| `gateway` | `npx nest start gateway` |

Pas de `--watch` ici : vous relancerez chaque service une fois son code écrit, et votre machine a moins à faire. `invoicing` et `analytics` se lancent plus loin : s'ils tournent encore depuis une étape précédente, comme `notifications`, arrêtez-les (Ctrl+C). Un ancien `invoicing` resté ouvert prendrait une partie des factures sans les écrire dans la base. Sur un Kafka neuf, recréez le topic avec le bloc de la section 02.2.

## 06.1 - 🧪 Perdre une course en redémarrant rides

<!-- goal: observe -->

Avant de changer quoi que ce soit, vérifiez que les courses de `rides`, gardées en mémoire, ne survivent pas à un redémarrage. `alice` demande une course ; son identifiant est noté dans le fichier `/tmp/hopla-ride`, pour la retrouver ensuite :

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id' > /tmp/hopla-ride
echo "course $(cat /tmp/hopla-ride)"
```

Dans le terminal de `rides`, arrêtez-le (Ctrl+C) et relancez-le :

```exec
label: "rides (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start rides --env-file config/local.env
```

Redemandez la même course :

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
curl -s -w ' %{http_code}\n' http://127.0.0.1:28740/rides/$(cat /tmp/hopla-ride) -H 'apikey: passenger-app-key' -H "authorization: Bearer $A"
```

`404` « Course … inconnue » : la `Map` de `rides` est repartie vide. La course a pourtant été demandée et tarifée, et un chauffeur l'attend peut-être.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -qE '^[0-9a-f-]{36}$' /tmp/hopla-ride || { echo "Aucune course notée : relancez le premier bloc de la section."; exit 1; }
A=$(sh tools/token.sh alice)
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:28740/rides/$(cat /tmp/hopla-ride) -H 'apikey: passenger-app-key' -H "authorization: Bearer $A")
[ "$code" = 404 ] || { echo "La course demandée répond $code au lieu de 404 : avez-vous redémarré rides ?"; exit 1; }
echo "La course a disparu avec la mémoire de rides."
```

## 06.2 - Lancer PostgreSQL et MongoDB

<!-- goal: install, configure, run -->

Installez les deux **pilotes** (*drivers*), les bibliothèques Node.js qui parlent à chaque base : `pg` pour PostgreSQL, `mongodb` pour MongoDB, et les types TypeScript de `pg`. Pas d'ORM ici (une bibliothèque qui traduit des objets en requêtes SQL) : on écrit le SQL nous-mêmes, pour voir ce qui part dans la base.

```exec
cd ~/byte-layers/microservices/hopla && npm install --no-audit --no-fund pg@8.23.1 mongodb@7.10.0 && npm install --no-audit --no-fund -D @types/pg@8.23.1
```

PostgreSQL exécute, à son premier démarrage, les scripts SQL du dossier `/docker-entrypoint-initdb.d`. Celui-ci crée une base et un utilisateur pour chaque service :

```exec
cd ~/byte-layers/microservices/hopla && mkdir -p ops/postgres && cat > ops/postgres/init.sql <<'EOF'
-- Exécuté une seule fois, au premier démarrage de PostgreSQL (volume vide).
-- Une base et un utilisateur par service : rides ne peut pas lire les factures, invoicing ne peut pas lire les courses.
CREATE USER rides WITH PASSWORD 'rides';
CREATE DATABASE rides OWNER rides;
CREATE USER invoicing WITH PASSWORD 'invoicing';
CREATE DATABASE invoicing OWNER invoicing;
REVOKE CONNECT ON DATABASE rides FROM PUBLIC;
REVOKE CONNECT ON DATABASE invoicing FROM PUBLIC;
EOF
```

| Instruction | Rôle |
|---|---|
| `CREATE USER rides WITH PASSWORD 'rides'` | l'utilisateur avec lequel `rides` se connecte |
| `CREATE DATABASE rides OWNER rides` | sa base, dont il est propriétaire |
| `REVOKE CONNECT … FROM PUBLIC` | retirer le droit de connexion que PostgreSQL donne par défaut à tous : seuls son propriétaire et l'administrateur `postgres` ouvrent la base |

Le bloc suivant réécrit `compose.yaml` avec les deux bases :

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
      KAFKA_HEAP_OPTS: -Xms256m -Xmx512m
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

  keycloak:
    image: quay.io/keycloak/keycloak:26.8.2
    command: ["start-dev", "--import-realm"]
    environment:
      KC_BOOTSTRAP_ADMIN_USERNAME: admin
      KC_BOOTSTRAP_ADMIN_PASSWORD: admin
      KC_HOSTNAME: http://localhost:28760
      JAVA_OPTS_KC_HEAP: -Xms64m -Xmx512m
    volumes:
      - ./ops/keycloak/realm.json:/opt/keycloak/data/import/realm.json:ro
    ports:
      - 127.0.0.1:28760:8080

  postgres:
    image: postgres:18.1-alpine
    environment:
      POSTGRES_PASSWORD: postgres
    ports:
      - "127.0.0.1:28780:5432"
    volumes:
      - pg-data:/var/lib/postgresql
      - ./ops/postgres/init.sql:/docker-entrypoint-initdb.d/init.sql:ro
    healthcheck:
      test: ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "postgres"]
      interval: 5s
      retries: 10

  mongo:
    image: mongo:8.2
    ports:
      - "127.0.0.1:28781:27017"
    volumes:
      - mongo-data:/data/db
    healthcheck:
      test: ["CMD", "mongosh", "--quiet", "--eval", "db.adminCommand('ping')"]
      interval: 5s
      retries: 10

volumes:
  kafka-data:
  pg-data:
  mongo-data:
EOF
```

Ce qui change :

| Élément | Rôle |
|---|---|
| `postgres` (`postgres:18.1-alpine`) | le serveur PostgreSQL ; son mot de passe d'administration, `POSTGRES_PASSWORD`, ne sert qu'à l'initialisation |
| `./ops/postgres/init.sql:/docker-entrypoint-initdb.d/init.sql` | monter le script de création des bases |
| `pg-data`, `mongo-data` | des **volumes** : les fichiers des bases survivent à la suppression des conteneurs |
| `mongo` (`mongo:8.2`) | le serveur MongoDB, sans authentification en local |
| `healthcheck` des bases | `pg_isready` pour PostgreSQL, et la commande `ping` envoyée par `mongosh`, le client en ligne de commande de MongoDB : la base accepte des connexions |
| `127.0.0.1:28780:5432`, `127.0.0.1:28781:27017` | publier PostgreSQL et MongoDB sur votre machine : c'est là que tournent les services |
| `KAFKA_HEAP_OPTS` | plafonner la mémoire de Kafka à 512 Mo |

> ⚠️ **Des mots de passe dans `compose.yaml`, pour le lab seulement.** En vrai, ils viennent d'un gestionnaire de secrets, jamais d'un fichier commité.

Démarrez les deux bases. Kafka est recréé en même temps, avec sa nouvelle limite de mémoire :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --wait
```

🧪 Une base par service, vraiment ? Essayez d'ouvrir la base `invoicing` avec l'utilisateur de `rides` :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec postgres psql -U rides -d invoicing -c 'select 1'
```

« permission denied for database "invoicing" » : l'utilisateur `rides` ne peut pas lire les factures. Relancez la même commande en remplaçant `-d invoicing` par `-d rides`, sa propre base : `select 1` répond `1`, il se connecte.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose exec -T postgres psql -U rides -d rides -tAc 'select 1' 2>/dev/null | grep -qx 1 || { echo "rides ne se connecte pas à sa base : le volume pg-data existait-il avant init.sql ? (docker compose down puis docker volume rm hopla_pg-data)"; exit 1; }
docker compose exec -T postgres psql -U rides -d invoicing -tAc 'select 1' >/dev/null 2>&1 && { echo "rides peut ouvrir la base invoicing : le REVOKE de init.sql n'a pas été appliqué."; exit 1; }
docker compose exec -T mongo mongosh --quiet --eval "db.adminCommand('ping').ok" | grep -qx 1 || { echo "MongoDB ne répond pas : docker compose logs mongo"; exit 1; }
grep -q '"pg"' package.json && grep -q '"mongodb"' package.json || { echo "pg ou mongodb manquent dans package.json : relancez npm install."; exit 1; }
echo "PostgreSQL et MongoDB tournent, une base par service."
```

📖 [L'image PostgreSQL et ses scripts d'initialisation](https://hub.docker.com/_/postgres), [l'image MongoDB](https://hub.docker.com/_/mongo), [`node-postgres`](https://node-postgres.com/).

## 06.3 - Ranger les courses de rides dans PostgreSQL

<!-- goal: connect -->

`rides` garde maintenant ses courses dans une table. Tout l'accès à la base passe par une classe, le **dépôt de données** (*repository*, rien à voir avec un dépôt Git), `apps/rides/src/rides.repository.ts` :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/rides.repository.ts <<'EOF'
import { Injectable, type OnModuleDestroy, type OnModuleInit } from '@nestjs/common';
import pg from 'pg';
import type { Ride } from '@hopla/contracts';

// Les courses de rides, dans sa base PostgreSQL : rides est le seul service à s'y connecter.
@Injectable()
export class RidesRepository implements OnModuleInit, OnModuleDestroy {
  private readonly pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });

  async onModuleInit(): Promise<void> {
    await this.pool.query(`
      CREATE TABLE IF NOT EXISTS rides (
        id           text PRIMARY KEY,
        rider_id     text NOT NULL,
        pickup       text NOT NULL,
        dropoff      text NOT NULL,
        distance_km  double precision NOT NULL,
        status       text NOT NULL,
        price_cents  integer NOT NULL,
        requested_at timestamptz NOT NULL
      )`);
  }

  async onModuleDestroy(): Promise<void> {
    await this.pool.end();
  }

  async insert(ride: Ride): Promise<void> {
    await this.pool.query(
      'INSERT INTO rides (id, rider_id, pickup, dropoff, distance_km, status, price_cents, requested_at) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)',
      [ride.id, ride.riderId, ride.pickup, ride.dropoff, ride.distanceKm, ride.status, ride.priceCents, ride.requestedAt],
    );
  }

  async findById(id: string): Promise<Ride | undefined> {
    const { rows } = await this.pool.query('SELECT * FROM rides WHERE id = $1', [id]);
    return rows[0] && toRide(rows[0]);
  }

  async markCompleted(id: string): Promise<Ride | undefined> {
    const { rows } = await this.pool.query("UPDATE rides SET status = 'completed' WHERE id = $1 RETURNING *", [id]);
    return rows[0] && toRide(rows[0]);
  }
}

// Une ligne de la table (noms en snake_case) vers l'objet Ride du contrat.
function toRide(row: Record<string, any>): Ride {
  return {
    id: row.id,
    riderId: row.rider_id,
    pickup: row.pickup,
    dropoff: row.dropoff,
    distanceKm: row.distance_km,
    status: row.status,
    priceCents: row.price_cents,
    requestedAt: row.requested_at.toISOString(),
  };
}
EOF
```

| Élément | Rôle |
|---|---|
| `new pg.Pool({ connectionString })` | un **pool** : quelques connexions ouvertes à la base, réutilisées d'une requête à l'autre |
| `onModuleInit` | une méthode que Nest appelle au démarrage : la table est créée si elle n'existe pas (`CREATE TABLE IF NOT EXISTS`) |
| `$1`, `$2`… | des **paramètres** : les valeurs partent à part de la requête SQL, ce qui empêche l'**injection SQL** (une valeur saisie qui contiendrait du SQL et serait exécutée) |
| `UPDATE … RETURNING *` | changer l'état et récupérer la ligne modifiée, en une seule requête |
| `toRide` | traduire une ligne (`rider_id`, en *snake_case*) vers l'objet `Ride` du contrat (`riderId`) |

Le service métier, `apps/rides/src/rides.service.ts`, ne voit pas de SQL : là où il rangeait une course dans sa `Map`, il appelle le dépôt. Chaque accès à la base est asynchrone, ses méthodes renvoient donc des `Promise`. `pricing` se trouve toujours avec `PricingClient` :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/rides.service.ts <<'EOF'
import { randomUUID } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import { type ClientProxy, RpcException } from '@nestjs/microservices';
import { catchError, lastValueFrom, throwError, timeout } from 'rxjs';
import { PricingClient } from './pricing.client.js';
import { KAFKA, PRICING, type EstimateRequest, type RideCompleted, type PriceEstimate, type Ride, type RideRequest } from '@hopla/contracts';
import { RidesRepository } from './rides.repository.js';

@Injectable()
export class RidesService {
  constructor(
    private readonly repository: RidesRepository,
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
    await this.repository.insert(ride);
    return ride;
  }

  async findOne(id: string): Promise<Ride> {
    const ride = await this.repository.findById(id);
    if (!ride) throw new RpcException({ status: 404, message: `Course ${id} inconnue` });
    return ride;
  }

  async complete(id: string): Promise<Ride> {
    const ride = await this.repository.markCompleted(id);
    if (!ride) throw new RpcException({ status: 404, message: `Course ${id} inconnue` });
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

> ⚖️ **Deux écritures, pas de transaction commune.** `complete` met à jour la base, puis publie l'événement dans Kafka. Si `rides` s'arrête entre les deux, la course est terminée et ne sera jamais facturée. Le motif *transactional outbox* règle ce cas : l'événement s'écrit dans une table de la même base, dans la même transaction que la course, et un programme à part le publie ensuite dans Kafka. Le lab ne le met pas en place.

Le contrôleur, `apps/rides/src/rides.controller.ts`, renvoie lui aussi des `Promise` :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/rides.controller.ts <<'EOF'
import { Controller } from '@nestjs/common';
import { MessagePattern, Payload } from '@nestjs/microservices';
import { RIDES, type Ride, type RideRequest } from '@hopla/contracts';
import { RidesService } from './rides.service.js';

@Controller()
export class RidesController {
  constructor(private readonly ridesService: RidesService) {}

  @MessagePattern(RIDES.request)
  request(@Payload() data: RideRequest): Promise<Ride> {
    return this.ridesService.request(data);
  }

  @MessagePattern(RIDES.findOne)
  findOne(@Payload() id: string): Promise<Ride> {
    return this.ridesService.findOne(id);
  }

  @MessagePattern(RIDES.complete)
  complete(@Payload() id: string): Promise<Ride> {
    return this.ridesService.complete(id);
  }
}
EOF
```

Le module, `apps/rides/src/rides.module.ts`, déclare le dépôt à côté de `PricingClient` :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/rides/src/rides.module.ts <<'EOF'
import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { KAFKA } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';
import { PricingClient } from './pricing.client.js';
import { RidesRepository } from './rides.repository.js';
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
  providers: [RidesService, PricingClient, RidesRepository],
})
export class RidesModule {}
EOF
```

Reste à dire à `rides` où est sa base. Cette adresse ne regarde que lui : elle va dans son propre fichier d'environnement, `config/rides.env`, et non dans `local.env`, que plusieurs services partagent :

```exec
cd ~/byte-layers/microservices/hopla && cat > config/rides.env <<'EOF'
# La base de rides, en plus de local.env
DATABASE_URL=postgres://rides:rides@127.0.0.1:28780/rides
EOF
```

`DATABASE_URL` contient l'utilisateur, le mot de passe, l'adresse et le nom de la base : `postgres://<utilisateur>:<mot de passe>@<hôte>:<port>/<base>`. Arrêtez `rides` (Ctrl+C) et relancez-le avec les deux fichiers :

```exec
label: "rides (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start rides --env-file config/local.env --env-file config/rides.env
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'RidesRepository' apps/rides/src/rides.module.ts || { echo "rides.module.ts ne déclare pas RidesRepository : relancez le bloc."; exit 1; }
grep -q 'PricingClient' apps/rides/src/rides.module.ts || { echo "rides.module.ts ne déclare plus PricingClient : relancez le bloc."; exit 1; }
npx tsc --noEmit -p apps/rides/tsconfig.app.json || { echo "Le projet ne compile pas : lisez les erreurs ci-dessus."; exit 1; }
docker compose exec -T postgres psql -U rides -d rides -tAc "select to_regclass('public.rides')" | grep -qx rides || { echo "La table rides n'existe pas : rides a-t-il été relancé avec --env-file config/rides.env ?"; exit 1; }
echo "rides range ses courses dans PostgreSQL."
```

## 06.4 - Facturer une seule fois avec la clé primaire

<!-- goal: connect -->

Une course terminée, une facture, jamais deux. Or Kafka livre chaque événement « au moins une fois » (étape 02) : un consommateur qui tombe avant d'avoir enregistré sa position dans le topic (son *offset*) relit, au redémarrage, les messages qui suivent sa dernière position enregistrée. `invoicing` doit donc rester **idempotent**. La table des factures a pour **clé primaire** (la colonne dont la valeur ne peut pas apparaître deux fois) l'identifiant de la course : une seconde facture pour la même course est refusée par la base elle-même. Le service d'`invoicing`, `apps/invoicing/src/invoicing.service.ts`, devient :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/invoicing/src/invoicing.service.ts <<'EOF'
import { setTimeout as sleep } from 'node:timers/promises';
import { Injectable, Logger, type OnModuleDestroy, type OnModuleInit } from '@nestjs/common';
import pg from 'pg';

@Injectable()
export class InvoicingService implements OnModuleInit, OnModuleDestroy {
  private readonly logger = new Logger('invoicing');
  private readonly pool = new pg.Pool({ connectionString: process.env.DATABASE_URL });

  async onModuleInit(): Promise<void> {
    await this.pool.query(`
      CREATE TABLE IF NOT EXISTS invoices (
        ride_id     uuid PRIMARY KEY,
        price_cents integer NOT NULL,
        created_at  timestamptz NOT NULL DEFAULT now()
      )`);
  }

  async onModuleDestroy(): Promise<void> {
    await this.pool.end();
  }

  async generate(rideId: string, priceCents: number): Promise<void> {
    // La clé primaire ride_id rend la facturation idempotente : un même événement reçu deux fois ne crée qu'une facture.
    const { rowCount } = await this.pool.query(
      'INSERT INTO invoices (ride_id, price_cents) VALUES ($1, $2) ON CONFLICT (ride_id) DO NOTHING',
      [rideId, priceCents],
    );
    if (rowCount === 0) {
      this.logger.log(`facture de la course ${rideId} : déjà faite, ignorée`);
      return;
    }
    this.logger.log(`facture de la course ${rideId} : début`);
    await sleep(2000); // la génération du PDF prend du temps
    this.logger.log(`facture de la course ${rideId} : prête, ${priceCents / 100} €`);
  }
}
EOF
```

| Élément | Rôle |
|---|---|
| `ride_id uuid PRIMARY KEY` | une seule ligne par course |
| `ON CONFLICT (ride_id) DO NOTHING` | si la ligne existe déjà, ne rien faire, sans erreur |
| `rowCount === 0` | aucune ligne insérée : la course est déjà facturée, on ne refait pas le PDF |

> 💡 **La ligne est écrite avant le PDF.** Si `invoicing` tombe entre les deux, la course est notée comme facturée, mais son PDF manque, et une relecture ne le refera pas. En vrai, on garde un état (`pending`, puis `ready` une fois le PDF fait) pour reprendre les factures inachevées.

La facturation est **idempotente** : traiter un événement deux fois a le même effet qu'une fois.

Puisqu'un événement relu ne refacture rien, `invoicing` peut lire le topic depuis le début quand il n'a pas encore de position enregistrée, au lieu de commencer à la fin du topic et de manquer les courses terminées pendant qu'il rejoignait son groupe. Son `main.ts` reçoit l'option `subscribe: { fromBeginning: true }`, celle qu'`analytics` a déjà. Si votre `invoicing` a déjà lu le topic, il repart de sa position ; l'option sert à un `invoicing` neuf, sur un Kafka qui n'a encore aucune position enregistrée pour son groupe :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/invoicing/src/main.ts <<'EOF'
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { KAFKA } from '@hopla/contracts';
import { InvoicingModule } from './invoicing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(InvoicingModule, {
  transport: Transport.KAFKA,
  options: {
    client: { clientId: 'invoicing', brokers: [...KAFKA.brokers] },
    consumer: { groupId: 'invoicing' },
    subscribe: { fromBeginning: true }, // sans position enregistrée, lire le topic depuis le début : la clé primaire évite les doublons
    postfixId: '',
  },
});
app.enableShutdownHooks(); // à l'arrêt (Ctrl+C), quitter le groupe tout de suite
await app.listen();
EOF
```

`invoicing` a sa propre base, donc son propre fichier, `config/invoicing.env` :

```exec
cd ~/byte-layers/microservices/hopla && cat > config/invoicing.env <<'EOF'
# La base d'invoicing, en plus de local.env
DATABASE_URL=postgres://invoicing:invoicing@127.0.0.1:28780/invoicing
EOF
```

Lancez `invoicing` dans un nouveau terminal :

```exec
label: "invoicing (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start invoicing --env-file config/invoicing.env
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'ON CONFLICT (ride_id) DO NOTHING' apps/invoicing/src/invoicing.service.ts || { echo "invoicing.service.ts n'a pas la clause ON CONFLICT : relancez le bloc."; exit 1; }
grep -q 'fromBeginning: true' apps/invoicing/src/main.ts || { echo "apps/invoicing/src/main.ts n'a pas l'option fromBeginning : relancez le bloc."; exit 1; }
docker compose exec -T postgres psql -U invoicing -d invoicing -tAc "select to_regclass('public.invoices')" | grep -qx invoices || { echo "La table invoices n'existe pas : invoicing tourne-t-il avec --env-file config/invoicing.env ?"; exit 1; }
echo "invoicing écrit ses factures dans sa base."
```

## 06.5 - Compter les courses d'analytics dans MongoDB

<!-- goal: connect -->

`analytics` doit être idempotent, lui aussi : on peut lui faire relire tout le topic `ride-events` depuis le début, en remettant sa position (son *offset*) à zéro, et ses totaux doivent rester justes après un tel rejeu. Chaque course terminée devient un **document**, dont l'identifiant `_id` est celui de la course ; les totaux sont calculés par la base. Le contrôleur d'`analytics`, `apps/analytics/src/analytics.controller.ts`, devient :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/analytics/src/analytics.controller.ts <<'EOF'
import { Controller, Logger, type OnModuleDestroy } from '@nestjs/common';
import { Ctx, EventPattern, type KafkaContext, Payload } from '@nestjs/microservices';
import { MongoClient } from 'mongodb';
import { KAFKA, type RideCompleted } from '@hopla/contracts';

// Une course terminée = un document, dont l'identifiant est celui de la course.
interface CompletedRide {
  _id: string;
  riderId: string;
  priceCents: number;
  completedAt: string;
}

@Controller()
export class AnalyticsController implements OnModuleDestroy {
  private readonly logger = new Logger('analytics');
  private readonly client = new MongoClient(process.env.MONGO_URL ?? 'mongodb://127.0.0.1:28781');
  private readonly rides = this.client.db('analytics').collection<CompletedRide>('completed_rides');

  @EventPattern<string>(KAFKA.rideEvents)
  async count(@Payload() event: RideCompleted, @Ctx() context: KafkaContext): Promise<void> {
    // upsert : un événement relu (rejeu du topic) ne compte pas deux fois.
    await this.rides.updateOne(
      { _id: event.rideId },
      { $setOnInsert: { riderId: event.riderId, priceCents: event.priceCents, completedAt: event.completedAt } },
      { upsert: true },
    );
    const [total] = await this.rides
      .aggregate<{ rides: number; revenueCents: number }>([
        { $group: { _id: null, rides: { $sum: 1 }, revenueCents: { $sum: '$priceCents' } } },
      ])
      .toArray();
    const where = `partition ${context.getPartition()}, offset ${context.getMessage().offset}`;
    this.logger.log(`${where} : ${total.rides} course(s), chiffre d'affaires ${total.revenueCents / 100} €`);
  }

  async onModuleDestroy(): Promise<void> {
    await this.client.close();
  }
}
EOF
```

| Élément | Rôle |
|---|---|
| `collection('completed_rides')` | une **collection** : l'équivalent MongoDB d'une table, sans forme imposée |
| `updateOne({ _id }, { $setOnInsert }, { upsert: true })` (`$setOnInsert` : les champs écrits seulement à la création) | insérer le document s'il n'existe pas, ne rien changer s'il existe : un événement relu ne compte pas deux fois |
| `aggregate([{ $group … }])` | une **agrégation** : `$group` regroupe les documents, ici tous ensemble, pour les compter et additionner les prix ; à chaque événement, la base relit toute la collection, ce qui suffit pour un lab, pas pour des millions de courses |

Ajoutez l'adresse de MongoDB à `config/local.env` :

```exec
cd ~/byte-layers/microservices/hopla && cat > config/local.env <<'EOF'
# Les services lancés sur votre machine : nest start <service> --env-file config/local.env
CONSUL_URL=http://127.0.0.1:28750
MONGO_URL=mongodb://127.0.0.1:28781
EOF
```

Lancez `analytics` dans un nouveau terminal :

```exec
label: "analytics (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start analytics --env-file config/local.env
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'upsert: true' apps/analytics/src/analytics.controller.ts || { echo "analytics.controller.ts n'utilise pas d'upsert : relancez le bloc."; exit 1; }
npx tsc --noEmit -p apps/analytics/tsconfig.app.json || { echo "Le projet ne compile pas : lisez les erreurs ci-dessus."; exit 1; }
for i in $(seq 1 20); do
  docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --describe --group analytics --state 2>/dev/null | grep -q Stable && break; sleep 1
done
[ "$i" -lt 20 ] || { echo "Le groupe analytics n'a pas de membre actif : avez-vous lancé analytics ? Lisez son terminal."; exit 1; }
echo "analytics range ses courses dans MongoDB."
```

## 06.6 - 🧪 Relancer, puis redémarrer sans rien perdre

<!-- goal: run, observe -->

Les cinq services tournent. Terminez trois courses avec l'outil `tools/complete-rides.sh` :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh 3
```

Les courses sont dans la base de `rides` :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec postgres psql -U rides -d rides -c 'select id, status, price_cents from rides'
```

`invoicing` met deux secondes par facture. Attendez que sa base en compte au moins trois, puis affichez-les :

```exec
cd ~/byte-layers/microservices/hopla && for i in $(seq 1 15); do [ "$(docker compose exec -T postgres psql -U invoicing -d invoicing -tAc 'select count(*) from invoices')" -ge 3 ] && break; sleep 2; done; docker compose exec postgres psql -U invoicing -d invoicing -c 'select ride_id, price_cents from invoices'
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `psql -U invoicing -d invoicing -tAc 'select count(*) from invoices'` | compter les factures ; `-tA` n'affiche que le nombre, sans en-tête ni cadre |
> | `for i in $(seq 1 15); do [ "$(…)" -ge 3 ] && break; sleep 2; done` | regarder toutes les 2 secondes, 30 secondes au plus, si ce nombre (`$(…)` : la sortie de la commande) a atteint 3 ; s'il manque des factures, lisez le terminal d'`invoicing` |

🧪 La base refuse-t-elle vraiment une seconde facture ? Essayez d'insérer à la main une copie de la première :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec postgres psql -U invoicing -d invoicing -c 'insert into invoices (ride_id, price_cents) select ride_id, price_cents from invoices limit 1'
```

« duplicate key value violates unique constraint "invoices_pkey" » : la clé primaire refuse la ligne.

🚧 **À compléter** : relancez la même commande en ajoutant, à la fin de la requête SQL, la clause qu'`invoicing` utilise pour ignorer ce conflit sans erreur. PostgreSQL doit répondre `INSERT 0 0` : aucune ligne insérée.

```hint
La clause est dans la requête d'insertion de `apps/invoicing/src/invoicing.service.ts`, après les valeurs. Elle nomme la colonne de la clé primaire, `ride_id`.
```

````solution
La commande complète :

```bash
cd ~/byte-layers/microservices/hopla && docker compose exec postgres psql -U invoicing -d invoicing -c 'insert into invoices (ride_id, price_cents) select ride_id, price_cents from invoices limit 1 on conflict (ride_id) do nothing'
```
````

🧪 Refaites l'expérience de la section 06.1. `alice` demande une course :

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id' > /tmp/hopla-ride
echo "course $(cat /tmp/hopla-ride)"
```

Arrêtez `rides` (Ctrl+C) et relancez-le :

```exec
label: "rides (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start rides --env-file config/local.env --env-file config/rides.env
```

Redemandez la même course :

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
curl -s -w ' %{http_code}\n' http://127.0.0.1:28740/rides/$(cat /tmp/hopla-ride) -H 'apikey: passenger-app-key' -H "authorization: Bearer $A"
```

`200` : la course a survécu, elle était dans PostgreSQL.

🧪 Faites relire tout le topic `ride-events` à `analytics`. Notez le dernier total affiché dans son terminal, puis arrêtez-le (Ctrl+C) : Kafka refuse de déplacer la position d'un groupe qui a un membre actif. Remettez alors sa position au début du topic :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --group analytics --reset-offsets --to-earliest --topic ride-events --execute
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `--group analytics --reset-offsets --to-earliest --topic ride-events` | ramener la position du groupe `analytics` au premier message du topic |
> | `--execute` | appliquer ce changement ; sans lui, la commande montre seulement ce qu'elle ferait |

Relancez `analytics` : il relit le topic, une ligne par événement, et la dernière donne le nouveau total.

```exec
label: "analytics (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start analytics --env-file config/local.env
```

Si vous avez terminé des courses avant cette étape, le total a augmenté : le topic garde toutes les courses terminées depuis l'étape 02, et MongoDB ne connaissait que celles qu'`analytics` n'avait pas encore lues ; ce premier rejeu a rangé les autres. Si vous avez rattrapé l'étape 05 sans terminer de course, il n'a pas changé. Recommencez : notez le total, arrêtez `analytics`, remettez sa position au début, relancez-le.

Cette fois, le total après le rejeu est le même qu'avant, en nombre de courses comme en chiffre d'affaires : chaque événement relu a retrouvé son document. Avec des totaux gardés en mémoire et additionnés à chaque message, ce rejeu les aurait comptés une seconde fois.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
n=$(docker compose exec -T postgres psql -U rides -d rides -tAc "select count(*) from rides where status = 'completed'")
[ "${n:-0}" -ge 3 ] || { echo "La base de rides compte $n course(s) terminée(s), on en attend au moins 3 : relancez sh tools/complete-rides.sh 3."; exit 1; }
f=$(docker compose exec -T postgres psql -U invoicing -d invoicing -tAc "select count(*) from invoices")
[ "${f:-0}" -ge 3 ] || { echo "La base d'invoicing compte $f facture(s), on en attend au moins 3 : lisez le terminal d'invoicing."; exit 1; }
m=$(docker compose exec -T mongo mongosh --quiet analytics --eval 'db.completed_rides.countDocuments()')
k=$(docker compose exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9094 --topic ride-events --from-beginning --timeout-ms 8000 --property print.key=true --property print.value=false 2>/dev/null | grep -E '^[0-9a-f-]{36}$' | sort -u | wc -l | tr -d ' ')
[ "$m" = "$k" ] || { echo "MongoDB compte $m course(s), le topic en contient $k : relancez le rejeu d'analytics."; exit 1; }
echo "Les données survivent au redémarrage, et un rejeu ne compte pas deux fois."
```

> ⚖️ **Une base par service a un prix.** Plus de jointure entre courses et factures : une question qui croise les deux (« les courses terminées sans facture ») demande d'interroger deux services, ou de tenir une copie alimentée par les événements. Et une opération qui touche deux bases n'a plus de transaction commune : on la découpe en étapes locales, chacune avec une action qui l'annule si une étape suivante échoue. C'est le motif *saga*.

## 06.7 - Committer l'étape

Committez votre travail dans Git :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 06 : une base par service, PostgreSQL et MongoDB"
```

Les données restent dans les volumes `pg-data` et `mongo-data` déclarés dans `compose.yaml` : `docker compose down` les garde, `docker compose down -v` les efface.

## Récap

- **Une base par service** (*database per service*) : chaque service ouvre seul sa base, avec son utilisateur ; les autres passent par ses messages ou ses événements.
- **La base selon le besoin** : PostgreSQL pour des lignes de forme fixe, avec contraintes et mises à jour (`rides`, `invoicing`) ; MongoDB pour des **documents** qu'on ajoute et qu'on agrège (`analytics`).
- Un **dépôt** (*repository*) isole le SQL du service ; les **paramètres** `$1`, `$2` évitent l'injection SQL.
- La **clé primaire** et l'**upsert** rendent le traitement d'un événement **idempotent** : relu deux fois, compté une fois.
- Le prix : plus de jointure ni de transaction entre services.

Le code des services est terminé. L'étape suivante les met tous dans des conteneurs, sans y toucher.
