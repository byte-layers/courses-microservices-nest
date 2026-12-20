---
title: "07 - Tout en conteneurs : Compose trouve les services par leur nom"
description: "Construire une image par service avec un seul Dockerfile, décrire toute l'application dans Compose, et voir le DNS de Docker remplacer le registre sans changer le code des services : la configuration suffit."
---

Jusqu'ici, les services de Hopla tournent sur votre machine, chacun dans son terminal, et seuls les outils tiers (Kafka, Kong, Consul, Keycloak, les bases) sont dans des conteneurs. En production, on ne lance pas six terminaux : chaque service est une **image** Docker, et une plateforme d'exécution de conteneurs démarre les conteneurs, les relance, en ajoute : ici **Docker Compose**, en production un orchestrateur comme Swarm ou Kubernetes.

Cette plateforme fait aussi la **découverte de services**. Dans un réseau Compose, chaque service est joignable **par son nom** : `rides` appelle `pricing` à l'adresse `pricing`, et le **DNS de Docker** donne l'adresse du conteneur, ou de chaque exemplaire s'il y en a plusieurs.

C'est la plateforme, et non plus chaque service, qui tient la liste des exemplaires : Consul n'a plus de raison d'être ici. Le code, lui, ne change pas : depuis l'étape 04, sans `CONSUL_URL`, `rides` appelle l'adresse que lui donne `PRICING_HOST`, et dans Compose cette adresse sera un **nom**, `pricing`.

On parle de découverte **côté serveur** : sur Swarm ou Kubernetes, une seule adresse IP virtuelle, placée devant tous les exemplaires, choisit en plus l'exemplaire à chaque connexion ; Compose, lui, ne donne que les adresses des exemplaires, et on verra en 07.5 ce que ce manque change.

```mermaid
flowchart LR
  A[appli passager] -- "clé, port 28740" --> K[kong]
  subgraph réseau Compose
    K -- "http://gateway:28700" --> G[gateway]
    G -- "rides:28711" --> R[rides]
    R -- "pricing:28712" --> P[pricing]
    R -- "kafka:9094" --> KF[(kafka)]
    KF --> I[invoicing, notifications, analytics]
    R --> D[(postgres)]
    I --> D2[(postgres, mongo)]
  end
```

**Cette étape est à écrire**, avec des indices et une solution pour chaque partie : un Dockerfile de référence est donné pour `pricing`, vous en tirez le Dockerfile de tous les services (07.3), puis vous écrivez dans Compose les services `pricing`, `rides` et `gateway` (07.4). Le reste est fourni.

Vous partez de votre projet de fin d'étape 06. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 06` (voir l'introduction du lab).

## 07.1 - Passer des adresses de la machine aux noms des services

<!-- goal: configure -->

Les services vont tourner dans des conteneurs, Compose les lancera. Arrêtez ceux qui tournent sur votre machine (Ctrl+C dans chaque terminal), puis les conteneurs de l'étape 06 ; sans `-v`, les données de Kafka et des bases restent dans leurs volumes :

```exec
cd ~/byte-layers/microservices/hopla && docker compose down
```

Le code des services ne bouge pas, on change seulement les adresses. Chaque service lit déjà les siennes dans des variables d'environnement ; Compose leur donnera d'autres valeurs que vos fichiers `config/` :

| Variable | Sur votre machine | Dans Compose |
|---|---|---|
| `CONSUL_URL` | `http://127.0.0.1:28750` | absente : pas de registre |
| `PRICING_HOST`, pour `rides` | absente : Consul donne l'adresse | `pricing` |
| `RIDES_HOST`, pour `gateway` | absente : `127.0.0.1` | `rides` |
| `KAFKA_BROKERS` | absente : `127.0.0.1:28730` | `kafka:9094` |
| `DATABASE_URL`, pour `rides` | `…@127.0.0.1:28780/rides` | `…@postgres:5432/rides` |
| `MONGO_URL` | `mongodb://127.0.0.1:28781` | `mongodb://mongo:27017` |

Kong, lui, garde l'adresse de la gateway dans son propre fichier, `ops/kong/kong.yml`. Remplacez-la par le nom du service, `gateway`, avec la commande `sed` de l'étape 04 :

```exec
cd ~/byte-layers/microservices/hopla && sed -i.bak 's|url: http://host.docker.internal:28700|url: http://gateway:28700|' ops/kong/kong.yml && rm ops/kong/kong.yml.bak
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'http://gateway:28700' ops/kong/kong.yml || { echo "kong.yml ne joint pas la gateway par son nom : relancez le bloc qui modifie ce fichier."; exit 1; }
grep -q 'KAFKA_BROKERS' libs/contracts/src/index.ts || { echo "libs/contracts/src/index.ts ne lit pas KAFKA_BROKERS : refaites la fin de la section 04.3."; exit 1; }
for port in 28700 28711 28712; do node -e "require('net').connect($port, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))" && { echo "Un service écoute encore sur le port $port : arrêtez-le (Ctrl+C dans son terminal)."; exit 1; }; done
echo "Les adresses sont prêtes, et plus aucun service ne tourne sur la machine."
```

## 07.2 - Construire l'image de pricing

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
| `COPY . .` puis `RUN npx nest build pricing` | copier le code et construire `pricing` : `dist/apps/pricing/main.js`, qui embarque aussi `@hopla/contracts` et `@hopla/registry` |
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
| pas de `CONSUL_URL` | `pricing` ne s'inscrit nulle part : son journal dit « sans Consul : adresse fixe » |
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

## 07.3 - À écrire : construire tous les services avec un seul Dockerfile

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

## 07.4 - À écrire : décrire toute l'application dans Compose

<!-- goal: configure, connect, run -->

Les six services doivent maintenant tourner ensemble, dans un même réseau. Compose construit chaque image avec le `Dockerfile` et l'argument `APP`, et démarre les conteneurs **dans l'ordre** : un service ne démarre que lorsque ceux dont il dépend sont prêts.

Le bloc suivant réécrit `compose.yaml` : Kafka, la création du topic, les bases, Kong, Keycloak et les trois services qui lisent Kafka sont écrits ; `pricing`, `rides` et `gateway` sont à écrire.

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
      test: ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "postgres"]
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

Ce qui change par rapport à l'étape 06 :

| Élément | Rôle |
|---|---|
| plus de `consul` | le DNS de Docker le remplace |
| `kafka`, `postgres` et `mongo` sans `ports` | plus joignables depuis votre machine, seulement depuis le réseau Compose, par leur nom |
| `healthcheck` de `kafka` | Kafka est **prêt** quand il répond à `kafka-topics.sh --list` |
| `kafka-init` | un conteneur qui crée le topic `ride-events` puis s'arrête ; `--if-not-exists` le rend rejouable |
| `depends_on` avec `condition` | `service_healthy` : attendre que le healthcheck passe ; `service_completed_successfully` : attendre qu'un conteneur ait fini sans erreur |
| `kong` sans `extra_hosts` | Kong joint la gateway par son nom, dans le réseau Compose ; il est publié sur votre machine, comme Keycloak, qui délivre les jetons ; rien d'autre ne l'est |

🚧 **À écrire** : les services `pricing`, `rides` et `gateway`, sur le modèle d'`invoicing`. Aucun n'a de `CONSUL_URL`. Écrivez d'abord `pricing` en vous aidant de la liste et de l'indice ; `rides` et `gateway` suivent le même motif, avec moins d'aide. Chacun a :

- un `build` avec `context: .` et l'argument `APP` ;
- un `environment` : l'adresse d'écoute, `0.0.0.0`, dans la variable du service (`PRICING_HOST` pour `pricing`, `RIDES_HOST` pour `rides`, `GATEWAY_HOST` pour `gateway`) ; pour `rides`, en plus, `KAFKA_BROKERS`, `PRICING_HOST` pour l'adresse de `pricing`, par son **nom**, et `DATABASE_URL` pour sa base, utilisateur et mot de passe `rides` ; pour `gateway`, `RIDES_HOST` pour l'adresse de `rides` ;
- un `healthcheck` qui ouvre une connexion TCP sur le port du service (28712 pour `pricing`, 28711 pour `rides`, 28700 pour `gateway`) ; un test TCP, car `pricing` et `rides` ne parlent pas HTTP ; la commande est en Node.js, car l'image Alpine n'a pas `curl` :

```text
["CMD", "node", "-e", "require('net').connect(28712, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))"]
```

- pour `rides` et `gateway`, un `depends_on` : `rides` attend que `pricing` et `postgres` soient en bonne santé et que `kafka-init` ait créé le topic `ride-events` ; `gateway` attend que `rides` soit en bonne santé.

Puis construisez les images et démarrez tout. `--wait` rend la main quand tous les services sont démarrés et en bonne santé, Kong compris (comptez une à deux minutes) :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --build --wait
```

📖 [Les healthchecks dans Compose](https://docs.docker.com/reference/compose-file/services/#healthcheck), [`depends_on`](https://docs.docker.com/reference/compose-file/services/#depends_on), [le réseau de Compose](https://docs.docker.com/compose/how-tos/networking/).

```hint
Dans le conteneur `rides`, `RIDES_HOST: 0.0.0.0` dit où écouter, et `PRICING_HOST: pricing` où joindre `pricing` : chaque conteneur a ses propres variables. Pour le healthcheck, remplacez 28712 par le port du service, et ajoutez `interval: 5s` : sans lui, Docker attend 30 secondes entre deux tests, et chaque démarrage s'allonge. Un `depends_on` avec condition s'écrit `pricing:` puis, en dessous, `condition: service_healthy`. Si un service reste `unhealthy`, lisez ses journaux : `docker compose logs rides`.
```

````solution
`compose.yaml`, les trois services (à leur place, entre `mongo` et `invoicing`) :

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
```
````

Keycloak n'a pas de healthcheck, `--wait` ne l'attend donc pas. Attendez qu'il réponde avant de lui demander des jetons :

```exec
until curl -sf -o /dev/null http://127.0.0.1:28760/realms/hopla; do sleep 2; done; echo "Keycloak est prêt"
```

Demandez puis terminez une course **par Kong**, avec l'outil `tools/complete-rides.sh`, puis attendez la facture dans le journal d'`invoicing`, trente secondes au plus :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh && for i in $(seq 1 15); do docker compose logs invoicing | grep 'prête' && break; sleep 2; done
```

`course … terminée : 201`, et le journal d'`invoicing` affiche sa facture : la chaîne qui va de Kong à `pricing` en passant par la gateway et `rides`, puis de `rides` à `invoicing` par Kafka, tourne entièrement dans des conteneurs. La gateway, elle, n'est plus joignable directement : `curl http://127.0.0.1:28700/rides/x` échoue. Le jeton falsifié de la section 05.5 n'a plus ce passage.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
for s in kafka postgres mongo keycloak pricing rides gateway kong invoicing notifications analytics; do docker compose ps --services --status running 2>/dev/null | grep -qx $s || { echo "Le service $s ne tourne pas : lisez docker compose logs $s."; exit 1; }; done
for s in pricing rides gateway; do h=$(docker inspect -f '{{.State.Health.Status}}' $(docker compose ps -q $s | head -1) 2>/dev/null); [ "$h" = healthy ] || { echo "Le service $s est « $h », pas healthy : vérifiez son healthcheck et lisez docker compose logs $s."; exit 1; }; done
A=$(sh tools/token.sh alice)
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
[ "$code" = 201 ] || { echo "Une demande de course par Kong répond $code au lieu de 201."; exit 1; }
curl -s -o /dev/null --max-time 2 http://127.0.0.1:28700/rides/x && { echo "La gateway répond encore sur le port 28700 de votre machine : un service local tourne-t-il encore, ou gateway a-t-il des ports ?"; exit 1; }
echo "Toute l'application tourne dans Compose, derrière Kong."
```

## 07.5 - 🧪 Lancer trois exemplaires de pricing

<!-- goal: observe -->

Avec Compose, ajouter des exemplaires est une option : `--scale`. Lancez-en trois :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --scale pricing=3
```

Le nom `pricing` désigne maintenant trois conteneurs. Demandez au DNS de Docker, depuis le conteneur `rides`, les adresses derrière ce nom :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec rides node -e "require('dns').promises.lookup('pricing', { all: true }).then(console.log)"
```

Trois adresses : le DNS **trouve** les trois exemplaires, sans registre. Demandez six courses :

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
for i in 1 2 3 4 5 6; do curl -s -o /dev/null -w '%{http_code} ' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'; done; echo
```

Puis regardez quels conteneurs ont fait les estimations :

```exec
cd ~/byte-layers/microservices/hopla && docker compose logs pricing --since 60s | grep estimation
```

Compose commence chaque ligne du journal par le nom du conteneur : les six lignes commencent par `pricing-1`, **un seul** exemplaire a travaillé. Le client TCP de Nest ouvre **une** connexion à `pricing` au premier appel, et la garde : le DNS n'est interrogé qu'à cette ouverture. Arrêtez ce conteneur, `hopla-pricing-1` (Compose nomme ses conteneurs projet-service-numéro) :

```exec
docker stop hopla-pricing-1
```

Redemandez six courses. La première ligne note l'heure dans un fichier, pour ne lire ensuite que les journaux écrits après :

```exec
date +%s > /tmp/hopla-debut
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
for i in 1 2 3 4 5 6; do curl -s -o /dev/null -w '%{http_code} ' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'; done; echo
```

Et relisez le journal des deux exemplaires qui restent :

```exec
cd ~/byte-layers/microservices/hopla && docker compose logs pricing --since "$(cat /tmp/hopla-debut)" | grep estimation
```

Six `201` : la connexion vers `pricing-1` s'est fermée avec lui, `rides` en a ouvert une autre, le DNS donne un exemplaire vivant, et les six estimations viennent de `pricing-2` ou de `pricing-3`, d'un seul des deux.

> ⚖️ **Trouver n'est pas répartir.** Le DNS trouve les exemplaires, mais avec une connexion gardée ouverte, un seul travaille. Pour répartir la charge, il faut répartir **les appels**, pas les connexions : un répartiteur devant les exemplaires, ou un protocole où chaque requête peut partir ailleurs (HTTP, gRPC avec un répartiteur côté client). Le tourniquet de l'étape 04, dans `rides`, répartissait les appels de cette façon : un exemplaire différent à chaque appel.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
n=$(docker compose ps -q pricing 2>/dev/null | wc -l | tr -d ' ')
[ "$n" -ge 2 ] || { echo "On attend au moins deux conteneurs pricing (docker compose up -d --scale pricing=3), on en trouve $n."; exit 1; }
A=$(sh tools/token.sh alice)
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
[ "$code" = 201 ] || { echo "Une demande de course répond $code au lieu de 201."; exit 1; }
echo "Plusieurs exemplaires de pricing, et les courses passent."
```

## 07.6 - Comparer la découverte par registre et par DNS

<!-- goal: observe -->

Repassez `pricing` à un seul exemplaire :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --scale pricing=1
```

La découverte de services côté client (étape 04) et côté serveur (cette étape), côte à côte :

| | Côté client (étape 04, Consul) | Côté serveur (étape 07, DNS de Docker) |
|---|---|---|
| qui tient la liste | un registre, Consul | la plateforme, ici Compose |
| qui s'inscrit | chaque service, dans son code | personne : la plateforme connaît ses conteneurs |
| qui choisit l'exemplaire | l'appelant, `rides` | le DNS donne les adresses ; le client TCP garde une connexion vers une seule d'entre elles |
| ce que fait le code | inscription, signal de vie, recherche | rien de plus qu'appeler une adresse, donnée par **nom** |
| ce qui l'active | `CONSUL_URL` présente | `CONSUL_URL` absente, `PRICING_HOST=pricing` |
| où on rencontre ce modèle | machines virtuelles, services hors conteneurs | Compose, et les orchestrateurs de conteneurs comme Swarm ou Kubernetes |

Les services sont les mêmes dans les deux colonnes : ce qui change, c'est qui connaît les adresses. Le code de Consul reste dans l'image, inactif. Un projet qui ne tournerait plus jamais hors des conteneurs finirait par le retirer : un cas prévu que personne n'utilise est du code à entretenir pour rien.

## 07.7 - Committer l'étape

Committez votre travail dans Git :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 07 : tout en conteneurs, découverte par le DNS"
```

Pour arrêter l'application : `docker compose stop` ; pour la relancer : `docker compose up -d`.

## 07.8 - Facultatif : développer dans Docker

<!-- goal: run -->

Depuis l'étape 00, vous écrivez le code avec des services lancés sur votre machine. On peut aussi coder **dans** le conteneur : vous enregistrez un fichier, le service redémarre dans son conteneur. Les services se trouvent alors par leur nom, même pendant le développement, et Consul ne sert plus du tout.

L'image de l'étape ne convient pas : elle ne contient que le code construit, sans les outils de construction. Écrivez-en une pour le développement, `Dockerfile.dev` :

```exec
cd ~/byte-layers/microservices/hopla && cat > Dockerfile.dev <<'EOF'
# Une image de développement : toutes les dépendances, et nest start --watch.
FROM node:24.24-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG APP
ENV APP=${APP}
CMD ["sh", "-c", "exec npx nest start $APP --watch"]
EOF
```

Un second fichier Compose, `compose.dev.yaml`, ne dit que ce qui change pour `pricing` :

```exec
cd ~/byte-layers/microservices/hopla && cat > compose.dev.yaml <<'EOF'
services:
  pricing:
    image: hopla-pricing-dev
    build:
      dockerfile: Dockerfile.dev
    volumes:
      - ./apps:/app/apps
      - ./libs:/app/libs
EOF
```

| Élément | Rôle |
|---|---|
| `image: hopla-pricing-dev` | un autre nom que `hopla-pricing`, pour ne pas remplacer l'image normale |
| `./apps:/app/apps`, `./libs:/app/libs` | le code de votre machine, visible dans le conteneur ; pas `node_modules`, dont certains modules sont propres à chaque système |

Relancez `pricing` avec les deux fichiers : Compose les lit dans l'ordre, et le second complète le premier.

```exec
cd ~/byte-layers/microservices/hopla && docker compose -f compose.yaml -f compose.dev.yaml up -d --build --wait pricing
```

Suivez son journal dans un terminal :

```exec
label: "journal de pricing (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && docker compose logs -f pricing
```

Dans `apps/pricing/src/pricing.controller.ts`, changez le texte de la ligne de journal, par exemple `estimation en dev de …`, et enregistrez : `pricing` se reconstruit et redémarre dans son conteneur. Une course demandée avec `sh tools/complete-rides.sh` affiche le nouveau texte.

> ⚖️ **Un service à la fois.** Ici, seul le service qu'on modifie est en mode développement, les autres gardent leur image normale : six compilations en continu demanderaient beaucoup à la machine. Ce mode rapproche le développement de la production, au prix d'images à construire et d'un débogueur plus long à brancher que sur un programme lancé directement.

Annulez votre essai, et revenez à l'image normale :

```exec
cd ~/byte-layers/microservices/hopla && git checkout apps/pricing && docker compose up -d --wait pricing
```

📖 [Combiner plusieurs fichiers Compose](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/).

## Récap

- Une **image** par service, construite par un seul `Dockerfile` en deux étapes (*multi-stage*), qui reçoit le nom du service dans un argument `APP`. Les dépendances, copiées avant le code, restent en **cache**.
- **Compose** décrit toute l'application : chaque service, son environnement, son **healthcheck**, et l'ordre de démarrage (`depends_on` avec `condition`). Seuls Kong et Keycloak sont publiés sur votre machine.
- Dans le réseau Compose, chaque service est joignable **par son nom** : le **DNS de Docker** fait la découverte, **côté serveur**, sans registre.
- Le **code des services n'a pas changé** : les mêmes programmes tournent sur la machine ou dans Compose, et les variables d'environnement leur donnent les adresses.
- `--scale` ajoute des exemplaires que le DNS trouve ; mais une connexion TCP gardée ouverte envoie tout au même : **trouver n'est pas répartir**.

Le lab est complet. L'étape suivante, facultative, déploie Hopla sur un orchestrateur, Docker Swarm.
