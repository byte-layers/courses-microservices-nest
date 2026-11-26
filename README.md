# courses-microservices-nest

Un lab byte_layers pas à pas : **Micro-services avec NestJS : construire Hopla** (`hopla-microservices/`). Hopla, une
application de VTC, est découpée en services NestJS qui se parlent par le réseau ; chaque étape ajoute une brique :
appels TCP, file de messages (RabbitMQ), journal d'événements (Kafka), passerelle d'API (Kong), registre (Consul) puis
découverte par la plateforme, identité (Keycloak), une base par service, et en option un déploiement sur Swarm.

| Dossier | Contenu |
|---|---|
| `hopla-microservices/.layers/` | le texte du lab, une page par étape |
| `kit/solutions/NN/` | le projet entier à la fin de l'étape NN ; `kit/catch-up.sh NN` le copie |
| `kit/tools/` | `replay-00.py` rejoue le texte de l'étape 00 comme un apprenant |

Le dépôt se clone dans `~/byte-layers/microservices/course` ; le projet se construit de zéro dans `~/byte-layers/microservices/hopla` ; il n'y a pas de projet de départ.

État : étape 00 écrite et rejouée (construction guidée de zéro avec la CLI Nest 12, Node 24) ; étapes 01 à 08 à venir. Le plan est dans le lake de byte_layers
(`lake/silver/2026-11-26-software-architecture/05-plan-labs-nest.md`).

Licence : CC BY-NC-SA 4.0.
