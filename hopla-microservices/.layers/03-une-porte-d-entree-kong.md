---
title: "03 - Une seule porte d'entrée : clés et quotas avec Kong"
description: "Placer une passerelle d'entrée, Kong, devant la gateway Nest : une clé par application cliente, un quota par application, et une configuration déclarative qu'on lit dans Kong Manager."
---

Hopla ouvre son API à un premier **partenaire**, Acme, qui veut demander des courses depuis son propre programme. Aujourd'hui, la gateway répond à quiconque la joint : elle ne sait pas **qui appelle**, et rien n'empêche un programme mal écrit de l'appeler mille fois par minute.

On pourrait écrire la vérification des clés et le comptage des appels dans la gateway Nest. Mais ce sont des **règles communes** à toutes les applications clientes, les mêmes partout, et des outils les font déjà : on place devant la gateway une **passerelle d'entrée** (*edge gateway*), ici **Kong**, open source, réglé par un seul fichier et livré avec ses plugins de clés et de quotas. La gateway Nest reste à sa place : c'est elle qui appelle `rides` et compose la réponse, le rôle d'un **BFF** (*Backend For Frontend*), ici partagé par toutes les applications clientes.

```mermaid
flowchart LR
  P[appli passager] -- "clé" --> K[Kong : clé, quota]
  A[programme d'Acme] -- "clé" --> K
  K -- HTTP --> G[gateway Nest]
  G -- TCP --> R[rides]
  R -- TCP --> PR[pricing]
```

Pourquoi une passerelle d'entrée et un BFF, et ce que chacun fait : [À l'entrée des micro-services : passerelle, BFF et GraphQL](https://byte-layers.com/fr/bits/edge-gateway-bff-graphql).

> 💡 **Kong ne parle pas à nos services.** `rides` et `pricing` échangent des messages dans le format TCP de Nest, que Kong ne connaît pas : Kong relaie des requêtes HTTP. Il passe donc par la gateway, le seul service HTTP de Hopla. Un plugin Kong qui traduirait en messages Nest serait possible, mais ce n'est pas le sujet du lab.

**Cette étape est donnée** : la configuration de Kong est fournie, prête à copier. Vous la lancez, vous l'expérimentez (🧪), et vous ajoutez vous-même une application à la section 03.5.

Vous partez de votre projet de fin d'étape 02. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 02` (voir l'introduction du lab). `pricing`, `rides` et `gateway` doivent tourner, chacun dans son terminal, et Kafka aussi (`docker compose up -d`) ; sur un Kafka neuf, recréez le topic avec le bloc de la section 02.2.

## 03.1 - Lancer Kong devant la gateway

<!-- goal: run -->

On va lancer Kong dans un conteneur Docker, à côté de Kafka. Ce contrôle vérifie d'abord que Docker répond et que la gateway tourne :

```verify
docker info >/dev/null 2>&1 || { echo "Docker ne répond pas : lancez Docker Desktop (ou le service docker), puis réessayez."; exit 1; }
curl -s -o /dev/null http://127.0.0.1:28700/rides/x || { echo "La gateway ne répond pas sur le port 28700 : relancez-la (npx nest start gateway --watch)."; exit 1; }
echo "Docker et la gateway sont prêts."
```

Kong lit sa configuration dans un fichier, `kong.yml` : c'est le **mode déclaratif**, sans base de données. Sa première version déclare un seul chemin, `/rides`, envoyé à la gateway. Créez-le dans `ops/kong/`, le dossier des configurations d'outils tiers :

```exec
cd ~/byte-layers/microservices/hopla && mkdir -p ops/kong && cat > ops/kong/kong.yml <<'EOF'
_format_version: "3.0"

services:
  - name: hopla-gateway
    url: http://host.docker.internal:28700
    routes:
      - name: rides
        paths:
          - /rides
        strip_path: false
EOF
```

| Clé | Rôle |
|---|---|
| `_format_version` | la version du format de fichier que Kong attend |
| `services` | les programmes vers lesquels Kong relaie ; ici un seul, la gateway |
| `url` | où Kong joint la gateway. Kong tourne dans un conteneur, la gateway sur votre machine : depuis un conteneur, la machine s'appelle `host.docker.internal` |
| `routes`, `paths` | les requêtes que Kong accepte : celles dont le chemin commence par `/rides` |
| `strip_path: false` | garder `/rides` dans le chemin transmis : la gateway reçoit `/rides/…`, comme avant |

Le bloc suivant réécrit `compose.yaml` : il garde Kafka et ajoute Kong, puis démarre le tout.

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

volumes:
  kafka-data:
EOF
docker compose up -d
```

Le rôle de chaque réglage de Kong :

| Réglage | Rôle |
|---|---|
| `kong:3.9.5` | l'édition open source de Kong (*community*), en version figée pour que le lab se rejoue à l'identique |
| `KONG_DATABASE: "off"`, `KONG_DECLARATIVE_CONFIG` | pas de base de données : Kong lit `kong.yml` au démarrage |
| `KONG_PROXY_LISTEN`, port 28740 | la **porte d'entrée**, celle que les applications clientes appellent |
| `KONG_ADMIN_LISTEN`, port 28741 | l'**Admin API**, qui décrit la configuration chargée |
| `KONG_ADMIN_GUI_LISTEN`, port 28742, `KONG_ADMIN_GUI_API_URL` | **Kong Manager**, l'interface web, et l'adresse de l'Admin API que votre navigateur appelle pour la remplir |
| `extra_hosts` | donner au conteneur le nom `host.docker.internal` ; Docker Desktop le fait déjà, Docker sous Linux a besoin de cette ligne |
| `./ops/kong:/kong:ro` | le dossier `ops/kong` visible dans le conteneur, en lecture seule |

> ⚠️ **Sous Linux, sans Docker Desktop**, la gateway doit aussi écouter sur l'adresse que voient les conteneurs. Arrêtez-la (Ctrl+C) et relancez-la avec `GATEWAY_HOST=0.0.0.0 npx nest start gateway --watch` : elle écoute alors sur toutes les interfaces de la machine, et devient joignable depuis votre réseau local. Ne faites cela que sur un poste de développement. Avec Docker Desktop (macOS, Windows), rien à changer.

Demandez maintenant une course **par Kong**, sur le port 28740 :

```exec
curl -s -i -X POST http://127.0.0.1:28740/rides -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'
```

La réponse est `201 Created`, avec la course créée par `rides`. Les en-têtes `Via: 1.1 kong/3.9.5` et `X-Kong-Upstream-Latency` disent qu'elle est passée par Kong.

### 🧪 Deux portes pour l'instant

Appelez la même adresse directement sur la gateway, port 28700, et comparez les en-têtes :

```exec
curl -s -i -X POST http://127.0.0.1:28700/rides -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'
```

La course est créée aussi, mais sans en-tête `Via` ni `X-Kong-…` : sur votre machine, la gateway reste joignable sans passer par Kong. À l'étape 07, quand tout tournera dans des conteneurs, elle n'aura plus de port sur votre machine.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose ps --services --status running 2>/dev/null | grep -qx kong || { echo "Le conteneur kong ne tourne pas : lisez docker compose logs kong."; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:28740/rides/x)
[ "$code" = 000 ] && { echo "Kong ne répond pas sur le port 28740 : attendez quelques secondes, ou lisez docker compose logs kong."; exit 1; }
[ "$code" = 502 ] && { echo "Kong répond mais ne joint pas la gateway (502) : la gateway tourne-t-elle ? Sous Linux, relancez-la avec GATEWAY_HOST=0.0.0.0."; exit 1; }
curl -s -i http://127.0.0.1:28740/rides/x | grep -qi '^via: .*kong' || { echo "La réponse n'est pas passée par Kong."; exit 1; }
echo "Kong relaie /rides vers la gateway."
```

📖 [L'image Docker de Kong](https://hub.docker.com/_/kong), [le mode sans base de données](https://developer.konghq.com/gateway/db-less-mode/).

## 03.2 - 🧪 Exiger une clé de chaque application

<!-- goal: configure, secure, observe -->

Pour savoir qui appelle, Kong attend une **clé** dans chaque requête. Chaque application cliente est un **consumer** : un nom, et sa clé. Le plugin **`key-auth`**, posé sur le service `hopla-gateway`, refuse toute requête sans clé connue.

Le bloc suivant réécrit `kong.yml` avec le plugin et deux consumers : l'appli passager et le programme d'Acme. Puis `kong reload` demande à Kong de relire son fichier, sans redémarrer le conteneur :

```exec
cd ~/byte-layers/microservices/hopla && cat > ops/kong/kong.yml <<'EOF'
_format_version: "3.0"

services:
  - name: hopla-gateway
    url: http://host.docker.internal:28700
    routes:
      - name: rides
        paths:
          - /rides
        strip_path: false
    plugins:
      - name: key-auth
        config:
          key_names:
            - apikey

consumers:
  - username: passenger-app
    keyauth_credentials:
      - key: passenger-app-key
  - username: partner-acme
    keyauth_credentials:
      - key: partner-acme-key
EOF
docker compose exec -T kong kong reload
```

| Clé | Rôle |
|---|---|
| `plugins` sous le service | les règles appliquées à toutes les requêtes vers ce service |
| `key-auth`, `key_names: [apikey]` | la clé est lue dans l'en-tête `apikey` |
| `consumers`, `username` | les applications clientes connues de Kong |
| `keyauth_credentials`, `key` | la clé de chacune ; en production, une valeur longue et secrète, jamais écrite dans un dépôt |

Le terminal affiche `Kong reloaded`, et Kong applique le nouveau fichier environ une seconde plus tard. Demandez de nouveau une course par Kong, **sans clé** :

```exec
curl -s -i -X POST http://127.0.0.1:28740/rides -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'
```

Kong répond `401 Unauthorized` et `"No API key found in request"`, sans rien demander à la gateway. Avec la clé de l'appli passager, dans l'en-tête `apikey` :

```exec
curl -s -i -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'
```

La course est créée : `201 Created`. Essayez aussi une clé inventée : Kong répond `401` avec `"Unauthorized"`.

```verify
no_key=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:28740/rides/x)
[ "$no_key" = 401 ] || { echo "Sans clé, Kong répond $no_key au lieu de 401 : kong.yml a-t-il le plugin key-auth, et kong reload a-t-il écrit Kong reloaded ?"; exit 1; }
with_key=$(curl -s -o /dev/null -w '%{http_code}' -H 'apikey: passenger-app-key' http://127.0.0.1:28740/rides/x)
[ "$with_key" = 404 ] || { echo "Avec la clé passenger-app-key, on attend 404 (course inconnue, réponse de la gateway) ; Kong répond $with_key."; exit 1; }
echo "Kong refuse sans clé et laisse passer l'appli passager."
```

📖 [Le plugin Key Auth](https://developer.konghq.com/plugins/key-auth/), [les consumers](https://developer.konghq.com/gateway/entities/consumer/).

## 03.3 - 🧪 Donner un quota à chaque application

<!-- goal: configure, observe -->

Acme n'envoie pas autant de requêtes que l'appli passager. Le plugin **`rate-limiting`**, posé **sur un consumer** et non sur le service, compte ses requêtes et refuse celles qui dépassent son quota. L'appli passager a droit à 60 requêtes par minute, Acme à 5 :

```exec
cd ~/byte-layers/microservices/hopla && cat > ops/kong/kong.yml <<'EOF'
_format_version: "3.0"

services:
  - name: hopla-gateway
    url: http://host.docker.internal:28700
    routes:
      - name: rides
        paths:
          - /rides
        strip_path: false
    plugins:
      - name: key-auth
        config:
          key_names:
            - apikey

consumers:
  - username: passenger-app
    keyauth_credentials:
      - key: passenger-app-key
    plugins:
      - name: rate-limiting
        config:
          minute: 60
          policy: local
  - username: partner-acme
    keyauth_credentials:
      - key: partner-acme-key
    plugins:
      - name: rate-limiting
        config:
          minute: 5
          policy: local
EOF
docker compose exec -T kong kong reload
```

`minute` est le nombre de requêtes permises par minute. `policy: local` dit où Kong garde ses compteurs : dans sa propre mémoire.

Envoyez maintenant six demandes de course avec la clé d'Acme, et affichez le code de chaque réponse :

```exec
for i in 1 2 3 4 5 6; do curl -s -o /dev/null -w '%{http_code} ' -X POST http://127.0.0.1:28740/rides -H 'apikey: partner-acme-key' -H 'content-type: application/json' -d '{"riderId":"acme","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'; done; echo
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `for i in 1 2 3 4 5 6; do … ; done` | répéter la commande six fois |
> | `-o /dev/null` | jeter le corps de la réponse |
> | `-w '%{http_code} '` | n'afficher que le code de la réponse, suivi d'une espace |
> | `echo` | finir par un retour à la ligne |

Les cinq premières réponses sont `201`, la sixième `429 Too Many Requests` : Acme a épuisé son quota pour cette minute. Les en-têtes d'une réponse refusée disent pourquoi et jusqu'à quand :

```exec
curl -s -i -X POST http://127.0.0.1:28740/rides -H 'apikey: partner-acme-key' -H 'content-type: application/json' -d '{"riderId":"acme","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'
```

`RateLimit-Limit: 5`, `RateLimit-Remaining: 0`, et `Retry-After`, le nombre de secondes avant la minute suivante. Pendant ce temps, l'appli passager n'est pas touchée : son quota est le sien.

```exec
curl -s -i -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'
```

Elle reçoit `201`, avec `RateLimit-Remaining: 59` ou moins selon vos essais.

### 🧪 Changer le quota

Dans `ops/kong/kong.yml`, passez le quota d'Acme de `minute: 5` à `minute: 2`, rechargez Kong, attendez la minute suivante, quand Kong remet les compteurs à zéro, puis relancez la boucle de six demandes :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T kong kong reload
```

Cette fois, deux `201` puis quatre `429`. Remettez `minute: 5` et rechargez Kong avant de continuer : le contrôle ci-dessous attend ce quota de 5.

> ⚖️ **Un compteur par Kong.** Avec `policy: local`, chaque exemplaire de Kong compte de son côté : avec trois exemplaires, Acme aurait jusqu'à trois fois son quota. En production, plusieurs Kong partagent leurs compteurs dans un **Redis** (`policy: redis`).

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'rate-limiting' ops/kong/kong.yml || { echo "kong.yml n'a pas de plugin rate-limiting."; exit 1; }
curl -s -i -H 'apikey: partner-acme-key' http://127.0.0.1:28740/rides/x | grep -qi '^ratelimit-limit: 5' || { echo "Le quota d'Acme n'est pas de 5 par minute : remettez minute: 5 dans kong.yml et lancez kong reload."; exit 1; }
p=$(curl -s -o /dev/null -w '%{http_code}' -H 'apikey: passenger-app-key' http://127.0.0.1:28740/rides/x)
[ "$p" = 404 ] || { echo "L'appli passager reçoit $p : son quota ne devrait pas être touché."; exit 1; }
echo "Acme est limité, l'appli passager passe."
```

📖 [Le plugin Rate Limiting](https://developer.konghq.com/plugins/rate-limiting/).

## 03.4 - 🧪 Lire la configuration dans Kong Manager

<!-- goal: observe -->

Kong Manager est l'interface web de Kong. Ouvrez [http://localhost:28742](http://localhost:28742) : l'accueil dit l'édition (`community`, la version libre) et la version, puis le menu mène aux **Gateway Services**, aux **Routes**, aux **Consumers** et aux **Plugins**.

```gallery
- src: assets/03-kong-overview.png
  caption: "L'accueil de Kong Manager : la carte Gateway, c'est Kong (édition community, version 3.9.5)"
- src: assets/03-kong-routes.png
  caption: "Routes : le chemin /rides, relié au service hopla-gateway"
- src: assets/03-kong-consumers.png
  caption: "Consumers : passenger-app et partner-acme, déclarés dans kong.yml"
- src: assets/03-kong-plugins.png
  caption: "Plugins : key-auth sur le service, un rate-limiting par consumer"
```

### 🧪 Créer un consumer depuis l'interface

Dans **Consumers**, cliquez sur **New Consumer**, entrez un nom, puis **Save**. Kong refuse, parce qu'il tourne sans base de données (`KONG_DATABASE: "off"`) : `cannot create 'consumers' entities when not using a database`.

```gallery
- src: assets/03-kong-new-consumer.png
  caption: "Kong Manager refuse la création : sans base, la configuration vient du fichier"
```

En mode déclaratif, **le fichier `kong.yml` est la seule source** de la configuration : Kong Manager et l'Admin API la montrent, mais ne la changent pas. L'Admin API, sur le port 28741, liste aussi les consumers chargés :

```exec
curl -s http://127.0.0.1:28741/consumers
```

> 💡 **Remarque.** C'est aussi ce qui rend ce mode pratique : la configuration de la passerelle se relit, se versionne avec le projet et se rejoue à l'identique. Avec une base de données, Kong Manager peut modifier la configuration, et le fichier n'est plus la référence.

```verify
curl -s http://127.0.0.1:28741/consumers | grep -q '"partner-acme"' || { echo "L'Admin API ne répond pas sur le port 28741, ou ne connaît pas partner-acme."; exit 1; }
curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:28742/ | grep -q 200 || { echo "Kong Manager ne répond pas sur le port 28742."; exit 1; }
echo "Kong Manager et l'Admin API montrent la configuration de kong.yml."
```

📖 [Kong Manager](https://developer.konghq.com/gateway/kong-manager/), [l'Admin API](https://developer.konghq.com/admin-api/).

## 03.5 - À compléter : ajouter l'appli chauffeur

<!-- goal: configure -->

L'appli des chauffeurs, `driver-app`, doit passer par Kong, elle aussi, avec sa clé et un quota de 30 requêtes par minute. Ici, c'est à vous : il s'agit de **remplir des valeurs**, la forme est donnée.

🚧 **À compléter** : à la fin de `ops/kong/kong.yml`, sous `consumers:`, ajoutez ce bloc en remplaçant chaque `____` (même indentation que les deux autres consumers) :

```yaml
  - username: "____" # le nom de l'appli chauffeur, donné juste au-dessus
    keyauth_credentials:
      - key: "____" # sa clé : le nom choisi juste au-dessus, suivi de -key (comme passenger-app-key)
    plugins:
      - name: rate-limiting
        config:
          minute: ____ # le quota demandé, en requêtes par minute
          policy: local
```

Puis vérifiez le fichier et rechargez Kong, avec la commande ci-dessous. `kong config parse` lit le fichier sans le charger, et dit s'il est valide :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T kong kong config parse /kong/kong.yml && docker compose exec -T kong kong reload
```

```hint
Le consumer de l'appli passager s'appelle `passenger-app` ; l'appli chauffeur suit le même modèle. Si `kong config parse` signale une erreur, vérifiez l'indentation : le tiret de votre bloc doit être aligné sous ceux des autres consumers de `kong.yml`.
```

````solution
`ops/kong/kong.yml`, le bloc ajouté sous `consumers:` :

```yaml
  - username: driver-app
    keyauth_credentials:
      - key: driver-app-key
    plugins:
      - name: rate-limiting
        config:
          minute: 30
          policy: local
```
````

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q '____' ops/kong/kong.yml && { echo "Il reste des ____ dans kong.yml."; exit 1; }
docker compose exec -T kong kong config parse /kong/kong.yml >/dev/null 2>&1 || { echo "kong.yml n'est pas valide : lancez docker compose exec -T kong kong config parse /kong/kong.yml pour lire l'erreur."; exit 1; }
curl -s http://127.0.0.1:28741/consumers | grep -q '"driver-app"' || { echo "Kong ne connaît pas driver-app : avez-vous lancé kong reload ?"; exit 1; }
r=$(curl -s -i -H 'apikey: driver-app-key' http://127.0.0.1:28740/rides/x)
echo "$r" | head -1 | grep -q 404 || { echo "La clé driver-app-key n'est pas acceptée : $(echo "$r" | head -1)"; exit 1; }
echo "$r" | grep -qi '^ratelimit-limit: 30' || { echo "Le quota de driver-app n'est pas de 30 par minute."; exit 1; }
echo "L'appli chauffeur passe par Kong, avec son quota."
```

## 03.6 - Committer l'étape

Enregistrez votre travail :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 03 : passerelle d'entrée avec Kong"
```

Kong peut rester lancé avec Kafka : `docker compose stop` les arrête, `docker compose up -d` les relance, et Kong relit `kong.yml` à chaque démarrage.

## Récap

- Une **passerelle d'entrée** (*edge gateway*) applique les règles communes à toutes les applications clientes : qui appelle, combien de fois. Ici, **Kong**, devant la gateway Nest, qui compose la réponse (le rôle d'un **BFF**).
- Kong relaie du HTTP : il passe par la gateway, le seul service HTTP de Hopla.
- En **mode déclaratif**, toute la configuration est dans `kong.yml` : des **services** (où relayer), des **routes** (quels chemins), des **consumers** (les applications clientes) et des **plugins** (les règles). `kong reload` relit le fichier.
- **`key-auth`** refuse une requête sans clé connue (`401`) ; **`rate-limiting`**, posé sur un consumer, lui donne son propre quota (`429` au-delà, avec `Retry-After`).
- Kong Manager et l'Admin API montrent la configuration ; sans base de données, ils ne la modifient pas.

L'étape suivante fait trouver `pricing` à `rides` sans adresse écrite en dur, grâce à un registre : Consul.
