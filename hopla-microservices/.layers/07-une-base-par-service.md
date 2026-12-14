---
title: "07 - Une base par service : PostgreSQL pour les courses et les factures, MongoDB pour les statistiques"
description: "Donner à chaque service sa propre base, choisie selon son besoin : rides et invoicing dans PostgreSQL, analytics dans MongoDB, sans base partagée ; les données survivent au redémarrage, et relire un événement ne compte pas deux fois."
---

Jusqu'ici, chaque service garde ses données **en mémoire** : `rides` range ses courses dans une `Map`, `analytics` additionne dans deux variables. Un redémarrage, une nouvelle version, un conteneur qui tombe, et tout est perdu.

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

**Cette étape est donnée** : les bases et le code sont fournis. Vous les lancez, et vous vérifiez par des expériences (🧪) ce qu'ils changent ; une seule requête SQL est à compléter vous-même, en 07.6.

Vous partez de votre projet de fin d'étape 06, l'application lancée par `docker compose up -d`. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 06` (voir l'introduction du lab).

## 07.1 - Perdre une course en redémarrant rides 🧪

<!-- goal: observe -->

Avant de changer quoi que ce soit, vérifiez que les courses de `rides`, gardées en mémoire, ne survivent pas à un redémarrage. Le bloc suivant fait demander une course par `alice`, redémarre le conteneur `rides`, puis redemande la même course :

```exec
A=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=alice -d password=alice | node -pe 'JSON.parse(require("fs").readFileSync(0)).access_token'); id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id'); echo "course $id"; cd ~/byte-layers/microservices/hopla && docker compose restart rides && sleep 3 && curl -s -w ' %{http_code}\n' http://127.0.0.1:28740/rides/$id -H 'apikey: passenger-app-key' -H "authorization: Bearer $A"
```

`404` « Course … inconnue » : la `Map` de `rides` est repartie vide. La course a pourtant été demandée et tarifée, et un chauffeur l'attend peut-être.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose ps --services --status running | grep -qx rides || { echo "Le service rides ne tourne pas : docker compose up -d --wait"; exit 1; }
echo "rides tourne."
```

## 07.2 - Lancer PostgreSQL et MongoDB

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

  postgres:
    image: postgres:18.1-alpine
    environment:
      POSTGRES_PASSWORD: postgres
    volumes:
      - pg-data:/var/lib/postgresql
      - ./ops/postgres/init.sql:/docker-entrypoint-initdb.d/init.sql:ro
    healthcheck:
      test: ["CMD", "pg_isready", "-U", "postgres"]
      interval: 5s
      retries: 10

  mongo:
    image: mongo:8.2
    volumes:
      - mongo-data:/data/db
    healthcheck:
      test: ["CMD", "mongosh", "--quiet", "--eval", "db.adminCommand('ping')"]
      interval: 5s
      retries: 10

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
      DATABASE_URL: postgres://rides:rides@postgres:5432/rides
      KAFKA_BROKERS: kafka:9094
      RIDES_HOST: 0.0.0.0
      PRICING_HOST: pricing
    healthcheck:
      test: ["CMD", "node", "-e", "require('net').connect(28711, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))"]
      interval: 5s
      retries: 10
    depends_on:
      postgres:
        condition: service_healthy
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

  invoicing:
    build:
      context: .
      args:
        APP: invoicing
    environment:
      DATABASE_URL: postgres://invoicing:invoicing@postgres:5432/invoicing
      KAFKA_BROKERS: kafka:9094
    depends_on:
      postgres:
        condition: service_healthy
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
      MONGO_URL: mongodb://mongo:27017
      KAFKA_BROKERS: kafka:9094
    depends_on:
      mongo:
        condition: service_healthy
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
| `DATABASE_URL`, `MONGO_URL` | l'adresse de la base, utilisateur et mot de passe compris, pour `rides`, `invoicing`, `analytics` |
| `depends_on` sur les bases | un service attend que sa base soit prête |
| `KAFKA_HEAP_OPTS` | plafonner la mémoire de Kafka à 512 Mo |

> ⚠️ **Des mots de passe dans `compose.yaml`, pour le lab seulement.** En vrai, ils viennent d'un gestionnaire de secrets, jamais d'un fichier commité.

Démarrez les deux bases :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --wait postgres mongo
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

## 07.3 - Ranger les courses de rides dans PostgreSQL

<!-- goal: connect -->

`rides` garde maintenant ses courses dans une table. Tout l'accès à la base passe par une classe, le **dépôt de données** (*repository*, rien à voir avec un dépôt Git) : le service métier, `RidesService`, ne voit pas de SQL. Le bloc suivant écrit le dépôt, et met le service, le contrôleur et le module à jour :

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
        id           uuid PRIMARY KEY,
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
cat > apps/rides/src/rides.service.ts <<'EOF'
import { randomUUID } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import { type ClientProxy, RpcException } from '@nestjs/microservices';
import { catchError, lastValueFrom, throwError, timeout } from 'rxjs';
import { KAFKA, PRICING, type EstimateRequest, type RideCompleted, type PriceEstimate, type Ride, type RideRequest } from '@hopla/contracts';
import { RidesRepository } from './rides.repository.js';

@Injectable()
export class RidesService {
  constructor(
    private readonly repository: RidesRepository,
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
cat > apps/rides/src/rides.controller.ts <<'EOF'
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
cat > apps/rides/src/rides.module.ts <<'EOF'
import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { KAFKA, PORTS } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';
import { RidesRepository } from './rides.repository.js';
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
  providers: [RidesService, RidesRepository],
})
export class RidesModule {}
EOF
```

| Élément | Rôle |
|---|---|
| `new pg.Pool({ connectionString })` | un **pool** : quelques connexions ouvertes à la base, réutilisées d'une requête à l'autre |
| `onModuleInit` | une méthode que Nest appelle au démarrage : la table est créée si elle n'existe pas (`CREATE TABLE IF NOT EXISTS`) |
| `$1`, `$2`… | des **paramètres** : les valeurs partent à part de la requête SQL, ce qui empêche l'**injection SQL** (une valeur saisie qui contiendrait du SQL et serait exécutée) |
| `UPDATE … RETURNING *` | changer l'état et récupérer la ligne modifiée, en une seule requête |
| `toRide` | traduire une ligne (`rider_id`, en *snake_case*) vers l'objet `Ride` du contrat (`riderId`) |
| `async findOne`, `async complete` | chaque accès à la base est asynchrone : le service et le contrôleur renvoient des `Promise` |

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'RidesRepository' apps/rides/src/rides.module.ts || { echo "rides.module.ts ne déclare pas RidesRepository : relancez le bloc."; exit 1; }
npx tsc --noEmit -p tsconfig.json || { echo "Le projet ne compile pas : lisez les erreurs ci-dessus."; exit 1; }
echo "rides passe par son dépôt PostgreSQL."
```

## 07.4 - Facturer une seule fois avec la clé primaire

<!-- goal: connect -->

Une course terminée, une facture, jamais deux. Or Kafka livre chaque événement « au moins une fois » (étape 02) : un consommateur qui tombe avant d'avoir enregistré sa position dans le topic (son *offset*) relit, au redémarrage, les messages qui suivent sa dernière position enregistrée. `invoicing` doit donc rester **idempotent**. La table des factures a pour **clé primaire** (la colonne dont la valeur ne peut pas apparaître deux fois) l'identifiant de la course : une seconde facture pour la même course est refusée par la base elle-même. Le bloc suivant réécrit le service d'`invoicing` :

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

Puisqu'un événement relu ne refacture rien, `invoicing` peut lire le topic depuis le début quand il n'a pas encore de position enregistrée, au lieu de commencer à la fin du topic et de manquer les courses terminées pendant qu'il rejoignait son groupe. Le bloc suivant réécrit son `main.ts` avec l'option `subscribe: { fromBeginning: true }`, celle qu'`analytics` a déjà. Dans votre projet, elle ne change rien pour l'instant : le groupe `invoicing` a une position depuis l'étape 02, et il repart de là. Elle sert à un `invoicing` neuf, déployé sur un Kafka qui n'a encore aucune position enregistrée pour le groupe `invoicing` :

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

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'ON CONFLICT (ride_id) DO NOTHING' apps/invoicing/src/invoicing.service.ts || { echo "invoicing.service.ts n'a pas la clause ON CONFLICT : relancez le bloc."; exit 1; }
grep -q 'fromBeginning: true' apps/invoicing/src/main.ts || { echo "apps/invoicing/src/main.ts n'a pas l'option fromBeginning : relancez le bloc."; exit 1; }
echo "invoicing écrit ses factures dans sa base."
```

## 07.5 - Compter les courses d'analytics dans MongoDB

<!-- goal: connect -->

`analytics` doit être idempotent, lui aussi : on peut lui faire relire tout le topic `ride-events` depuis le début, en remettant sa position (son *offset*) à zéro, et ses totaux doivent rester justes après un tel rejeu. Chaque course terminée devient un **document**, dont l'identifiant `_id` est celui de la course ; les totaux sont calculés par la base. Le bloc suivant réécrit le contrôleur d'`analytics` :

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
  private readonly client = new MongoClient(process.env.MONGO_URL ?? 'mongodb://127.0.0.1:27017');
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

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'upsert: true' apps/analytics/src/analytics.controller.ts || { echo "analytics.controller.ts n'utilise pas d'upsert : relancez le bloc."; exit 1; }
npx tsc --noEmit -p tsconfig.json || { echo "Le projet ne compile pas."; exit 1; }
echo "analytics range ses courses dans MongoDB."
```

## 07.6 - Relancer, puis redémarrer sans rien perdre 🧪

<!-- goal: run, observe -->

Reconstruisez les images et relancez toute l'application ; terminez trois courses avec l'outil `tools/complete-rides.sh` :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --build --wait && sh tools/complete-rides.sh 3
```

Les courses sont dans la base de `rides`, les factures dans celle d'`invoicing`. Reconstruit, `invoicing` peut mettre une trentaine de secondes à rejoindre son groupe Kafka, puis deux secondes par facture : le bloc attend que la base compte au moins trois factures, puis affiche la table `rides` de la base de `rides` et la table `invoices` de la base d'`invoicing`.

```exec
cd ~/byte-layers/microservices/hopla && until [ "$(docker compose exec -T postgres psql -U invoicing -d invoicing -tAc 'select count(*) from invoices')" -ge 3 ]; do sleep 2; done && docker compose exec postgres psql -U rides -d rides -c 'select id, status, price_cents from rides' && docker compose exec postgres psql -U invoicing -d invoicing -c 'select ride_id, price_cents from invoices'
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `psql -U invoicing -d invoicing -tAc 'select count(*) from invoices'` | compter les factures ; `-tA` n'affiche que le nombre, sans en-tête ni cadre |
> | `until [ "$(…)" -ge 3 ]; do sleep 2; done` | recommencer toutes les 2 secondes jusqu'à ce que ce nombre (`$(…)` : la sortie de la commande) soit supérieur ou égal à 3 ; si rien ne vient après une minute, Ctrl+C, puis `docker compose logs invoicing` |

🧪 La base refuse-t-elle vraiment une seconde facture ? Essayez d'insérer à la main une copie de la première :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec postgres psql -U invoicing -d invoicing -c 'insert into invoices (ride_id, price_cents) select ride_id, price_cents from invoices limit 1'
```

« duplicate key value violates unique constraint "invoices_pkey" » : la clé primaire refuse la ligne. Relancez la même commande en ajoutant, à la fin de la requête SQL, la clause qu'`invoicing` utilise pour ignorer ce conflit sans erreur. PostgreSQL doit répondre `INSERT 0 0` : aucune ligne insérée.

````solution
La commande complète :

```bash
cd ~/byte-layers/microservices/hopla && docker compose exec postgres psql -U invoicing -d invoicing -c 'insert into invoices (ride_id, price_cents) select ride_id, price_cents from invoices limit 1 on conflict (ride_id) do nothing'
```
````

🧪 Refaites l'expérience du début de l'étape : `alice` demande une course, `rides` redémarre, puis on redemande la même course. Le code HTTP s'affiche à la fin de la réponse.

```exec
A=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=alice -d password=alice | node -pe 'JSON.parse(require("fs").readFileSync(0)).access_token'); id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id'); echo "course $id"; cd ~/byte-layers/microservices/hopla && docker compose restart rides && sleep 3 && curl -s -w ' %{http_code}\n' http://127.0.0.1:28740/rides/$id -H 'apikey: passenger-app-key' -H "authorization: Bearer $A"
```

`200` : la course a survécu, elle était dans PostgreSQL.

🧪 Faites relire tout le topic `ride-events` à `analytics` : le bloc affiche le dernier total d'`analytics`, arrête le service, remet sa position au début du topic, le redémarre, puis affiche le nouveau total :

```exec
cd ~/byte-layers/microservices/hopla && docker compose logs analytics | grep "chiffre d'affaires" | tail -1 && docker compose stop analytics && docker compose exec kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --group analytics --reset-offsets --to-earliest --topic ride-events --execute && docker compose up -d --wait analytics && sleep 8 && docker compose logs analytics | grep "chiffre d'affaires" | tail -1
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `docker compose logs analytics \| grep "chiffre d'affaires" \| tail -1` | la dernière ligne de total écrite par `analytics` |
> | `docker compose stop analytics` | arrêter le consommateur : Kafka refuse de déplacer la position d'un groupe qui a un membre actif |
> | `kafka-consumer-groups.sh … --group analytics --reset-offsets --to-earliest --topic ride-events` | ramener la position du groupe `analytics` au premier message du topic |
> | `--execute` | appliquer ce changement ; sans lui, la commande montre seulement ce qu'elle ferait |
> | `docker compose up -d --wait analytics && sleep 8` | relancer `analytics`, et lui laisser le temps de relire le topic avant d'afficher son total |

Si vous avez terminé des courses avant cette étape, le total a augmenté : le topic garde toutes les courses terminées depuis l'étape 02, et MongoDB ne connaissait que celles de cette étape ; ce premier rejeu a rangé les anciennes. Si vous avez rattrapé l'étape 06 sans terminer de course, il n'a pas changé. Relancez le même bloc :

```exec
cd ~/byte-layers/microservices/hopla && docker compose logs analytics | grep "chiffre d'affaires" | tail -1 && docker compose stop analytics && docker compose exec kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --group analytics --reset-offsets --to-earliest --topic ride-events --execute && docker compose up -d --wait analytics && sleep 8 && docker compose logs analytics | grep "chiffre d'affaires" | tail -1
```

Cette fois, le total après le rejeu est le même qu'avant, en nombre de courses comme en chiffre d'affaires : chaque événement relu a retrouvé son document. Avec des totaux gardés en mémoire et additionnés à chaque message, ce rejeu les aurait comptés une seconde fois.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
n=$(docker compose exec -T postgres psql -U rides -d rides -tAc "select count(*) from rides where status = 'completed'")
[ "${n:-0}" -ge 3 ] || { echo "La base de rides compte $n course(s) terminée(s), on en attend au moins 3 : relancez sh tools/complete-rides.sh 3."; exit 1; }
f=$(docker compose exec -T postgres psql -U invoicing -d invoicing -tAc "select count(*) from invoices")
[ "${f:-0}" -ge 3 ] || { echo "La base d'invoicing compte $f facture(s), on en attend au moins 3 : docker compose logs invoicing"; exit 1; }
m=$(docker compose exec -T mongo mongosh --quiet analytics --eval 'db.completed_rides.countDocuments()')
k=$(docker compose exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9094 --topic ride-events --from-beginning --timeout-ms 8000 --property print.key=true --property print.value=false 2>/dev/null | grep -E '^[0-9a-f-]{36}$' | sort -u | wc -l | tr -d ' ')
[ "$m" = "$k" ] || { echo "MongoDB compte $m course(s), le topic en contient $k : relancez le rejeu d'analytics."; exit 1; }
echo "Les données survivent au redémarrage, et un rejeu ne compte pas deux fois."
```

> ⚖️ **Une base par service a un prix.** Plus de jointure entre courses et factures : une question qui croise les deux (« les courses terminées sans facture ») demande d'interroger deux services, ou de tenir une copie alimentée par les événements. Et une opération qui touche deux bases n'a plus de transaction commune : on la découpe en étapes locales, chacune avec une action qui l'annule si une étape suivante échoue. C'est le motif *saga*.

## 07.7 - Committer l'étape

Committez votre travail dans Git :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 07 : une base par service, PostgreSQL et MongoDB"
```

Les données restent dans les volumes `pg-data` et `mongo-data` déclarés dans `compose.yaml` : `docker compose down` les garde, `docker compose down -v` les efface.

## Récap

- **Une base par service** (*database per service*) : chaque service ouvre seul sa base, avec son utilisateur ; les autres passent par ses messages ou ses événements.
- **La base selon le besoin** : PostgreSQL pour des lignes de forme fixe, avec contraintes et mises à jour (`rides`, `invoicing`) ; MongoDB pour des **documents** qu'on ajoute et qu'on agrège (`analytics`).
- Un **dépôt** (*repository*) isole le SQL du service ; les **paramètres** `$1`, `$2` évitent l'injection SQL.
- La **clé primaire** et l'**upsert** rendent le traitement d'un événement **idempotent** : relu deux fois, compté une fois.
- Le prix : plus de jointure ni de transaction entre services.

L'étape suivante, facultative, déploie Hopla sur un orchestrateur, Docker Swarm.
