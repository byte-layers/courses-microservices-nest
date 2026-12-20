# Changelog

Un tag = une version publiée sur byte-layers.com.

## hopla-microservices/v13 — 2026-12-20

- **Nouvel ordre** (Boris, plan validé le 2026-12-19) : 04 Consul, 05 Keycloak, 06 une base par service, 07 tout en conteneurs, 08 Swarm (facultative). Le code s'écrit de 00 à 06 ; 07 et 08 ne touchent plus à `apps/` ni à `libs/`. Les pages 05 à 07 changent d'adresse.
- **Avec et sans Consul** dès l'étape 04 : `CONSUL_URL`, donnée par `config/local.env`, active le registre ; sans elle, `rides` garde l'adresse fixe. Plus de retrait du code Consul dans l'étape Compose. Nouvelle section 04.7, relancer `rides` sans Consul.
- 05.4 : l'apprenant écrit la règle `@Roles` de la route `complete`. 05.5 : le jeton falsifié, par Kong puis directement sur la gateway. Nouvel outil `tools/token.sh`, qui remplace les longues commandes de jeton.
- 06 : services lancés sur la machine, un fichier d'environnement par base, PostgreSQL et MongoDB publiés sur 28780 et 28781.
- 07.8, facultative : développer dans Docker, un service en `--watch` dans son conteneur.
- Un fichier par bloc dans les étapes 04 à 07 (retour de Boris, 2026-12-18).
- Un identifiant de course inconnu répond de nouveau `404` avec PostgreSQL (colonne `id` en `text`), et non `502`.
- Trois contrôles compilaient le `tsconfig.json` racine, qui ne contient aucun fichier : ils compilent maintenant l'application concernée.
- Blocs qui occupent un terminal : label « laisser tourner » dans les étapes 04, 06 et 07. 08.6 : des courses passent pendant toute la mise à jour.
- **Refonte** : relecture notée double du 2026-12-19, 70,2 et 70/100 avant corrections, corrections faites. Rejeu entier (00 à 08) le 2026-12-19 sur macOS, vert ; il a corrigé 05.3 (Kong applique le fichier rechargé une seconde plus tard) et 08.6 (courses espacées, sous le quota de Kong). Linux, Windows et poste de lab non testés.

## hopla-microservices/v12 — 2026-12-14

- Étape 08 publiée, facultative : Hopla sur Docker Swarm. Pile `hopla-swarm` d'après `compose.swarm.yaml` (infrastructure donnée : `replicated-job` pour la création du topic, `configs` pour Kong, Keycloak et `init.sql`, secret pour le mot de passe d'administration de PostgreSQL ; les six services de l'application à écrire, `pricing` en deux exemplaires avec mise à jour progressive). 🧪 tâches relancées faute de Kafka prêt, estimations toutes chez un exemplaire (une connexion TCP : l'adresse virtuelle répartit les connexions, pas les appels), exemplaire tué remplacé et connexion rouverte vers l'autre, mise à jour pendant dix courses sans erreur. Swarm n'est quitté que si l'étape l'a activé.
- `kit/solutions/08`, `kit/tools/replay-08.py` (rejeu entier vert sur Docker Desktop macOS, Swarm déjà actif : `swarm init`/`leave` non joués). Linux, Windows et un vrai Swarm à plusieurs nœuds non testés.
- Test théâtre (6 puis 7 sections, second passage) ; relecture notée (grille v9) : 73,7 au premier tour (répartition des appels mal décrite, corrigée après mesure), 81/100 au second.

## hopla-microservices/v11 — 2026-12-14

- Étape 07 publiée : une base par service. PostgreSQL 18.1 (bases `rides` et `invoicing`, un utilisateur chacune, `REVOKE CONNECT`) et MongoDB 8.2 (`analytics`), pilotes `pg` et `mongodb` sans ORM ; dépôt de données de `rides`, facturation idempotente par la clé primaire (`ON CONFLICT DO NOTHING`, `fromBeginning`), upsert et agrégation dans MongoDB. 🧪 course perdue au redémarrage puis conservée, accès refusé à la base d'un autre service, facture en double refusée puis ignorée (requête à compléter), rejeu d'`analytics` deux fois (l'historique Kafka s'ajoute, puis plus rien ne change).
- `kit/solutions/07`, `kit/tools/replay-07.py` (rejeu entier vert avec un historique Kafka, Docker Desktop macOS) ; prérequis « les bases de SQL » ajouté. Linux et Windows non testés.
- Test théâtre (7 sections, second passage) ; relecture notée (grille v9) : 70,2/100 non publiable au premier tour (rejeu faux avec l'historique Kafka), 84,2/100 après corrections.

## hopla-microservices/v10 — 2026-12-14

- Étape 06 publiée : savoir qui appelle. Keycloak 26.8.2 (realm `hopla` importé, clé RSA fixe, rôles `passenger`/`driver`, alice et bob), jeton JWT lu puis vérifié par Kong (plugin `jwt` à côté de `key-auth`, clé publique à recopier : `fill-in`), rôle vérifié par un garde Nest dans la gateway ; 🧪 401 sans jeton, 403 avec le mauvais rôle, règle `@Roles` changée à la main puis remise, jeton modifié refusé (« Invalid signature »). Le dépôt du lab est cloné en 06.1 (pour `realm.json`) ; `tools/complete-rides.sh` présente les jetons d'alice et bob.
- `kit/solutions/06`, `kit/tools/replay-06.py` (rejeu entier vert, Docker Desktop macOS). Linux et Windows non testés.
- Test théâtre (6 sections, second passage) ; relecture notée (grille v9) : 60/100 au premier tour, 88/100 après corrections.

## hopla-microservices/v9 — 2026-12-14

- Étape 05 publiée : tout en conteneurs. Un Dockerfile de référence pour `pricing` (deux étapes, `npm ci --omit=dev`, `USER node`), puis un seul Dockerfile pour tous les services (`ARG APP`, à écrire) ; Compose écrit par l'apprenant pour `pricing`, `rides`, `gateway` (healthchecks TCP, `depends_on` avec condition), Kafka sans port publié, `kafka-init`, Kong seul ouvert ; 🧪 `--scale pricing=3` : le DNS donne trois adresses, une connexion TCP gardée sert un seul exemplaire (« trouver n'est pas répartir »). La bibliothèque `@hopla/registry` est retirée ; `tools/complete-rides.sh` passe par Kong.
- `kit/solutions/05`, `kit/tools/replay-05.py` (rejeu entier vert, Docker Desktop macOS, Node 24.18). Linux et Windows non testés.
- Test théâtre (6 sections, second passage) et relecture notée (grille v9) : 73,7/100, corrections appliquées.

## hopla-microservices/v8 — 2026-12-14

- Étape 04 publiée : découverte de services avec Consul 2.1.1 (mode dev, port 28750). Étape donnée (`given`) : bibliothèque `@hopla/registry` (inscription, health check TTL de 10 s, recherche `?passing`), deux exemplaires de `pricing`, `rides` qui choisit à tour de rôle ; 🧪 arrêt propre (désinscription immédiate) et arrêt brutal (`kill -9` : 503 une fois sur deux pendant le TTL, puis critique) ; `rides` à inscrire (`fill-in`).
- Contrat (Boris, 2026-12-14) : 05 écrite ; 03, 04, 06, 07 données.
- `kit/solutions/04`, `kit/tools/replay-04.py` (rejeu entier vert, Docker Desktop macOS, Node 24.18), `kit/tools/captures-04.cjs` (3 captures de Consul prises pendant le rejeu). Linux et Windows non testés (sous Windows, l'arrêt brutal passe par la fermeture du terminal, non rejoué).
- Test théâtre (6 sections, second passage) et relecture notée (grille v9) : 84,2/100, corrections appliquées.

## hopla-microservices/v7 — 2026-12-14

- Étape 03 publiée : une passerelle d'entrée, Kong 3.9.5 en mode déclaratif (sans base), devant la gateway Nest. Étape donnée (`given`) : clé par application (`key-auth`, 401), quota par consumer (`rate-limiting`, 429, 🧪 quota 5 → 2), Kong Manager en lecture (🧪 création refusée sans base), puis l'appli chauffeur à compléter (`fill-in`).
- Contrat du lab (Boris, 2026-12-13) : verbe `secure`, `exercise: write` avec 03-04 données, `source` en `inspire`, 08 hors objectif.
- `kit/solutions/03`, `kit/tools/replay-03.py` (rejeu entier vert, Docker Desktop macOS, Node 24.18), `kit/tools/captures-03.cjs` (5 captures de Kong Manager prises pendant le rejeu). Linux sans Docker Desktop et Windows non testés.
- Test théâtre (5 sections, tri noté, second passage) et relecture notée (grille v9) : 77/100, corrections appliquées.

## hopla-microservices/v6 — 2026-11-29

Les points non bloquants de la relecture de la v5 :

- Plus de réponse visible avant le geste : 01.6 ne donne plus les valeurs de l'exchange (elles restent dans l'indice), 02.3 ne donne plus la forme du message ni sa clé, le tableau de 02.4 ne donne plus le nom du groupe.
- `notifications` (01 et 02) et `analytics` (02) annoncent qu'ils sont moins guidés : ils reprennent ce qui a été fait pour `invoicing`.
- Solution de 01.3 : elle montre aussi le geste 1, le contrat (`RIDES.complete`, statut `'completed'`).
- Contrôle de 02.6 : il échoue si `analytics` n'a encore rien lu sur une partition qui contient des messages (un LAG « - » ne compte plus comme 0).

## hopla-microservices/v5 — 2026-11-29

- Étape 02 publiée : journal d'événements avec Kafka (KRaft, topic à trois partitions, groupes de consommateurs, relecture depuis le début).
- Étape 01 : l'interface web de RabbitMQ en captures réelles, 7 captures en cinq galeries (connexion, accueil, files, une file et son consommateur, une rafale, l'exchange fanout, un abonné arrêté) ; le cours demande l'extension 0.13.0.
- Étape 01 : « On va lancer RabbitMQ » et « les identifiants hopla / hopla » (retours de Boris), même tournure pour Kafka en 02.1.
- Contrôle 01.1 corrigé : `rabbitmq-diagnostics` tourne en utilisateur `rabbitmq` ; lancé en root avant le démarrage du serveur, il créait un cookie Erlang illisible et RabbitMQ ne démarrait plus.
- 01 : les messages publiés par Nest ne sont pas persistants (la file survit à un redémarrage, pas ses messages) ; relecture indépendante (grille v4) : 01 77/100, 02 84/100.
- Chaque solution de code nomme son fichier ; `layers-check` : 3 erreurs restantes dans 01, de fausses alertes (solutions de mi-étape comparées à l'état de fin d'étape).

## hopla-microservices/v4 — 2026-11-29

- Étape 00 réécrite de zéro sous contrat (validé par Boris le 2026-11-28) : le projet se crée avec la CLI Nest 12, `kit/app` est supprimé.
- 00.5 devient une section objectif : l'apprenant écrit les noms des messages du contrat, à partir de l'exemple `rides.request`.
- Chaque « À écrire » a ses liens 📖 vers la partie de la doc officielle ; les `TODO` des notions nouvelles nomment le mot-clé à utiliser.
- Rejeu vert de l'étape 00 (`kit/tools/replay-00.py`), relecture double (Opus + Fable) 87,7/100.
- Étape 01 inchangée (écrite avant les contrats, 5 erreurs `layers-check` connues : solutions sans ligne de chemin). L'étape 02 (Kafka) n'est pas publiée : elle attend sa relecture.

## hopla-microservices/v3 — 2026-11-27

- Étape 00 : retour au projet de départ fourni (`kit/app`), sur le monorepo Nest.

## hopla-microservices/v2 — 2026-11-27

- 00.2 : le contrat mêle réglages, noms des messages et types (remarque sur le découpage).

## hopla-microservices/v1 — 2026-11-27

- Étapes 00 et 01 : trois services en TCP, puis files et événements avec RabbitMQ.
