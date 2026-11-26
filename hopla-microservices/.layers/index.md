---
title: "Micro-services avec NestJS : construire Hopla"
description: "Lab pas à pas : une application de VTC découpée en services NestJS, qui grandit d'étape en étape. Appels synchrones en TCP, file de messages avec RabbitMQ, journal d'événements avec Kafka, passerelle d'API avec Kong, découverte de services avec Consul puis par la plateforme, identité avec Keycloak, une base par service, et en option un déploiement sur Swarm."
tags:
  - lab
  - nestjs
  - microservices
  - typescript
difficulty: intermediate
duration: 210  # étapes 00 et 01 pour l'instant
introTitle: "Le lab"
requires: "0.8.0"
options:
  allowManualProgress: false
  autoCompleteOnNext: unverifiable
---

**Hopla** est une application de VTC : un passager demande une course, l'application calcule son prix, trouve un chauffeur, suit le trajet et encaisse le paiement. Dans ce lab, vous la construisez sous forme de **micro-services** NestJS, de petits programmes indépendants qui se parlent par le réseau, et vous ajoutez à chaque étape une brique qu'on retrouve dans les architectures de ce type.

Vous écrivez le code vous-même, partie par partie, avec des indices et une solution pour chacune. Le projet grandit d'une étape à l'autre, mais **chaque étape peut se faire seule** : l'état de fin de chaque étape est fourni, et se copie en une commande.

**Pourquoi NestJS ?** Avant de se lancer, l'équipe Hopla a comparé plusieurs façons d'écrire des micro-services en JavaScript : Express ou Fastify seuls, Moleculer, NestJS. Ses critères : TypeScript, une même structure pour tous les services, et des transports prêts à l'emploi (TCP, RabbitMQ, Kafka…) derrière une seule API. NestJS a retenu son attention.

| Étape | Ce que vous faites | État |
|---|---|---|
| 00 | Trois services qui se parlent en TCP : la gateway, les courses et la tarification | disponible |
| 01 | Ne plus faire attendre le client : la facture d'une course passe par une file de messages, et plusieurs services sont prévenus (RabbitMQ) | disponible |
| 02 | Garder l'historique des événements et le relire avec un journal (Kafka) | à venir |
| 03 | Une seule porte d'entrée : passerelle d'API, clés et quotas par client (Kong) | à venir |
| 04 | Trouver un service sans adresse écrite en dur : un registre (Consul) | à venir |
| 05 | Tout en conteneurs : la plateforme trouve les services à la place du registre | à venir |
| 06 | Savoir qui appelle : jetons et vérification à la porte (Keycloak) | à venir |
| 07 | Une base par service, choisie selon son besoin (PostgreSQL, MongoDB) | à venir |
| 08 | Facultatif : déployer sur un orchestrateur (Docker Swarm) | à venir |

**Prérequis** : avoir déjà utilisé un framework, JavaScript de préférence (Express, NestJS, Angular…). Si NestJS est nouveau pour vous, ses [premiers pas](https://docs.nestjs.com/first-steps) suffisent : modules, contrôleurs, services.

**Ce qu'il faut** :

- **Node.js 24** (testé avec 24.18) et **Git** ;
- un terminal où ouvrir six onglets en même temps (un par service, plus un pour les commandes), et `curl` ;
- **Docker** à partir de l'étape 01 ;
- un éditeur de code, par exemple VS Code.

Les fichiers du lab vivent dans `~/byte-layers/microservices` : votre projet dans `hopla`, et le dépôt du lab, si vous le clonez pour rattraper une étape, dans `course`. Pour tout effacer à la fin : `docker compose down -v` dans `hopla` (les conteneurs et leurs volumes vivent hors du dossier), puis supprimez le dossier ; aucune étape ne le fait à votre place.

**Sous Windows**, tapez les commandes dans le terminal **Git Bash**, livré avec Git.

> 💡 **Rattraper une étape.** Clonez le dépôt du lab : `git clone https://github.com/byte-layers/courses-microservices-nest ~/byte-layers/microservices/course`. La commande `sh ~/byte-layers/microservices/course/kit/catch-up.sh 00` copie ensuite dans `~/byte-layers/microservices/hopla` le code tel qu'il doit être à la fin de l'étape 00, puis réinstalle les dépendances. Elle écrase vos fichiers modifiés : committez avant. Chaque étape dit ensuite ce qu'il faut relancer.
