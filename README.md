# courses-microservices-nest

Un lab byte_layers pas à pas : **Micro-services avec NestJS : construire Hopla** (`hopla-microservices/`). Hopla, une
application de VTC, est découpée en services NestJS qui se parlent par le réseau ; chaque étape ajoute une brique :
appels TCP, file de messages (RabbitMQ), journal d'événements (Kafka), passerelle d'API (Kong), registre (Consul) puis
découverte par la plateforme, identité (Keycloak), une base par service, et en option un déploiement sur Swarm.

| Dossier | Contenu |
|---|---|
| `hopla-microservices/.layers/` | le texte du lab, une page par étape |
| `kit/solutions/NN/` | le projet entier à la fin de l'étape NN ; `kit/catch-up.sh NN` le copie |
| `kit/tools/` | `replay-NN.py` rejoue le texte de l'étape NN comme un apprenant (Node 24, Docker) ; `replay-01-part-a/`, `replay-02-part-a/` = code de mi-étape pour le rejeu ; `captures-01.cjs`, `captures-03.cjs` et `captures-04.cjs` prennent les captures de l'interface RabbitMQ (01), de Kong Manager (03) et de Consul (04) pendant le rejeu (`HOPLA_CAPTURES=<dossier>`) |

L'étape 00 crée le projet de zéro avec la CLI de Nest dans `~/byte-layers/microservices/hopla`. Le dépôt ne se clone (dans `~/byte-layers/microservices/course`) que pour rattraper une étape avec `kit/catch-up.sh`.

État : étape 00 (TCP, projet créé de zéro avec la CLI Nest 12) étape 01 (RabbitMQ), étape 02 (Kafka) étape 03 (Kong), étape 04 (Consul) étape 05 (Keycloak), étape 06 (PostgreSQL, MongoDB), étape 07 (conteneurs) et étape 08 facultative (Docker Swarm) écrites (Node 24.15+). Étapes 00 à 03 rejouées ; 04 à 08 réordonnées et réécrites pour la v13, rejeu à faire avant le tag. Le plan est dans le lake de byte_layers
(`lake/silver/2026-11-26-software-architecture/05-plan-labs-nest.md`).

Licence : CC BY-NC-SA 4.0.
