---
title: "Micro-services avec NestJS : construire Hopla"
description: "Lab pas à pas : une application de VTC découpée en services NestJS, qui grandit d'étape en étape. Appels synchrones en TCP, file de messages avec RabbitMQ, journal d'événements avec Kafka, passerelle d'API avec Kong, découverte de services avec Consul, identité avec Keycloak, une base par service, puis l'application entière dans des conteneurs, où la plateforme trouve les services, et en option un déploiement sur Swarm."
tags:
  - lab
  - nestjs
  - microservices
  - typescript
difficulty: intermediate
duration: 600  # étapes 00 à 07 ; l'étape 08, facultative, en plus
introTitle: "Le lab"
requires: "0.13.0"
options:
  allowManualProgress: false
  autoCompleteOnNext: unverifiable
contract:
  goal: "Apprendre à créer une application micro-services NestJS avec les patterns d'architecture d'usage et les third parties nécessaires"
  goal_verbs: [install, create, configure, implement, run, connect, observe, secure]
  level: intermediate
  profile: [learner, professional]
  knows: ["TypeScript", "les frameworks web", "Node.js", "npm", "Docker", "les bases de SQL"]
  subject: ["micro-services", "patterns d'architecture micro-services", "NestJS : CLI, monorepo et transports", "third parties : RabbitMQ, Kafka, Kong, Consul, Keycloak…"]
  scaffold: from-scratch
  scaffold_reason: "Savoir créer le projet Nest et comprendre la structure du monorepo et son rôle fait partie de l'objectif. Les configurations propres aux third parties (Kafka, Keycloak…) sont fournies toutes prêtes et vulgarisées rapidement, tant que ça reste digeste : ce n'est pas le cœur du lab, mais c'est nécessaire. Quand c'est possible, un élément de référence à observer, puis l'apprenant fait le sien, avec des renvois à la doc officielle."
  exercise: write
  exercise_reason: "Le code des services s'écrit (00 à 02), comme le Dockerfile et le Compose de l'étape 07 (un Dockerfile de référence, puis un seul Dockerfile pour tous les services, avec indices). Les étapes 03 à 06 sont données (`given`) : la configuration de Kong, le code d'inscription dans Consul, l'identité avec Keycloak et l'accès aux bases sont fournis ; l'apprenant lance, expérimente (🧪), et complète ou écrit un détail en 04 et en 05. L'étape 08 (Swarm), facultative, fait écrire le fichier de déploiement. Chaque étape annonce son degré."
  source: "lake/bronze/github/2026-11-26-maalsi25-microservices-demo-nest"
  source_use: inspire
  source_reason: "Le dépôt de démonstration de Boris donne le sujet et les outils ; sa forme (un dépôt fini à lire) ne convient pas à un lab qui se construit étape par étape. L'étape 08 (Swarm), facultative, est hors du périmètre de l'objectif."
  delivery: platform
  validated_by: boris
  validated_on: 2026-12-19
---

**Hopla** est une application de VTC : un passager demande une course, l'application calcule son prix, trouve un chauffeur, suit le trajet et encaisse le paiement. Dans ce lab, vous la construisez sous forme de **micro-services** NestJS, de petits programmes indépendants qui se parlent par le réseau, et vous ajoutez à chaque étape une brique qu'on retrouve dans les architectures de ce type.

Vous créez le projet de zéro avec la CLI de Nest, puis vous écrivez le code des services vous-même aux étapes 00 à 02, partie par partie, avec des indices et une solution pour chacune. Aux étapes 03 à 06, les outils et leur code sont fournis : vous les lancez, vous faites des expériences, et vous complétez un détail. À l'étape 07, vous écrivez le Dockerfile et le fichier Compose. Les configurations des outils tiers (RabbitMQ, Kafka…) sont fournies toutes prêtes et expliquées : elles sont nécessaires, mais ne sont pas le cœur du lab. Le projet grandit d'une étape à l'autre, mais **chaque étape peut se faire seule** : l'état de fin de chaque étape est fourni, et se copie en une commande.

**Pourquoi NestJS ?** Avant de se lancer, l'équipe Hopla a comparé plusieurs façons d'écrire des micro-services en JavaScript : Express ou Fastify seuls, Moleculer, NestJS. Ses critères : TypeScript, une même structure pour tous les services, et des transports prêts à l'emploi (TCP, RabbitMQ, Kafka…) derrière une seule API. NestJS a retenu son attention.

| Étape | Ce que vous faites | État |
|---|---|---|
| 00 | Trois services qui se parlent en TCP : la gateway, les courses et la tarification | disponible |
| 01 | Ne plus faire attendre le client : la facture d'une course passe par une file de messages, et plusieurs services sont prévenus (RabbitMQ) | disponible |
| 02 | Garder l'historique des événements et le relire avec un journal (Kafka) | disponible |
| 03 | Une seule porte d'entrée : passerelle d'entrée, clés et quotas par application cliente (Kong) | disponible |
| 04 | Trouver un service sans adresse écrite en dur : un registre (Consul), activé par la configuration | disponible |
| 05 | Savoir qui appelle : des jetons Keycloak, vérifiés par Kong et la gateway | disponible |
| 06 | Une base par service : PostgreSQL pour les courses et les factures, MongoDB pour les statistiques | disponible |
| 07 | Tout en conteneurs, sans changer le code : Compose trouve les services par leur nom | disponible |
| 08 | Facultatif : déployer Hopla sur un orchestrateur, Docker Swarm | disponible |

**Prérequis** : TypeScript, Node.js et npm, Docker, et l'habitude d'au moins un framework web (Express, Angular, Spring…). NestJS n'est pas un prérequis : sa CLI, la structure d'un projet et ses décorateurs sont expliqués à leur première apparition. Les micro-services, leurs patterns et les outils tiers qui vont avec sont le sujet du lab.

**Ce qu'il faut** :

- **Node.js 24** (24.15 ou plus récent ; la doc de Nest accepte aussi 22.22.3+ et 26+ pour ses générateurs ; testé avec 24.18) et **Git** ;
- un terminal où ouvrir jusqu'à huit onglets en même temps (un par service, plus un pour les commandes), et `curl` ;
- **Docker** à partir de l'étape 01 : aux étapes 05 et 06, les outils dans leurs conteneurs et jusqu'à cinq services tournent en même temps, prévoyez 8 Go de mémoire pour Docker ;
- un éditeur de code, par exemple VS Code.

Les fichiers du lab vivent dans `~/byte-layers/microservices` : votre projet dans `hopla`, et le dépôt du lab dans `course` (cloné à l'étape 05, ou plus tôt si vous rattrapez une étape). Pour tout effacer à la fin : `docker compose down -v` dans `hopla` (les conteneurs et leurs volumes vivent hors du dossier), puis supprimez le dossier ; aucune étape ne le fait à votre place.

**Sous Windows**, tapez les commandes dans le terminal **Git Bash**, livré avec Git.

> 💡 **Rattraper une étape.** Clonez le dépôt du lab : `git clone https://github.com/byte-layers/courses-microservices-nest ~/byte-layers/microservices/course`. La commande `sh ~/byte-layers/microservices/course/kit/catch-up.sh 00` copie ensuite dans `~/byte-layers/microservices/hopla` le code tel qu'il doit être à la fin de l'étape 00, puis réinstalle les dépendances. Elle écrase vos fichiers modifiés : committez avant. Chaque étape dit ensuite ce qu'il faut relancer.
