---
title: "08 - Facultatif : déployer Hopla sur un orchestrateur, Docker Swarm"
description: "Décrire Hopla comme une pile Swarm, la déployer sur un Swarm d'un seul nœud, puis voir l'orchestrateur relancer les services qui tombent, répartir les appels entre deux exemplaires de pricing et les mettre à jour un par un, sans erreur pour les utilisateurs."
---

Avec Compose, Hopla tourne sur une machine, et c'est vous qui le surveillez : un conteneur qui tombe reste tombé (sauf politique de redémarrage), une mise à jour arrête puis relance le service. Un **orchestrateur** prend ce travail : vous lui décrivez l'**état voulu** (quels services, combien d'exemplaires, comment les mettre à jour), et il le maintient, sur une ou plusieurs machines, en relançant ce qui tombe.

**Docker Swarm** est l'orchestrateur intégré à Docker : il lit le même format de fichier que Compose. Le plus répandu en entreprise est **Kubernetes**, plus riche et plus lourd à installer ; les idées de cette étape (état voulu, exemplaires, mise à jour progressive, découverte par nom) s'y retrouvent.

| Swarm | Ce que c'est |
|---|---|
| **nœud** (*node*) | une machine du Swarm ; ici une seule, la vôtre |
| **pile** (*stack*) | une application décrite par un fichier Compose, déployée d'un coup |
| **service** | un service de la pile, avec son nombre d'exemplaires voulu |
| **tâche** (*task*) | un exemplaire d'un service : un conteneur que Swarm lance, surveille et remplace |

**Cette étape est facultative**, en dehors de l'objectif du lab. Vous écrivez une partie du fichier de la pile, puis vous observez l'orchestrateur par des expériences (🧪).

Vous partez de votre projet de fin d'étape 07. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 07` (voir l'introduction du lab).

## 08.1 - Passer Docker en mode Swarm

Cette section prépare la machine ; elle ne fait pas partie de l'exercice. La pile Swarm publiera les mêmes ports que Compose : arrêtez d'abord l'application Compose. `docker compose down`, sans `-v`, garde ses volumes et ses données.

```exec
cd ~/byte-layers/microservices/hopla && docker compose down
```

Puis passez Docker en mode Swarm, s'il ne l'est pas déjà :

```exec
cd ~/byte-layers/microservices/hopla && if [ "$(docker info --format '{{.Swarm.LocalNodeState}}')" = active ]; then echo "Swarm déjà actif : rien à faire."; else docker swarm init && touch .swarm-created; fi
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `docker info --format '{{.Swarm.LocalNodeState}}'` | l'état Swarm de votre Docker : `active` ou `inactive` |
> | `docker swarm init` | faire de votre machine un Swarm d'un nœud, qui en est le **manager** (celui qui décide où tournent les tâches) |
> | `touch .swarm-created` | laisser une trace dans le projet : le bloc qui démonte la pile, à la fin de l'étape, ne quittera Swarm que si c'est ce bloc-ci qui l'a activé |

> ⚠️ **Si `docker swarm init` demande une adresse** (« could not choose an IP address to advertise »), votre machine a plusieurs interfaces réseau : relancez-le avec `--advertise-addr 127.0.0.1`, puis `touch .swarm-created`.

```verify
docker info --format '{{.Swarm.LocalNodeState}}' | grep -qx active || { echo "Docker n'est pas en mode Swarm : docker swarm init"; exit 1; }
echo "Docker est en mode Swarm."
```

## 08.2 - Construire les images

Swarm ne construit rien : `docker stack deploy` ignore `build:`, il lance des **images** déjà construites. `docker compose build` construit celles des six services de l'application (`pricing`, `rides`, `gateway`, `invoicing`, `notifications`, `analytics`), et nomme chacune d'après le nom du projet Compose (`name: hopla`, en tête de `compose.yaml`) et celui du service : `hopla-pricing`, `hopla-rides`…

```exec
cd ~/byte-layers/microservices/hopla && docker compose build && docker image ls --filter 'reference=hopla-*'
```

```verify
for s in pricing rides gateway invoicing notifications analytics; do docker image inspect hopla-$s >/dev/null 2>&1 || { echo "L'image hopla-$s manque : docker compose build"; exit 1; }; done
echo "Les six images de Hopla sont construites."
```

> ⚖️ **Un vrai Swarm a plusieurs nœuds, qui ne voient pas les images de votre machine.** Il faut alors les pousser dans un **registre** (Docker Hub, GitLab, un registre privé), avec un nom qui l'inclut (`registry.example.com/hopla/pricing:1.4.0`) et une version, pas `latest`. Sur un nœud unique, les images locales suffisent.

## 08.3 - À écrire : décrire la pile Swarm

<!-- goal: configure -->

Le fichier de la pile, `compose.swarm.yaml`, reprend `compose.yaml` avec ce qui change pour Swarm. Le bloc suivant écrit la partie de ce fichier qui décrit l'infrastructure (Kafka, les bases, Keycloak, Kong) ; ce qui y change par rapport à `compose.yaml` est détaillé sous le bloc. Il crée aussi le mot de passe d'administration de PostgreSQL, au hasard, et l'écarte de Git par `.gitignore`.

```exec
cd ~/byte-layers/microservices/hopla && cat > compose.swarm.yaml <<'EOF'
# Hopla sur Docker Swarm : docker stack deploy -c compose.swarm.yaml hopla-swarm
# Pas de build ici : Swarm lance des images déjà construites (docker compose build).

services:
  kafka:
    image: apache/kafka:4.4.0
    hostname: kafka
    environment:
      KAFKA_NODE_ID: 1
      KAFKA_PROCESS_ROLES: broker,controller
      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@kafka:9093
      KAFKA_LISTENERS: DOCKER://:9094,CONTROLLER://:9093
      KAFKA_ADVERTISED_LISTENERS: DOCKER://kafka:9094
      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: DOCKER:PLAINTEXT,CONTROLLER:PLAINTEXT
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
    deploy:
      mode: replicated-job
      restart_policy:
        condition: on-failure
        delay: 5s

  postgres:
    image: postgres:18.1-alpine
    environment:
      POSTGRES_PASSWORD_FILE: /run/secrets/postgres-password
    secrets:
      - postgres-password
    configs:
      - source: postgres-init
        target: /docker-entrypoint-initdb.d/init.sql
    volumes:
      - pg-data:/var/lib/postgresql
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

  keycloak:
    image: quay.io/keycloak/keycloak:26.8.2
    command: ["start-dev", "--import-realm"]
    environment:
      KC_BOOTSTRAP_ADMIN_USERNAME: admin
      KC_BOOTSTRAP_ADMIN_PASSWORD: admin
      KC_HOSTNAME: http://localhost:28760
      JAVA_OPTS_KC_HEAP: -Xms64m -Xmx512m
    configs:
      - source: keycloak-realm
        target: /opt/keycloak/data/import/realm.json
    ports:
      - "28760:8080"

  kong:
    image: kong:3.9.5
    environment:
      KONG_DATABASE: "off"
      KONG_DECLARATIVE_CONFIG: /kong/kong.yml
      KONG_PROXY_LISTEN: 0.0.0.0:8000
      KONG_ADMIN_LISTEN: 0.0.0.0:8001
      KONG_ADMIN_GUI_LISTEN: 0.0.0.0:8002
      KONG_ADMIN_GUI_API_URL: http://127.0.0.1:28741
    configs:
      - source: kong-config
        target: /kong/kong.yml
    ports:
      - "28740:8000"
      - "28741:8001"
      - "28742:8002"

  # Les services de l'application, construits par docker compose build : à écrire en 08.3.

configs:
  kong-config:
    file: ./ops/kong/kong.yml
  keycloak-realm:
    file: ./ops/keycloak/realm.json
  postgres-init:
    file: ./ops/postgres/init.sql

secrets:
  postgres-password:
    file: ./ops/postgres/password.txt

volumes:
  kafka-data:
  pg-data:
  mongo-data:
EOF
node -e "console.log(require('crypto').randomBytes(16).toString('hex'))" > ops/postgres/password.txt
printf 'ops/postgres/password.txt\n.swarm-created\n' >> .gitignore
```

| Ce qui change | Pourquoi |
|---|---|
| ni `name:` ni `depends_on:` | le nom de la pile se donne au déploiement ; Swarm ne sait pas attendre un autre service : une tâche qui échoue parce que Kafka n'est pas prêt est relancée |
| `kafka-init` en `mode: replicated-job` | une **tâche ponctuelle** : elle s'arrête une fois le topic créé, et n'est relancée qu'en cas d'échec (`on-failure`) |
| `configs:` à la place des montages de `./ops` | une **config** Swarm : un fichier que Swarm garde et pose dans le conteneur, sur n'importe quel nœud, là où un montage n'existe que sur votre machine |
| `secrets:` et `POSTGRES_PASSWORD_FILE` | un **secret** : comme une config, mais chiffré par Swarm, et posé dans `/run/secrets/postgres-password` ; l'image PostgreSQL lit son mot de passe dans le fichier nommé par `POSTGRES_PASSWORD_FILE` |
| `ports:` sans `127.0.0.1` | Swarm publie un port sur toutes les adresses de la machine, par le réseau qu'il crée pour recevoir le trafic de l'extérieur (*ingress*) |
| Kafka sans écoute `HOST` | Kafka n'annonce plus l'adresse `127.0.0.1:28730`, celle des programmes lancés sur votre machine : depuis l'étape 05, tous tournent en conteneurs et le joignent par `kafka:9094` |

🚧 **À écrire** : sous `services:`, à la place du commentaire, ajoutez les six services de l'application : `pricing`, `rides`, `gateway`, `invoicing`, `notifications`, `analytics`. Pour chacun, reprenez de `compose.yaml` son `environment` et son `healthcheck` s'il en a un, sans `build:` ni `depends_on:`, avec à la place son image `hopla-<service>`, construite par `docker compose build`. Pour `pricing`, ajoutez une section `deploy:` qui demande **deux exemplaires**, et une **mise à jour progressive** : un exemplaire à la fois, le nouveau démarré avant d'arrêter l'ancien, retour à la version précédente si la mise à jour échoue.

📖 [La section `deploy` du format Compose](https://docs.docker.com/reference/compose-file/deploy/), [déployer une pile](https://docs.docker.com/engine/swarm/stack-deploy/).

```hint
L'image d'un service : `image: hopla-pricing`. La section `deploy:` de `pricing` a deux clés : `replicas`, et `update_config` avec `parallelism`, `order` (`start-first` ou `stop-first`) et `failure_action`. Pour vérifier votre fichier sans rien déployer : `docker stack config -c compose.swarm.yaml`, qui affiche la pile telle que Swarm la lit, ou une erreur.
```

````solution
`compose.swarm.yaml`, les six services de l'application, sous le commentaire :

```yaml
  pricing:
    image: hopla-pricing
    environment:
      PRICING_HOST: 0.0.0.0
    healthcheck:
      test: ["CMD", "node", "-e", "require('net').connect(28712, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))"]
      interval: 5s
      retries: 10
    deploy:
      replicas: 2
      update_config:
        parallelism: 1
        order: start-first
        failure_action: rollback

  rides:
    image: hopla-rides
    environment:
      DATABASE_URL: postgres://rides:rides@postgres:5432/rides
      KAFKA_BROKERS: kafka:9094
      RIDES_HOST: 0.0.0.0
      PRICING_HOST: pricing
    healthcheck:
      test: ["CMD", "node", "-e", "require('net').connect(28711, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))"]
      interval: 5s
      retries: 10

  gateway:
    image: hopla-gateway
    environment:
      GATEWAY_HOST: 0.0.0.0
      RIDES_HOST: rides
    healthcheck:
      test: ["CMD", "node", "-e", "require('net').connect(28700, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))"]
      interval: 5s
      retries: 10

  invoicing:
    image: hopla-invoicing
    environment:
      DATABASE_URL: postgres://invoicing:invoicing@postgres:5432/invoicing
      KAFKA_BROKERS: kafka:9094

  notifications:
    image: hopla-notifications
    environment:
      KAFKA_BROKERS: kafka:9094

  analytics:
    image: hopla-analytics
    environment:
      MONGO_URL: mongodb://mongo:27017
      KAFKA_BROKERS: kafka:9094
```
````

```verify
cd ~/byte-layers/microservices/hopla || exit 1
cfg=$(docker stack config -c compose.swarm.yaml 2>&1) || { echo "compose.swarm.yaml ne se lit pas :"; echo "$cfg" | tail -5; exit 1; }
for s in pricing rides gateway invoicing notifications analytics; do echo "$cfg" | grep -q "image: hopla-$s$" || { echo "Le service $s n'a pas l'image hopla-$s."; exit 1; }; done
echo "$cfg" | grep -q 'build:' && { echo "Il reste un build: dans compose.swarm.yaml : Swarm l'ignore, mettez image: à la place."; exit 1; }
echo "$cfg" | grep -q 'replicas: 2' || { echo "pricing ne demande pas deux exemplaires (deploy: replicas: 2)."; exit 1; }
echo "$cfg" | grep -q 'order: start-first' || { echo "La mise à jour de pricing ne démarre pas le nouvel exemplaire d'abord (update_config: order: start-first)."; exit 1; }
grep -q 'password.txt' .gitignore || { echo "ops/postgres/password.txt n'est pas dans .gitignore."; exit 1; }
echo "compose.swarm.yaml décrit toute la pile."
```

## 08.4 - Déployer la pile

<!-- goal: run -->

Déployez la pile sous le nom `hopla-swarm`. Chaque service prend ce nom en préfixe (`hopla-swarm_pricing`) ; à l'intérieur de la pile, les services se joignent toujours par leur nom court (`pricing`, `kafka`), comme sous Compose. Le bloc attend ensuite que chaque service ait tous ses exemplaires (une à deux minutes) :

```exec
cd ~/byte-layers/microservices/hopla && docker stack deploy -c compose.swarm.yaml hopla-swarm && until [ -z "$(docker service ls --filter name=hopla-swarm --format '{{.Name}} {{.Replicas}}' | grep -v completed | awk '{split($2, r, "/"); if (r[1] != r[2]) print}')" ]; do sleep 3; done; docker service ls --filter name=hopla-swarm
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `docker stack deploy -c compose.swarm.yaml hopla-swarm` | créer ou mettre à jour la pile `hopla-swarm` d'après le fichier |
> | `docker service ls --format '{{.Name}} {{.Replicas}}'` | chaque service et ses exemplaires, `prêts/voulus` (`2/2`) |
> | `grep -v completed \| awk '…'` | garder les services dont les deux nombres diffèrent, sauf la tâche ponctuelle terminée (`completed`) |
> | `until [ -z "$(…)" ]; do sleep 3; done` | recommencer toutes les 3 secondes, jusqu'à ce que cette liste soit vide |

La colonne `REPLICAS` indique `2/2` pour `pricing`, `1/1` pour les autres, et `0/1 (1/1 completed)` pour `kafka-init`, qui a fini son travail.

🧪 Swarm ne sait pas attendre Kafka ni PostgreSQL : que sont devenues les tâches lancées avant que Kafka et PostgreSQL soient prêts ? Regardez l'historique des tâches d'`invoicing` :

```exec
docker service ps hopla-swarm_invoicing --format '{{.Name}}  {{.CurrentState}}  {{.Error}}'
```

Selon l'ordre dans lequel les services ont démarré, zéro, une ou plusieurs lignes `Failed … non-zero exit (1)` : l'exemplaire est tombé, faute de Kafka ou de base prête. Swarm en a lancé un autre, jusqu'à ce qu'il tienne (`Running`). C'est l'état voulu (« un exemplaire d'`invoicing` qui tourne ») qui est maintenu, pas un ordre de démarrage.

Puis faites passer trois courses par Kong : `tools/complete-rides.sh 3` fait demander trois courses par `alice` et les fait terminer par `bob`, avec leurs jetons Keycloak.

```exec
cd ~/byte-layers/microservices/hopla && until curl -s -o /dev/null http://127.0.0.1:28760/realms/hopla; do sleep 2; done && sh tools/complete-rides.sh 3
```

```verify
for s in kafka postgres mongo keycloak kong rides gateway invoicing notifications analytics; do docker service ls --format '{{.Name}} {{.Replicas}}' | grep -qx "hopla-swarm_$s 1/1" || { echo "Le service hopla-swarm_$s n'a pas son exemplaire : docker service ps hopla-swarm_$s --no-trunc"; exit 1; }; done
[ "$(docker service ls --filter name=hopla-swarm_pricing --format '{{.Replicas}}')" = 2/2 ] || { echo "pricing n'a pas ses deux exemplaires : docker service ps hopla-swarm_pricing"; exit 1; }
echo "La pile hopla-swarm tourne, pricing en deux exemplaires."
```

## 08.5 - Laisser Swarm réparer, répartir et mettre à jour 🧪

<!-- goal: observe -->

🧪 Les deux exemplaires de `pricing` demandés par `replicas: 2` travaillent-ils ? `rides` appelle `pricing` par son nom ; Swarm répartit ces appels entre les exemplaires, derrière une **adresse virtuelle** (*VIP*) unique. Comptez les lignes de journal de chaque exemplaire (`hopla-swarm_pricing.1`, `.2`) :

```exec
docker service logs hopla-swarm_pricing 2>/dev/null | cut -d' ' -f1 | cut -d. -f1,2 | sort | uniq -c
```

Les deux exemplaires ont des lignes : chacun a reçu des appels, et a au moins écrit son démarrage.

🧪 Supprimez de force le conteneur du premier exemplaire de `pricing`, comme une panne, puis attendez que le service retrouve ses deux exemplaires :

```exec
docker rm -f $(docker ps -q -f name=hopla-swarm_pricing.1) && until [ "$(docker service ls --filter name=hopla-swarm_pricing --format '{{.Replicas}}')" = 2/2 ]; do sleep 1; done; docker service ps hopla-swarm_pricing --format '{{.Name}}  {{.CurrentState}}  {{.Error}}'
```

`hopla-swarm_pricing.1` est `Running` depuis quelques secondes, au-dessus d'une ligne `Failed … (137)` : le conteneur tué. Personne n'a relancé quoi que ce soit : Swarm a vu un exemplaire de moins que voulu, et en a lancé un autre.

🧪 Mettez à jour `pricing` **pendant que des courses passent**. `--force` relance tous ses exemplaires même sans nouvelle image, comme une nouvelle version. Le bloc lance la mise à jour en arrière-plan (`&`), fait passer dix courses, puis attend la fin de la mise à jour :

```exec
cd ~/byte-layers/microservices/hopla && docker service update --force --detach=false hopla-swarm_pricing > /tmp/hopla-update.log 2>&1 & sleep 2; cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh 10; wait; tail -1 /tmp/hopla-update.log
```

Les dix courses répondent `201`, et la mise à jour finit par « Service hopla-swarm_pricing converged ». Avec la mise à jour progressive demandée dans `compose.swarm.yaml` (`parallelism: 1` et `order: start-first`), Swarm démarre un nouvel exemplaire, attend qu'il soit sain (son `healthcheck`), puis arrête un ancien : `pricing` n'est jamais sans exemplaire prêt.

> 💡 **Changer le nombre d'exemplaires** : `docker service scale hopla-swarm_pricing=3`. Mais le fichier reste la référence : le prochain `docker stack deploy` remet `replicas: 2`. Pour revenir à la version d'avant une mise à jour : `docker service rollback hopla-swarm_pricing`.

> ⚖️ **Ce que ce Swarm d'un nœud ne montre pas.** Si votre machine tombe, tout tombe : la tenue aux pannes vient de plusieurs nœuds, et de trois managers (ou cinq) : une décision de Swarm demande l'accord de la majorité d'entre eux, ce qui reste possible si l'un tombe. Et un service qui garde des données (PostgreSQL, Kafka, MongoDB) ne se déplace pas d'un nœud à l'autre avec son volume local : on l'attache à un nœud, ou on le laisse à un service géré.

```verify
for i in $(seq 1 30); do r=$(docker service ls --filter name=hopla-swarm_pricing --format '{{.Replicas}}'); [ "$r" = 2/2 ] && break; sleep 1; done
[ "$r" = 2/2 ] || { echo "pricing a $r exemplaire(s) prêts, on en attend 2/2 : docker service ps hopla-swarm_pricing"; exit 1; }
docker service inspect hopla-swarm_pricing --format '{{.UpdateStatus.State}}' | grep -q completed || { echo "La mise à jour de pricing n'est pas terminée : docker service ps hopla-swarm_pricing"; exit 1; }
echo "Swarm a réparé et mis à jour pricing."
```

## 08.6 - Committer, puis démonter la pile

Committez le fichier de la pile. Le mot de passe de PostgreSQL, `ops/postgres/password.txt`, listé dans `.gitignore`, reste hors du dépôt :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 08 : Hopla en pile Swarm" && git status --short --ignored ops/postgres
```

`!! ops/postgres/password.txt` : `!!` est la marque de Git pour un fichier ignoré.

Retirez la pile, puis les volumes de la pile une fois tous ses conteneurs arrêtés. Si Swarm a été activé par le bloc du début de l'étape, celui-ci le désactive (`docker swarm leave --force`) ; s'il l'était déjà avant, il n'y touche pas :

```exec
cd ~/byte-layers/microservices/hopla && docker stack rm hopla-swarm && until [ -z "$(docker ps -aq -f label=com.docker.stack.namespace=hopla-swarm)" ]; do sleep 2; done; until docker volume rm hopla-swarm_kafka-data hopla-swarm_pg-data hopla-swarm_mongo-data >/dev/null 2>&1; do sleep 2; done; if [ -e .swarm-created ]; then docker swarm leave --force && rm .swarm-created; fi; docker stack ls
```

L'application Compose de l'étape 07 se relance avec `docker compose up -d --wait`, et retrouve ses données : `docker compose down`, sans `-v`, a gardé ses volumes.

```verify
docker stack ls --format '{{.Name}}' | grep -qx hopla-swarm && { echo "La pile hopla-swarm tourne encore : docker stack rm hopla-swarm"; exit 1; }
echo "La pile hopla-swarm est retirée."
```

## Récap

- Un **orchestrateur** maintient un **état voulu** : quels services, combien d'exemplaires, comment les mettre à jour. **Docker Swarm**, intégré à Docker, lit le format Compose ; **Kubernetes** applique les mêmes idées.
- Une **pile** se déploie avec `docker stack deploy`, à partir d'**images** déjà construites ; `configs` et **secrets** remplacent les fichiers montés de la machine.
- Swarm relance une **tâche** qui tombe, répartit les appels entre les exemplaires d'un service derrière une adresse virtuelle, et le **met à jour progressivement** (`update_config`), sans interruption quand le nouvel exemplaire démarre d'abord.
- Ce qui reste à faire pour la production : plusieurs nœuds et managers, un registre d'images, des services de données attachés à un nœud ou gérés.

Le lab Hopla s'arrête ici : de trois services en TCP à une pile orchestrée, avec ses files, sa passerelle, sa découverte, ses jetons et ses bases.
