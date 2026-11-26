---
title: "Micro-services avec NestJS : construire Hopla"
description: "Lab pas à pas : une application de VTC découpée en services NestJS, qui grandit d'étape en étape. Appels synchrones en TCP, file de messages avec RabbitMQ, journal d'événements avec Kafka, passerelle d'API avec Kong, découverte de services avec Consul puis par la plateforme, identité avec Keycloak, une base par service, et en option un déploiement sur Swarm."
tags:
  - lab
  - nestjs
  - microservices
  - typescript
difficulty: intermediate
duration: 75  # étape 00 seule pour l'instant
introTitle: "Le lab"
requires: "0.8.0"
options:
  allowManualProgress: false
  autoCompleteOnNext: unverifiable
---

**Hopla** est une application de VTC : un passager demande une course, l'application calcule son prix, trouve un chauffeur, suit le trajet et encaisse le paiement. Dans ce lab, vous la construisez sous forme de **micro-services** NestJS, de petits programmes indépendants qui se parlent par le réseau, et vous ajoutez à chaque étape une brique qu'on retrouve dans les architectures de ce type.

Le projet grandit d'une étape à l'autre, mais **chaque étape peut se faire seule** : elle part de l'état de fin de l'étape précédente, fourni dans le kit, que vous copiez en une commande si vous n'avez pas fait cette étape.

| Étape | Ce que vous faites | État |
|---|---|---|
| 00 | Trois services qui se parlent en TCP : la gateway, les courses et la tarification | disponible |
| 01 | Ne plus faire attendre le client : la facture d'une course passe par une file de messages, et plusieurs services sont prévenus (RabbitMQ) | à venir |
| 02 | Garder l'historique des événements et le relire avec un journal (Kafka) | à venir |
| 03 | Une seule porte d'entrée : passerelle d'API, clés et quotas par client (Kong) | à venir |
| 04 | Trouver un service sans adresse écrite en dur : un registre (Consul) | à venir |
| 05 | Tout en conteneurs : la plateforme trouve les services à la place du registre | à venir |
| 06 | Savoir qui appelle : jetons et vérification à la porte (Keycloak) | à venir |
| 07 | Une base par service, choisie selon son besoin (PostgreSQL, MongoDB) | à venir |
| 08 | Facultatif : déployer sur un orchestrateur (Docker Swarm) | à venir |

**Niveau** : développeur à l'aise en TypeScript, qui a déjà écrit une petite API avec NestJS (module, contrôleur, service, injection de dépendances) et qui sait lancer un conteneur Docker. Le lab n'explique pas les bases de NestJS ; il explique tout ce qui touche aux micro-services, à leur communication et à leur infrastructure.

**Ce qu'il faut** :

- **Node.js 22.12 ou plus récent** (le lab est testé avec Node 22.18 et 24.18) et **Git** ;
- un terminal où ouvrir quatre onglets en même temps, et `curl` ;
- **Docker** à partir de l'étape 01 ;
- un éditeur de code, par exemple VS Code.

Les fichiers du lab vivent dans `~/byte-layers/microservices` : le clone du dépôt dans `course`, votre projet dans `hopla`. Pour tout effacer à la fin, supprimez ce dossier ; aucune étape ne le supprime à votre place.

**Sous Windows**, tapez les commandes dans le terminal **Git Bash**, livré avec Git.

> 💡 **Rattraper une étape.** Chaque étape a un état de fin dans le kit. La commande `sh ~/byte-layers/microservices/course/kit/catch-up.sh 00` copie dans `~/byte-layers/microservices/hopla` le code tel qu'il doit être à la fin de l'étape 00, puis réinstalle les dépendances. Elle écrase vos fichiers modifiés : committez avant. Chaque étape dit ensuite ce qu'il faut relancer.
