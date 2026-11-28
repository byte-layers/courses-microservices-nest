---
title: "00 - Trois services qui se parlent en TCP"
description: "Créer de zéro un monorepo NestJS de trois services : une gateway HTTP, et deux microservices, rides et pricing, qui échangent des messages en TCP. Construire pricing pas à pas comme service de référence, écrire rides et la gateway sur son modèle, puis observer ce que devient une demande de course quand pricing tombe ou ralentit."
---

Dans cette première étape, vous créez Hopla de zéro : trois services NestJS, chacun dans son processus. Le client ne parle qu'à la **gateway**, en HTTP ; la gateway transmet la demande au service des courses, `rides`, qui demande le prix au service de tarification, `pricing`. Entre les services, pas de HTTP : des **messages** sur une connexion **TCP**. Vous finissez par observer ce qui arrive à une demande de course quand `pricing` s'arrête ou ralentit, le défaut que les étapes suivantes viendront corriger.

> **Contrat de niveau.** Vous connaissez TypeScript, Node.js, npm et au moins un framework web. NestJS n'est pas un prérequis : sa CLI, la structure d'un projet et ses décorateurs sont expliqués à leur première apparition. Ce qui est propre aux micro-services (le transport TCP de Nest, les messages, le client qui appelle un autre service, les erreurs entre services) est le sujet du lab.

Le guidage suit une règle simple : **ce qui est nouveau est guidé, ce qui se répète est à vous**. `pricing` est le service de référence, construit pas à pas (00.6). Ce que `rides` et la gateway reprennent de son motif est moins guidé, avec un indice et une solution en recours ; ce qu'ils apportent de neuf (le client, le contrôleur HTTP, la traduction des erreurs) est guidé comme `pricing`. La section 00.1 est du **support** (vérifier l'outil) ; en 00.5, le contrat est fourni, sauf les noms des messages, que vous écrivez ; 00.10 et 00.11 sont des expériences à observer.

## 00.1 - Vérifier Node et Git

D'après la [documentation de Nest](https://docs.nestjs.com/first-steps), faire tourner une application Nest demande Node 20.19 ou plus récent, mais les générateurs de la CLI (`nest new`, `nest generate`), que vous utilisez dès la section suivante, demandent Node **22.22.3+, 24.15+ ou 26+**. Le lab est testé avec Node 24. Ce contrôle vérifie la version de Node et la présence de Git :

```verify
node -e 'const [a, b, c] = process.versions.node.split(".").map(Number); const ok = a >= 26 || (a === 24 && b >= 15) || (a === 22 && (b > 22 || (b === 22 && c >= 3))); process.exit(ok ? 0 : 1)' || { echo "Node $(node -v) ne suffit pas aux générateurs de Nest : installez Node 24 (24.15 ou plus récent)."; exit 1; }
git --version >/dev/null 2>&1 || { echo "Git n'est pas installé : installez-le puis rouvrez le terminal."; exit 1; }
echo "Node $(node -v) et Git sont prêts."
```

Si votre Node ne suffit pas, installez la version 24 depuis [nodejs.org](https://nodejs.org/en/download), ou avec un gestionnaire de versions comme `nvm` (`nvm install 24`).

## 00.2 - Ce que vous allez construire

Un **micro-service** est un programme qui fait une seule partie du métier, dans son propre processus, et qui parle aux autres par le réseau. On découpe ainsi une application pour que chaque partie puisse évoluer, être déployée et monter en charge sans les autres ; en échange, chaque appel entre deux parties traverse le réseau, et peut échouer. Ce lab vous montre les deux côtés.

Hopla démarre avec trois services. Le schéma suivant montre le trajet d'une demande de course à la fin de cette étape :

```mermaid
flowchart LR
  client["Client<br/>(curl, application mobile)"] -- "HTTP<br/>port 28700" --> gateway["gateway"]
  gateway -- "message rides.request<br/>TCP, port 28711" --> rides["rides"]
  rides -- "message pricing.estimate<br/>TCP, port 28712" --> pricing["pricing"]
```

| Service | Rôle | Ce qu'il écoute |
|---|---|---|
| `gateway` | la porte d'entrée : reçoit les requêtes HTTP des clients et les transmet au bon service | HTTP, port 28700 |
| `rides` | les courses : crée une demande de course, la garde, la retrouve | messages TCP, port 28711 |
| `pricing` | la tarification : calcule le prix d'une course à partir de sa distance | messages TCP, port 28712 |

Pourquoi une gateway ? Les clients ne connaissent qu'une adresse, et les services restent derrière, sur des ports que personne d'autre n'appelle. Ici, la gateway est un petit service frontal écrit avec Nest. À l'étape 03, un vrai produit de passerelle d'API, Kong, viendra se placer devant lui, avec les clés et les quotas par client.

Entre les services, Nest propose plusieurs **transports** : la manière dont un message voyage d'un service à l'autre (TCP, Redis, RabbitMQ, Kafka, gRPC…). Cette étape utilise le plus simple, **TCP** : `rides` et `pricing` ne sont pas des serveurs HTTP mais des **microservices Nest**, qui écoutent des messages sur un port. Trois pièces font le travail, et vous les écrirez toutes :

| Pièce | Où | Rôle |
|---|---|---|
| `NestFactory.createMicroservice(…, { transport: Transport.TCP })` | `main.ts` du service appelé | démarre le service en écoute TCP, sans serveur HTTP |
| `@MessagePattern('nom.du.message')` | contrôleur du service appelé | désigne la méthode qui répond à ce message |
| `ClientProxy` et sa méthode `send(nom, données)` | service appelant | envoie un message et renvoie la réponse sous forme d'`Observable` (RxJS) |

Un **`Observable`** est l'objet de la bibliothèque RxJS qui représente des valeurs à venir ; ici, il n'en portera qu'une, la réponse du service appelé. `send` attend cette réponse : c'est le mode **requête-réponse**, celui de cette étape. Nest a aussi un mode **événement**, `emit` d'un côté et `@EventPattern` de l'autre, où l'appelant n'attend rien ; l'étape 01 s'en sert.

> 💡 **Remarque.** Un message TCP de Nest ne porte que sa longueur, son nom, ses données et un identifiant : pas de ligne de requête ni d'en-têtes comme en HTTP, et le client garde sa connexion ouverte d'un message à l'autre. Entre des services qui s'appellent des milliers de fois, les messages sont donc plus petits, et chaque appel coûte en général un peu moins. En contrepartie, ce format est propre à Nest : aucune bibliothèque courante d'un autre langage ne le parle. En production, on choisit plutôt HTTP, gRPC (qui garde cet avantage avec un format standard) ou un courtier de messages. Les étapes 01 et 02 passent à RabbitMQ et Kafka, et le code de vos contrôleurs changera très peu : c'est l'intérêt de l'abstraction des transports de Nest.

📖 [Les micro-services avec NestJS](https://docs.nestjs.com/microservices/basics).

## 00.3 - Créer le projet avec la CLI de Nest

<!-- goal: install, create, observe -->

On crée d'abord un projet Nest classique, qui deviendra la gateway. La CLI de Nest s'installe d'habitude en global (`npm i -g @nestjs/cli`) ; ici, `npx` la télécharge et la lance sans rien installer sur votre machine, dans une version fixée, la 12 :

```exec
mkdir -p ~/byte-layers/microservices && cd ~/byte-layers/microservices && npx -y @nestjs/cli@12 new gateway --directory hopla --package-manager npm --skip-git --no-observe --skip-skills --no-interactive
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `mkdir -p ~/byte-layers/microservices && cd …` | crée le dossier des projets du lab, sans erreur s'il existe déjà, et s'y place |
> | `npx -y @nestjs/cli@12 new gateway` | lance la CLI de Nest 12 sans l'installer (`-y` accepte le téléchargement), et crée une application nommée `gateway` |
> | `--directory hopla` | dans le dossier `hopla` |
> | `--package-manager npm` | installe les dépendances avec npm |
> | `--skip-git` | sans créer de dépôt Git : vous le créez vous-même en 00.4 |
> | `--no-observe` | sans le module de télémétrie `@nestjs/observe`, relié à un service en ligne |
> | `--skip-skills` | sans les fichiers de skills pour assistants de code ; la CLI écrit tout de même un court `AGENTS.md`, qui renvoie à la doc de Nest |
> | `--no-interactive` | sans poser de questions |

La commande prend une demi-minute environ, le temps d'installer les dépendances, et finit par `Successfully created project hopla`. Avec npm 11 (livré avec Node 24) sur macOS, elle peut afficher un avertissement `allow-scripts` qui cite `fsevents` : npm n'exécute plus les scripts d'installation des paquets sans votre accord. `fsevents` est un paquet facultatif, propre à macOS, dont le lab n'a pas besoin : vous pouvez ignorer l'avertissement.

Ouvrez le dossier `~/byte-layers/microservices/hopla` dans votre éditeur. Voici ce que la CLI a créé :

| Chemin | Ce que c'est |
|---|---|
| `src/main.ts` | le point d'entrée : crée l'application et la met en écoute |
| `src/app.module.ts` | le **module** racine : la liste des contrôleurs et des services de l'application |
| `src/app.controller.ts`, `src/app.service.ts` | un exemple « Hello World » : un contrôleur qui répond à `GET /`, et le service qu'il appelle |
| `nest-cli.json` | les réglages de la CLI : où sont les sources, comment compiler |
| `package.json` | les dépendances (`@nestjs/core`, `@nestjs/common`, `rxjs`…) et les scripts (`start:dev`, `build`, `test`) |
| `tsconfig.json`, `vitest.config.ts`, `.oxlintrc.json` | la compilation TypeScript, les tests et l'analyse du code |

Ouvrez `src/main.ts`. Il démarre un serveur HTTP sur le port 3000 :

```ts
import { NestFactory } from '@nestjs/core';
import { AppModule } from './app.module.js';

async function bootstrap() {
  const app = await NestFactory.create(AppModule);
  await app.listen(process.env.PORT ?? 3000);
}
await bootstrap();
```

Le projet est en modules ES (`"type": "module"` dans `package.json`) : c'est pourquoi les imports locaux finissent par `.js`, l'extension du fichier compilé, et pourquoi `await bootstrap()` peut s'écrire hors d'une fonction. `NestFactory.create` construit une application **HTTP** à partir du module. C'est cette ligne qui changera pour `rides` et `pricing`, qui ne parleront pas HTTP.

Le contrôle suivant vérifie que le projet est créé :

```verify
D=~/byte-layers/microservices/hopla
[ -f "$D/nest-cli.json" ] && [ -f "$D/src/main.ts" ] || { echo "Le projet n'est pas dans $D : relancez la commande de la section 00.3."; exit 1; }
[ -d "$D/node_modules/@nestjs/core" ] || { echo "Les dépendances ne sont pas installées : relancez npm install dans $D."; exit 1; }
echo "Le projet Nest est créé dans $D."
```

📖 [Premiers pas avec Nest](https://docs.nestjs.com/first-steps) · [La CLI de Nest](https://docs.nestjs.com/cli/overview).

## 00.4 - Passer en monorepo : trois applications et une bibliothèque

<!-- goal: create, install, observe -->

Le projet ne contient qu'une application. Hopla en veut trois, plus du code partagé entre elles. Nest a pour cela un **mode monorepo** : un seul dépôt, un seul `package.json`, et plusieurs projets déclarés dans `nest-cli.json`. On y passe en ajoutant un projet : dès la première application ajoutée, Nest convertit le dossier, et la gateway déménage dans `apps/gateway`.

Ajoutez les deux autres services et une bibliothèque partagée, puis installez le paquet des microservices de Nest :

```exec
cd ~/byte-layers/microservices/hopla && npx nest g app rides && npx nest g app pricing && npx nest g lib contracts --prefix @hopla && npm install @nestjs/microservices
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `npx nest g app rides` | `g` pour `generate` : ajoute une **application**, un programme qui démarre seul, avec son `main.ts` ; ici, la CLI installée dans le projet est utilisée |
> | `npx nest g app pricing` | la troisième application |
> | `npx nest g lib contracts --prefix @hopla` | ajoute une **bibliothèque** : du code partagé, qui ne démarre pas seul ; `--prefix` choisit le début de son nom d'import, `@hopla/contracts` |
> | `npm install @nestjs/microservices` | installe les transports de Nest (TCP ici, RabbitMQ et Kafka plus tard) |

Voici ce que vous obtenez :

| Chemin | Ce que c'est |
|---|---|
| `apps/gateway`, `apps/rides`, `apps/pricing` | les trois applications, chacune avec son `src/main.ts`, son module, un contrôleur et un service d'exemple |
| `libs/contracts` | la bibliothèque partagée, importable partout sous le nom `@hopla/contracts` |
| `nest-cli.json` | la liste des projets du monorepo |
| `tsconfig.json` | l'alias `@hopla/contracts`, dans `paths` |

Ouvrez `nest-cli.json`. La ligne `"monorepo": true` signale le mode, et chaque projet y est déclaré avec son type et son dossier ; extrait :

```json
"monorepo": true,
"root": "apps/gateway",
"projects": {
  "contracts": { "type": "library", "root": "libs/contracts", "entryFile": "index", … },
  "gateway": { "type": "application", "root": "apps/gateway", "entryFile": "main", … },
  "pricing": { "type": "application", "root": "apps/pricing", "entryFile": "main", … },
```

C'est cette liste qui permet de lancer une application par son nom, `npx nest start pricing`. Ouvrez ensuite `tsconfig.json` : la rubrique `paths` fait pointer le nom `@hopla/contracts` vers `libs/contracts/src/index.ts`.

```json
"paths": {
  "@hopla/contracts": ["./libs/contracts/src/index.ts"],
```

Ce nom n'est donc pas un paquet npm, mais un **alias**. À la compilation, la CLI de Nest inclut la bibliothèque dans chaque application qui l'importe : il n'y a rien à construire à part.

> ⚖️ **Un seul `package.json`.** Dans le monorepo Nest, les trois services partagent leurs dépendances et leur version de Nest. C'est simple à tenir à jour, mais ils ne sont plus tout à fait indépendants : mettre à jour une dépendance touche les trois. D'autres équipes préfèrent un `package.json` par service, avec les workspaces npm ou Turborepo.

La CLI a aussi généré des tests d'exemple, dont ce lab ne se sert pas, et un module d'exemple dans la bibliothèque. Le bloc suivant les supprime :

```exec
cd ~/byte-layers/microservices/hopla && rm apps/*/src/*.spec.ts libs/contracts/src/contracts.* && rm -r apps/*/test
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `rm apps/*/src/*.spec.ts` | les tests d'exemple des trois applications ; `*` remplace n'importe quel nom |
> | `libs/contracts/src/contracts.*` | le module et le service d'exemple de la bibliothèque |
> | `rm -r apps/*/test` | les dossiers de tests de bout en bout d'exemple |

Les contrôleurs et services « Hello World » des trois applications restent en place : chaque application compile et se lance, et vous remplacez ces exemples au fil de l'étape.

Faites enfin de ce dossier un dépôt Git. `--skip-git` n'a pas créé de `.gitignore` : le bloc suivant en écrit un, pour que Git ignore les dépendances et le code compilé, puis crée le dépôt.

```exec
cd ~/byte-layers/microservices/hopla && printf 'node_modules/\ndist/\n' > .gitignore && git init -q
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `printf 'node_modules/\ndist/\n'` | écrit deux lignes ; `\n` est un retour à la ligne |
> | `> .gitignore` | envoie ce texte dans le fichier `.gitignore`, créé ou remplacé |
> | `git init -q` | crée le dépôt Git, sans message |

```verify
cd ~/byte-layers/microservices/hopla 2>/dev/null || { echo "Le dossier ~/byte-layers/microservices/hopla n'existe pas."; exit 1; }
grep -q '"monorepo": true' nest-cli.json && [ -d apps/rides ] && [ -d apps/pricing ] && [ -d libs/contracts ] || { echo "Le monorepo est incomplet : relancez la première commande de la section 00.4."; exit 1; }
grep -q '"@nestjs/microservices"' package.json || { echo "@nestjs/microservices n'est pas installé."; exit 1; }
[ -f .gitignore ] && [ -d .git ] || { echo "Le .gitignore ou le dépôt Git manque : relancez la dernière commande de la section 00.4."; exit 1; }
echo "Le monorepo est prêt : gateway, rides, pricing et contracts."
```

📖 [Le mode monorepo de la CLI Nest](https://docs.nestjs.com/cli/monorepo).

## 00.5 - Le contrat partagé entre les services

<!-- goal: configure -->

Pour qu'un message arrive, l'appelant et l'appelé doivent s'accorder sur son **nom** et sur la **forme de ses données**. Plutôt que de recopier ces chaînes dans chaque service, Hopla les range dans la bibliothèque `@hopla/contracts`, que les trois services importent. Le bloc suivant écrit dans `libs/contracts/src/index.ts`, à la place de ce qu'y a mis la CLI, les ports et la forme des données ; les noms des messages, c'est vous qui les écrirez juste après.

```exec
cat > ~/byte-layers/microservices/hopla/libs/contracts/src/index.ts <<'EOF'
// Réglages : où joindre chaque service
export const PORTS = { gateway: 28700, rides: 28711, pricing: 28712 } as const;

// Noms des messages : un objet par service appelé, une clé par message
export const RIDES = { request: 'rides.request' /* TODO : findOne */ } as const;
// TODO : PRICING

// Forme des données échangées
export interface RideRequest {
  riderId: string;
  pickup: string;
  dropoff: string;
  distanceKm: number;
}

export interface Ride extends RideRequest {
  id: string;
  status: 'requested';
  priceCents: number;
  requestedAt: string;
}

export interface EstimateRequest {
  distanceKm: number;
}

export interface PriceEstimate {
  distanceKm: number;
  priceCents: number;
  currency: 'EUR';
}
EOF
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `cat > …/index.ts` | écrit ce que `cat` reçoit dans le fichier, en remplaçant son contenu |
> | `<<'EOF'` | donne à `cat` tout le texte qui suit, jusqu'à la ligne `EOF` ; les guillemets autour de `EOF` empêchent le shell de toucher au texte (aucune variable remplacée) |
>
> Les blocs suivants qui fournissent un fichier utilisent la même construction.

Ouvrez le fichier pour le lire :

| Partie | Ce qu'elle contient |
|---|---|
| `PORTS` | le port de chaque service |
| `RideRequest`, `Ride` | une demande de course, et la course créée : la demande, plus son identifiant, son statut, son prix et sa date |
| `EstimateRequest`, `PriceEstimate` | la question posée à `pricing`, et sa réponse |

Le prix est en **centimes** (`priceCents`), un entier : on évite ainsi les erreurs d'arrondi des nombres à virgule sur des montants.

🚧 **À écrire** : le contrat déclare déjà le premier message, la demande de course : dans l'objet `RIDES`, la clé `request` vaut `'rides.request'`, le nom que le service `rides` écoutera. Sur ce modèle, remplacez les deux `TODO` : ajoutez à `RIDES` la clé `findOne`, puis déclarez l'objet `PRICING` sur la ligne suivante. Les trois messages de l'étape :

| Objet | Clé | Message | Qui le reçoit |
|---|---|---|---|
| `RIDES` | `request` | `rides.request` | `rides` : demander une course |
| `RIDES` | `findOne` | `rides.find-one` | `rides` : lire une course |
| `PRICING` | `estimate` | `pricing.estimate` | `pricing` : estimer un prix |

Le nom d'un message est une simple chaîne. Le préfixer par le service qui le reçoit (`rides.`, `pricing.`) évite les collisions quand les services se multiplient. **`as const`** fait garder à TypeScript la valeur exacte (`'rides.request'`) plutôt que le type `string` : une faute de frappe dans un nom devient une erreur de compilation au lieu d'un message que personne ne reçoit.

📖 [Les assertions `as const` de TypeScript](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-3-4.html#const-assertions).

```hint
Les clés d'un objet se séparent par une virgule : `{ request: 'rides.request', findOne: '…' }`. `PRICING` s'écrit comme `RIDES`, sur une ligne : `export const PRICING = { … } as const;`.
```

````solution
`libs/contracts/src/index.ts` :

```ts
// Noms des messages : un objet par service appelé, une clé par message
export const RIDES = { request: 'rides.request', findOne: 'rides.find-one' } as const;
export const PRICING = { estimate: 'pricing.estimate' } as const;
```
````

> ⚖️ **Un seul fichier pour trois sortes de choses.** Ce contrat mêle des **réglages** (les ports, qui changent d'un environnement à l'autre), les **noms des messages** et la **forme des données**. On le garde en un fichier pour avancer. Dans un vrai projet, on le découpe, par exemple en `settings.ts`, `messages.ts` et `types.ts` que réexporte `index.ts`, pour que chaque fichier n'ait qu'une raison de changer (le principe de responsabilité unique, le S de SOLID) ; et les réglages viennent plutôt de variables d'environnement.

> ⚖️ **Un contrat partagé, un couplage assumé.** Une bibliothèque commune garde les noms justes partout, mais elle lie les services entre eux : changer le contrat oblige à recompiler et redéployer tous ceux qui l'importent. Dans une grande organisation, on publie plutôt le contrat sous forme de schéma (OpenAPI, AsyncAPI, Protobuf) et on le fait évoluer sans casser les anciens appelants. Pour ce lab, la bibliothèque partagée suffit.

Le contrôle compile la bibliothèque :

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q "PriceEstimate" libs/contracts/src/index.ts || { echo "Le contrat n'est pas écrit : relancez le bloc de la section 00.5."; exit 1; }
for m in rides.request rides.find-one pricing.estimate; do grep -q "'$m'" libs/contracts/src/index.ts || { echo "Le message $m n'est pas déclaré dans le contrat."; exit 1; }; done
grep -q "TODO" libs/contracts/src/index.ts && { echo "Il reste le TODO : remplacez-le par RIDES et PRICING."; exit 1; }
npx tsc --noEmit -p libs/contracts/tsconfig.lib.json || { echo "Le contrat ne compile pas : lisez l'erreur ci-dessus."; exit 1; }
echo "Le contrat compile."
```

## 00.6 - pricing, le service de référence : répondre à un message

<!-- goal: configure, implement, run, observe -->

`pricing` calcule le prix d'une course. C'est le service de référence de l'étape : vous le construisez pas à pas, et `rides` et la gateway reprendront son motif. Il a trois fichiers à écrire : son service (le calcul), son `main.ts` (le démarrage en microservice) et son contrôleur (la réponse au message).

### Le calcul du prix

Le calcul n'est pas le sujet du lab : il vous est fourni. Le tarif est une prise en charge de 2,50 €, plus 1,20 € par kilomètre, avec un minimum de 7 € par course. Le bloc suivant remplace le service d'exemple, `apps/pricing/src/pricing.service.ts` :

```exec
cat > ~/byte-layers/microservices/hopla/apps/pricing/src/pricing.service.ts <<'EOF'
import { Injectable } from '@nestjs/common';
import { RpcException } from '@nestjs/microservices';
import type { PriceEstimate } from '@hopla/contracts';

@Injectable()
export class PricingService {
  estimate(distanceKm: number): PriceEstimate {
    if (!Number.isFinite(distanceKm) || distanceKm <= 0) {
      throw new RpcException({ status: 400, message: 'distanceKm doit être un nombre positif' });
    }
    const priceCents = Math.max(250 + Math.round(distanceKm * 120), 700);
    return { distanceKm, priceCents, currency: 'EUR' };
  }
}
EOF
```

Trois mécanismes de Nest sont à l'œuvre autour de ce fichier, comme dans tout service Nest :

| Pièce | Où | Rôle |
|---|---|---|
| `@Injectable()` | sur la classe `PricingService` | en fait un **fournisseur** (*provider*) : une classe que Nest sait créer et donner à ceux qui en ont besoin |
| `providers: [PricingService]` | dans `pricing.module.ts`, généré par la CLI | déclare ce fournisseur dans le module |
| `constructor(private readonly pricingService: PricingService)` | dans le contrôleur | demande le service : Nest lit le type du paramètre, crée une seule instance de `PricingService` et la passe au contrôleur ; c'est l'**injection de dépendances** |

Une ligne du service mérite aussi l'attention : une distance nulle ou négative lève une **`RpcException`**, l'erreur des microservices Nest. Elle ne fait pas tomber le service : elle repart vers l'appelant, dans la réponse au message, avec l'objet qu'on lui donne (`{ status: 400, message }`).

### Démarrer en microservice

Le `main.ts` généré démarre un serveur HTTP avec `NestFactory.create`. Un microservice se démarre avec **`NestFactory.createMicroservice`**, qui prend le module et des options : le **transport**, et l'adresse où écouter.

🚧 **À écrire** : remplacez tout le contenu de `apps/pricing/src/main.ts` par le squelette suivant, et complétez les deux `TODO`.

```ts
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { PricingModule } from './pricing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(PricingModule, {
  // TODO : le transport TCP, pris dans l'énumération Transport
  transport: /* TODO */,
  options: {
    host: process.env.PRICING_HOST ?? '127.0.0.1',
    // TODO : la variable PRICING_PORT convertie avec Number(…),
    //        sinon PORTS.pricing
    port: /* TODO */,
  },
});
await app.listen();
```

L'adresse se lit dans des variables d'environnement, avec une valeur par défaut : l'étape 05 s'en servira pour lancer les services en conteneurs. Une variable d'environnement est toujours une chaîne, alors que le port attendu est un nombre. `127.0.0.1` limite l'écoute à votre machine : personne d'autre ne peut joindre le service.

📖 [Créer un microservice : `createMicroservice` et ses options](https://docs.nestjs.com/microservices/basics#getting-started).

```hint
Le transport s'écrit avec l'énumération `Transport`, importée en tête du fichier. Pour le port, lisez `process.env.PRICING_PORT`, prenez `PORTS.pricing` s'il est absent (`??`), et convertissez le tout avec `Number(…)`.
```

````solution
`apps/pricing/src/main.ts` :

```ts
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { PricingModule } from './pricing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(PricingModule, {
  transport: Transport.TCP,
  options: {
    host: process.env.PRICING_HOST ?? '127.0.0.1',
    port: Number(process.env.PRICING_PORT ?? PORTS.pricing),
  },
});
await app.listen();
```
````

### Répondre au message `pricing.estimate`

Dans une API HTTP, un contrôleur associe une méthode à une **route** : `@Get()` au-dessus de `getHello`, dans le contrôleur généré. Un contrôleur de microservice associe une méthode à un **nom de message**, avec **`@MessagePattern(nom)`** ; **`@Payload()`**, devant un paramètre, lui passe les données du message. Sur la classe, `@Controller()` reste sans argument : le préfixe de route qu'il accepte n'a pas de sens pour des messages.

La méthode attendra aussi un temps lu dans la variable d'environnement `PRICING_DELAY_MS` (0 si elle est absente) : un retard artificiel, qui permettra de simuler un service lent en 00.11. La fonction `sleep`, importée de `node:timers/promises`, fait cette pause : `await sleep(3000)` attend 3 secondes.

> ⚖️ **Un retard volontaire dans le code.** `PRICING_DELAY_MS` est un artifice de lab : il permet de simuler un service lent sans outil supplémentaire. En vrai, on n'écrit pas ce genre de crochet dans le code de production ; on injecte les pannes et les lenteurs de l'extérieur, avec un proxy ou un outil d'ingénierie du chaos.

🚧 **À écrire** : remplacez tout le contenu de `apps/pricing/src/pricing.controller.ts` par le squelette suivant, et complétez les `TODO`. La méthode `estimate` répond au message dont le nom est rangé dans le contrat, reçoit une `EstimateRequest`, attend le retard demandé, puis renvoie le prix calculé par le service.

```ts
import { setTimeout as sleep } from 'node:timers/promises';
import { Controller } from '@nestjs/common';
import { MessagePattern, Payload } from '@nestjs/microservices';
import { PRICING, type EstimateRequest, type PriceEstimate } from '@hopla/contracts';
import { PricingService } from './pricing.service.js';

@Controller()
export class PricingController {
  constructor(private readonly pricingService: PricingService) {}

  // TODO : @MessagePattern(…), avec le nom du message d'estimation,
  //        rangé dans PRICING
  // TODO (paramètre) : les données du message,
  //                    avec @Payload(), de type EstimateRequest
  async estimate(/* TODO */): Promise<PriceEstimate> {
    // TODO : attendre avec sleep(…) PRICING_DELAY_MS millisecondes,
    //        convertie avec Number(…), 0 par défaut
    // TODO : renvoyer this.pricingService.estimate(…),
    //        avec la distance reçue
  }
}
```

Le module `pricing.module.ts` déclare déjà le contrôleur et le service : rien à y changer.

📖 [`@MessagePattern` et `@Payload` : le mode requête-réponse](https://docs.nestjs.com/microservices/basics#request-response) · [Les motifs de messages](https://docs.nestjs.com/microservices/basics#message-and-event-patterns) · [Les fournisseurs et l'injection de dépendances](https://docs.nestjs.com/providers#dependency-injection).

```hint
Le décorateur reçoit le nom du message : `PRICING.estimate`. Le paramètre est décoré par `@Payload()` et typé `EstimateRequest` ; la distance se lit dans son champ `distanceKm`. Comme pour le port, la variable d'environnement est une chaîne à convertir avec `Number(…)`, avec `0` par défaut.
```

````solution
`apps/pricing/src/pricing.controller.ts` :

```ts
import { setTimeout as sleep } from 'node:timers/promises';
import { Controller } from '@nestjs/common';
import { MessagePattern, Payload } from '@nestjs/microservices';
import { PRICING, type EstimateRequest, type PriceEstimate } from '@hopla/contracts';
import { PricingService } from './pricing.service.js';

@Controller()
export class PricingController {
  constructor(private readonly pricingService: PricingService) {}

  @MessagePattern(PRICING.estimate)
  async estimate(@Payload() data: EstimateRequest): Promise<PriceEstimate> {
    await sleep(Number(process.env.PRICING_DELAY_MS ?? 0));
    return this.pricingService.estimate(data.distanceKm);
  }
}
```
````

### Lancer pricing

Chaque service est un processus à part : vous allez les lancer dans **trois terminaux**, un par service, et en garder un quatrième pour vos commandes. Vous pourrez ainsi arrêter un seul service plus loin et voir ce qui arrive aux autres. Ouvrez donc quatre terminaux (ou quatre onglets), numérotés de 1 à 4 dans la suite.

Les blocs marqués « laisser tourner » restent occupés tant que le service tourne : **copiez-les** dans leur terminal plutôt que de les lancer avec ▶, qui envoie toutes les commandes dans un seul terminal, `byte_layers`. Les autres blocs se lancent avec ▶, ou se tapent dans le terminal 4.

Dans le **terminal 1**, lancez `pricing`. `npx nest start pricing --watch` compile l'application `pricing` du monorepo et la démarre en mode surveillance : à chaque fichier enregistré, le service se recompile et redémarre tout seul.

```exec
label: "pricing (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start pricing --watch
```

Le terminal finit par deux lignes : la première dit que le microservice écoute, la seconde que la compilation n'a trouvé aucune erreur.

```
[Nest] 43300  - 11/28/2026, 1:19:34 PM     LOG [NestMicroservice] Nest microservice successfully started +7ms
No typescript errors found.
```

Une erreur de compilation s'affiche à la même place, avec le fichier et la ligne : c'est ce terminal qu'il faut lire quand un contrôle de `pricing` échoue.

### Voir passer un message

`curl` ne sert à rien ici : `pricing` ne parle pas HTTP, mais le protocole TCP de Nest. Pour l'interroger comme le ferait un autre service, et voir ce qui circule sur la connexion, le lab fournit un petit client écrit sans Nest, avec le module `net` de Node (📖 [Parler à un microservice Nest depuis autre chose que Nest](https://docs.nestjs.com/microservices/basics#talking-to-a-server-that-is-not-nest)). Le bloc suivant le crée dans `tools/tcp.mjs` :

```exec
cd ~/byte-layers/microservices/hopla && mkdir -p tools && cat > tools/tcp.mjs <<'EOF'
// Envoie un message à un microservice Nest en TCP, sans passer par Nest.
// Usage : node tools/tcp.mjs <port> <nom du message> '<données JSON>'
import { connect } from 'node:net';

const [port, pattern, data = 'null'] = process.argv.slice(2);
const message = JSON.stringify({ pattern, data: JSON.parse(data), id: '1' });
const frame = `${message.length}#${message}`;

const socket = connect(Number(port), '127.0.0.1', () => {
  console.log('envoyé :', frame);
  socket.write(frame);
});
socket.setTimeout(5000, () => {
  console.log('pas de réponse en 5 s');
  socket.destroy();
});
socket.on('data', (chunk) => {
  console.log('reçu   :', chunk.toString());
  socket.end();
});
socket.on('error', (err) => {
  console.log('erreur :', err.code);
  process.exitCode = 1;
});
EOF
```

Le script envoie un objet JSON : le nom du message (`pattern`), ses données (`data`) et un identifiant (`id`), qui permet de retrouver la réponse quand plusieurs messages se croisent sur la même connexion. Devant, la longueur du JSON et un `#` : TCP transporte un flot d'octets, sans notion de message, et c'est ce préfixe qui dit au destinataire où le message se termine.

Dans le **terminal 4**, demandez le prix d'une course de 8 km :

```exec
cd ~/byte-layers/microservices/hopla && node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":8}'
```

Le script affiche ce qui part et ce qui revient :

```
envoyé : 63#{"pattern":"pricing.estimate","data":{"distanceKm":8},"id":"1"}
reçu   : 91#{"response":{"distanceKm":8,"priceCents":1210,"currency":"EUR"},"isDisposed":true,"id":"1"}
```

La réponse porte le même `id`, le prix dans `response` (2,50 € plus 8 × 1,20 €, soit 1210 centimes), et `isDisposed: true` : c'est la dernière réponse à ce message. Essayez maintenant une distance négative, puis un nom de message mal orthographié :

```exec
cd ~/byte-layers/microservices/hopla && node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":-2}' && node tools/tcp.mjs 28712 pricing.estimat '{"distanceKm":8}'
```

Voici les deux réponses, sans les lignes « envoyé » :

```
reçu   : 100#{"err":{"status":400,"message":"distanceKm doit être un nombre positif"},"isDisposed":true,"id":"1"}
reçu   : 103#{"id":"1","status":"error","err":"There is no matching message handler defined in the remote service."}
```

La `RpcException` revient dans `err`, avec son statut. Le nom mal orthographié ne trouve aucune méthode : c'est pour éviter cette faute que les noms vivent dans le contrat. Le contrôle suivant pose la question de 8 km à `pricing` et attend 1210 centimes :

```verify
cd ~/byte-layers/microservices/hopla || exit 1
R=$(node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":8}' 2>&1)
grep -q 'PRICING_DELAY_MS' apps/pricing/src/pricing.controller.ts || { echo "La méthode estimate ne lit pas PRICING_DELAY_MS : il manque l'attente du retard."; exit 1; }
echo "$R" | grep -q '"priceCents":1210' && { echo "pricing répond au message pricing.estimate."; exit 0; }
echo "$R" | grep -q 'no matching message handler' && { echo "pricing ne répond pas au message pricing.estimate : vérifiez le décorateur @MessagePattern."; exit 1; }
echo "$R" | grep -q 'ECONNREFUSED' && { echo "pricing ne tourne pas : lisez le terminal 1, une erreur de compilation s'y affiche peut-être."; exit 1; }
echo "Réponse inattendue de pricing : $R"
exit 1
```

📖 [Le transport TCP et les messages](https://docs.nestjs.com/microservices/basics#getting-started) · [Les motifs de messages (`@MessagePattern`)](https://docs.nestjs.com/microservices/basics#request-response).

## 00.7 - rides : répondre à son tour, et appeler pricing

<!-- goal: configure, implement, connect, run -->

`rides` reçoit les demandes de course. Il a deux côtés. Côté **serveur**, il répond aux messages de la gateway, exactement comme `pricing` : c'est le même motif, et cette partie est à vous. Côté **client**, il demande le prix à `pricing` avant de créer une course : c'est nouveau, et cette partie est guidée.

### Côté serveur, à vous : le même motif que pricing

Cette partie est volontairement moins guidée : vous avez écrit les mêmes pièces dans `pricing`. Reprenez vos deux fichiers de la section 00.6 comme modèle.

🚧 **À écrire** : remplacez le contenu de `apps/rides/src/main.ts` par un démarrage de `RidesModule` en microservice TCP, sur l'adresse lue dans `RIDES_HOST` et `RIDES_PORT`, avec le port de `rides` du contrat par défaut.

🚧 **À écrire** : remplacez le contenu de `apps/rides/src/rides.controller.ts` par un contrôleur à deux méthodes, qui délèguent au service `RidesService` injecté :

| Méthode | Répond au message | Reçoit | Renvoie |
|---|---|---|---|
| `request` | la demande de course du contrat | une `RideRequest` | `Promise<Ride>`, le résultat de `ridesService.request(…)` |
| `findOne` | la lecture d'une course du contrat | l'identifiant de la course, une `string` | `Ride`, le résultat de `ridesService.findOne(…)` |

Le contrôleur ne compile pas tant que le service n'a pas ces deux méthodes : vous complétez le service juste après.

📖 [Le mode requête-réponse](https://docs.nestjs.com/microservices/basics#request-response) · [Les erreurs d'un microservice : `RpcException`](https://docs.nestjs.com/microservices/exception-filters).

```hint
Le `main.ts` est celui de `pricing`, où `Pricing`, `PRICING` et `pricing` deviennent `Rides`, `RIDES` et `rides`. Dans le contrôleur, les deux noms de messages sont dans l'objet `RIDES` du contrat. Le paramètre de `findOne` est décoré par `@Payload()` comme celui de `request` : les données du message sont ici une simple chaîne.
```

````solution
`apps/rides/src/main.ts` :

```ts
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { RidesModule } from './rides.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(RidesModule, {
  transport: Transport.TCP,
  options: {
    host: process.env.RIDES_HOST ?? '127.0.0.1',
    port: Number(process.env.RIDES_PORT ?? PORTS.rides),
  },
});
await app.listen();
```

`apps/rides/src/rides.controller.ts` :

```ts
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
  findOne(@Payload() id: string): Ride {
    return this.ridesService.findOne(id);
  }
}
```
````

### Côté client, guidé : déclarer un client vers pricing

Pour envoyer un message à `pricing`, `rides` a besoin d'un **client** : un objet `ClientProxy` qui ouvre la connexion TCP et envoie les messages. Un client se déclare dans le module, avec **`ClientsModule.register`** : on lui donne un **nom**, qui sert ensuite à l'injecter là où on en a besoin, un transport et l'adresse du service visé. Le client vise donc la même adresse que celle où `pricing` écoute, vue de l'autre côté.

🚧 **À écrire** : remplacez tout le contenu de `apps/rides/src/rides.module.ts` par le squelette suivant, et complétez les deux `TODO`.

```ts
import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';
import { RidesService } from './rides.service.js';

@Module({
  imports: [
    ClientsModule.register([
      {
        name: 'PRICING_CLIENT',
        transport: /* TODO : le même transport que pricing */,
        options: {
          host: process.env.PRICING_HOST ?? '127.0.0.1',
          port: /* TODO : PRICING_PORT, ou le port de pricing du contrat */,
        },
      },
    ]),
  ],
  controllers: [RidesController],
  providers: [RidesService],
})
export class RidesModule {}
```

📖 [Déclarer un client : `ClientsModule.register`](https://docs.nestjs.com/microservices/basics#client-producer-class).

```hint
Les deux trous prennent les mêmes valeurs que dans le `main.ts` de `pricing` : c'est la même adresse, vue de l'autre côté.
```

````solution
`apps/rides/src/rides.module.ts` :

```ts
import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';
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
    ]),
  ],
  controllers: [RidesController],
  providers: [RidesService],
})
export class RidesModule {}
```
````

### Côté client, guidé : appeler pricing avec `send`

Le service de `rides` garde les courses en mémoire et les retrouve : cette partie-là n'est pas le sujet, elle vous est fournie. Le bloc suivant écrit `apps/rides/src/rides.service.ts` avec deux `TODO`, à l'endroit où le client entre en jeu :

```exec
cat > ~/byte-layers/microservices/hopla/apps/rides/src/rides.service.ts <<'EOF'
import { randomUUID } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import { type ClientProxy, RpcException } from '@nestjs/microservices';
import { catchError, lastValueFrom, throwError, timeout } from 'rxjs';
import { PRICING, type EstimateRequest, type PriceEstimate, type Ride, type RideRequest } from '@hopla/contracts';

@Injectable()
export class RidesService {
  private readonly rides = new Map<string, Ride>();

  // TODO : injecter le client vers pricing

  async request(data: RideRequest): Promise<Ride> {
    // TODO : demander le prix à pricing, et le ranger dans estimate
    const ride: Ride = {
      ...data,
      id: randomUUID(),
      status: 'requested',
      priceCents: 0,
      requestedAt: new Date().toISOString(),
    };
    this.rides.set(ride.id, ride);
    return ride;
  }

  findOne(id: string): Ride {
    const ride = this.rides.get(id);
    if (!ride) throw new RpcException({ status: 404, message: `Course ${id} inconnue` });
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
```

Ouvrez le fichier. Les courses vivent dans une `Map`, et `findOne` lève une `RpcException` de statut 404 pour une course inconnue. La fonction `pricingFailure`, tout en bas, traduit l'échec d'un appel à `pricing` en `{ status, message }` : 504 pour un délai dépassé, 503 pour un service injoignable, et le statut renvoyé par `pricing` s'il en a envoyé un (400 pour une distance invalide).

Le client déclaré dans le module s'injecte par son nom, avec le décorateur **`@Inject('PRICING_CLIENT')`** devant un paramètre du constructeur. Sans ce décorateur, Nest ne sait pas quel objet injecter, et `rides` refuse de démarrer avec l'erreur `Nest can't resolve dependencies of the RidesService`.

L'appel lui-même tient en une expression, mais chaque morceau a un rôle. `send` renvoie un `Observable` ; on le transforme en promesse pour l'attendre avec `await`, et on se protège de deux pannes : un service qui ne répond pas, et un service qui répond par une erreur. Voici l'expression à compléter, puis le rôle de chaque morceau :

```ts
const estimate = await lastValueFrom(
  // TODO (arguments de send) : le nom du message, rangé dans PRICING,
  //                            puis les données : la distance de la demande
  this.pricing.send<PriceEstimate, EstimateRequest>(/* TODO */).pipe(
    // TODO : timeout(…) : échouer sans réponse en 2 secondes
    // TODO : catchError(…) : intercepter l'échec,
    //        et le relancer avec throwError,
    //        en RpcException construite avec pricingFailure(err)
  ),
);
```

| Morceau | Rôle |
|---|---|
| `this.pricing.send<PriceEstimate, EstimateRequest>(nom, données)` | envoie le message ; les deux types disent ce qu'on reçoit et ce qu'on envoie ; les données sont une `EstimateRequest`, qui ne porte que la distance |
| `.pipe(…)` | applique des opérateurs RxJS à la réponse, dans l'ordre |
| `timeout(ms)` | échoue si aucune réponse n'arrive dans le délai donné en millisecondes, au lieu d'attendre sans fin |
| `catchError(…)` | intercepte l'échec : délai dépassé, service injoignable, ou erreur renvoyée par `pricing` |
| `throwError(() => erreur)` | relance une erreur dans l'`Observable` ; ici une `RpcException`, l'erreur de microservice que la gateway saura traduire en HTTP, construite avec ce que renvoie `pricingFailure` |
| `lastValueFrom(…)` | transforme l'`Observable` en promesse, résolue avec la réponse |

🚧 **À écrire** dans `apps/rides/src/rides.service.ts`, en trois gestes :

1. Remplacez le commentaire `TODO : injecter le client vers pricing` par un constructeur qui injecte le client déclaré dans le module, dans une propriété privée nommée `pricing`, de type `ClientProxy`.
2. Remplacez le commentaire `TODO : demander le prix à pricing` par l'expression ci-dessus, complétée.
3. Dans l'objet `ride`, remplacez `priceCents: 0` par le prix reçu.

> ⚖️ **Des noms et un délai écrits en dur.** Le nom `'PRICING_CLIENT'` est répété dans le module et dans le service : une faute de frappe d'un côté, et Nest ne trouve plus le client. Dans un vrai projet, on le range dans une constante exportée, comme les noms des messages du contrat. Les 2 secondes sont écrites dans le code pour rester lisibles. En vrai, ce délai se règle par configuration, et chaque maillon a le sien, plus court que celui de son appelant : si la gateway abandonne au bout d'une seconde, attendre `pricing` deux secondes ne sert à rien.

📖 [Envoyer un message : `send`](https://docs.nestjs.com/microservices/basics#sending-messages) · [Gérer les délais : `timeout`](https://docs.nestjs.com/microservices/basics#handling-timeouts) · [Injecter par un nom : `@Inject`](https://docs.nestjs.com/fundamentals/custom-providers#non-class-based-provider-tokens).

```hint
Le constructeur s'écrit avec le nom du client entre les parenthèses de `@Inject(…)`, devant `private readonly pricing: ClientProxy`. Dans `send`, le nom vient de `PRICING` et les données s'écrivent `{ distanceKm: data.distanceKm }`. Dans `pipe`, `timeout(2000)`, puis `catchError` reçoit l'erreur `err` et renvoie `throwError(() => new RpcException(…))`. Le prix reçu est dans le champ `priceCents` de `estimate`.
```

````solution
`apps/rides/src/rides.service.ts`, le début de la classe `RidesService`, jusqu'à la fin de `request` (`findOne` et `pricingFailure` ne changent pas) :

```ts
  private readonly rides = new Map<string, Ride>();

  constructor(@Inject('PRICING_CLIENT') private readonly pricing: ClientProxy) {}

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
    this.rides.set(ride.id, ride);
    return ride;
  }
```
````

### Lancer rides et lui demander une course

Dans le **terminal 2**, lancez `rides` :

```exec
label: "rides (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start rides --watch
```

Le terminal finit, comme celui de `pricing`, par `Nest microservice successfully started` puis `No typescript errors found.`. Dans le **terminal 4**, envoyez une demande de course à `rides`, avec l'outil de la section 00.6 :

```exec
cd ~/byte-layers/microservices/hopla && node tools/tcp.mjs 28711 rides.request '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

La course revient avec son prix : avant de répondre, `rides` a lui-même envoyé un message à `pricing`.

```
reçu   : 243#{"response":{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8,"id":"ae721e3f-a0b2-4670-8610-d05f6d90c1b5","status":"requested","priceCents":1210,"requestedAt":"2026-11-28T13:02:37.146Z"},"isDisposed":true,"id":"1"}
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
R=$(node tools/tcp.mjs 28711 rides.request '{"riderId":"r-check","pickup":"A","dropoff":"B","distanceKm":8}' 2>&1)
echo "$R" | grep -q '"priceCents":1210' && { echo "rides crée la course avec le prix de pricing."; exit 0; }
echo "$R" | grep -q '"priceCents":0' && { echo "Le prix vaut 0 : rides n'appelle pas encore pricing."; exit 1; }
echo "$R" | grep -q 'ECONNREFUSED' && { echo "rides ne tourne pas : lisez le terminal 2."; exit 1; }
echo "$R" | grep -q 'injoignable' && { echo "rides ne joint pas pricing : vérifiez que pricing tourne (terminal 1), et le port du client."; exit 1; }
echo "Réponse inattendue de rides : $R"; exit 1
```

📖 [Le client d'un microservice : `ClientsModule` et `send`](https://docs.nestjs.com/microservices/basics#client-producer-class) · [Les opérateurs RxJS `timeout`](https://rxjs.dev/api/operators/timeout) et [`catchError`](https://rxjs.dev/api/operators/catchError).

## 00.8 - La gateway, seule porte HTTP

<!-- goal: create, configure, implement, connect -->

La gateway est une application **HTTP** : elle reçoit les requêtes des clients et les transmet à `rides` sous forme de messages. Elle combine donc les deux mondes de Nest, et c'est l'occasion de les comparer. Elle a besoin d'un client vers `rides` (le même geste qu'en 00.7, à vous) et d'un contrôleur HTTP (nouveau, guidé).

### Générer le contrôleur

La CLI sait créer un contrôleur et l'ajouter au module de l'application :

```exec
cd ~/byte-layers/microservices/hopla && npx nest g controller rides --project gateway --flat --no-spec
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `npx nest g controller rides` | crée un contrôleur nommé `rides` : la classe `RidesController`, décorée par `@Controller('rides')` |
> | `--project gateway` | dans l'application `gateway` du monorepo |
> | `--flat` | dans `apps/gateway/src`, sans sous-dossier `rides/` |
> | `--no-spec` | sans fichier de test |

La CLI a créé `apps/gateway/src/rides.controller.ts`, une classe vide, et l'a déclarée dans `apps/gateway/src/app.module.ts`.

### Le client vers rides, à vous

La gateway n'a plus besoin de son exemple « Hello World ». Supprimez son contrôleur et son service :

```exec
cd ~/byte-layers/microservices/hopla && rm apps/gateway/src/app.controller.ts apps/gateway/src/app.service.ts
```

Ouvrez `apps/gateway/src/app.module.ts`. Il déclare encore `AppController` et `AppService` : la gateway ne compile plus tant que vous ne l'avez pas réécrit.

🚧 **À écrire** : réécrivez `apps/gateway/src/app.module.ts` pour qu'il :

- ne mentionne plus `AppController` ni `AppService` (ni leurs imports) ;
- déclare un client nommé `'RIDES_CLIENT'` vers `rides`, sur l'adresse lue dans `RIDES_HOST` et `RIDES_PORT`, avec le port de `rides` du contrat par défaut ;
- garde `RidesController` comme seul contrôleur.

📖 [Déclarer un client : `ClientsModule.register`](https://docs.nestjs.com/microservices/basics#client-producer-class).

```hint
C'est la déclaration du module de `rides` (section 00.7), avec un autre nom et l'adresse de `rides`. La gateway n'a pas de service à elle : le tableau `providers` disparaît.
```

````solution
`apps/gateway/src/app.module.ts` :

```ts
import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';

@Module({
  imports: [
    ClientsModule.register([
      {
        name: 'RIDES_CLIENT',
        transport: Transport.TCP,
        options: {
          host: process.env.RIDES_HOST ?? '127.0.0.1',
          port: Number(process.env.RIDES_PORT ?? PORTS.rides),
        },
      },
    ]),
  ],
  controllers: [RidesController],
})
export class AppModule {}
```
````

### Le contrôleur HTTP, guidé : deux familles de décorateurs

Un contrôleur HTTP de Nest et un contrôleur de microservice se ressemblent : dans les deux cas, un décorateur dit **ce qui déclenche** la méthode, un autre dit **d'où viennent ses données**. Seul ce qui arrive change, une requête HTTP ou un message :

| Côté | Ce qui déclenche la méthode | D'où viennent les données |
|---|---|---|
| HTTP (gateway) | `@Controller('rides')` sur la classe donne le début de la route ; `@Post()`, `@Get(':id')` sur la méthode, la méthode HTTP et la fin de la route | `@Body()` : le corps JSON de la requête ; `@Param('id')` : le morceau `:id` de l'URL |
| Microservice (`pricing`, `rides`) | `@MessagePattern(nom)` : le nom du message | `@Payload()` : les données du message |

`@Payload` n'existe donc que côté microservice : la gateway reçoit du HTTP, elle utilise `@Body` et `@Param`.

Une méthode de contrôleur peut renvoyer directement l'`Observable` de `send` : Nest attend la réponse de `rides` et la renvoie au client HTTP, avec le code 201 pour un `POST` réussi, 200 pour un `GET`. Reste le cas d'erreur : une `RpcException` levée dans `rides` revient dans l'`Observable`, mais ce n'est pas une réponse HTTP. Côté HTTP, Nest renvoie au client le statut d'une **`HttpException`** (de `@nestjs/common`) : il faut donc traduire l'une en l'autre. C'est le rôle d'une petite fonction, `toHttpError`, qui reprend l'idée du `catchError` de `rides` : intercepter l'erreur, et la relancer sous une autre forme.

| Erreur reçue | Statut HTTP renvoyé | Message |
|---|---|---|
| elle porte un `status` (une `RpcException` de `rides` ou de `pricing`) | ce statut | son `message` |
| elle n'en porte pas (`rides` injoignable) | 502, « mauvaise passerelle » | `service injoignable (…)`, avec le code de l'erreur réseau |

🚧 **À écrire** : créez `apps/gateway/src/to-http-error.ts` avec le squelette suivant, et complétez les `TODO`. `toHttpError()` renvoie un **opérateur** RxJS : une fonction qui reçoit un `Observable` et en renvoie un autre, et qui s'utilise dans `.pipe(…)`.

```ts
import { HttpException } from '@nestjs/common';
import { type Observable, catchError, throwError } from 'rxjs';

// Traduit l'erreur d'un service en réponse HTTP : son statut, ou 502 si le service est injoignable.
export function toHttpError<T>() {
  return (source: Observable<T>) =>
    source.pipe(
      catchError((err: { status?: number; message?: string; code?: string }) => {
        // TODO : le statut, celui de l'erreur s'il est un nombre, sinon 502
        // TODO : le message, celui de l'erreur si elle a un statut,
        //        sinon « service injoignable (code) »
        // TODO : relancer avec throwError une HttpException :
        //        le corps { statusCode, message }, puis le statut
      }),
    );
}
```

📖 [Lever une erreur HTTP : `HttpException`](https://docs.nestjs.com/exception-filters#throwing-standard-exceptions) · [Les exceptions HTTP de Nest](https://docs.nestjs.com/exception-filters#built-in-http-exceptions).

```hint
`typeof err.status === 'number'` teste si l'erreur porte un statut. Le code réseau est dans `err.code` (ou, à défaut, `err.message`). La relance s'écrit comme dans `rides`, avec `throwError(() => new HttpException(…))` : le premier argument est le corps de la réponse, le second le statut.
```

````solution
`apps/gateway/src/to-http-error.ts` :

```ts
import { HttpException } from '@nestjs/common';
import { type Observable, catchError, throwError } from 'rxjs';

// Traduit l'erreur d'un service en réponse HTTP : son statut, ou 502 si le service est injoignable.
export function toHttpError<T>() {
  return (source: Observable<T>) =>
    source.pipe(
      catchError((err: { status?: number; message?: string; code?: string }) => {
        const status = typeof err.status === 'number' ? err.status : 502;
        const message = typeof err.status === 'number' ? err.message : `service injoignable (${err.code ?? err.message})`;
        return throwError(() => new HttpException({ statusCode: status, message }, status));
      }),
    );
}
```
````

🚧 **À écrire** : remplacez le contenu de `apps/gateway/src/rides.controller.ts` par le squelette suivant, et complétez les `TODO`.

```ts
import { Body, Controller, Get, Inject, Param, Post } from '@nestjs/common';
import type { ClientProxy } from '@nestjs/microservices';
import type { Observable } from 'rxjs';
import { RIDES, type Ride, type RideRequest } from '@hopla/contracts';
import { toHttpError } from './to-http-error.js';

@Controller('rides')
export class RidesController {
  // TODO : un constructeur qui injecte le client
  //        avec @Inject('RIDES_CLIENT'),
  //        dans une propriété privée rides de type ClientProxy

  // TODO : @Post(), sans argument :
  //        la route /rides vient de @Controller('rides')
  // TODO (paramètre) : le corps de la requête,
  //                    avec @Body(), de type RideRequest
  request(/* TODO */): Observable<Ride> {
    // TODO : renvoyer this.rides.send(…) avec le message RIDES.request
    //        et le corps, puis .pipe(toHttpError())
  }

  // TODO : @Get(…), avec la fin de route ':id'
  // TODO (paramètre) : le morceau :id de l'URL,
  //                    avec @Param('id'), de type string
  findOne(/* TODO */): Observable<Ride> {
    // TODO : renvoyer this.rides.send(…) avec le message RIDES.findOne
    //        et l'identifiant, puis .pipe(toHttpError())
  }
}
```

📖 [Les routes : `@Controller`, `@Post`, `@Get`](https://docs.nestjs.com/controllers#routing) · [Le corps de la requête : `@Body`](https://docs.nestjs.com/controllers#request-payloads) · [Les paramètres de route : `@Param`](https://docs.nestjs.com/controllers#route-parameters) · [L'objet requête et ses décorateurs](https://docs.nestjs.com/controllers#request-object) · [Renvoyer un `Observable`](https://docs.nestjs.com/controllers#asynchronicity).

```hint
Le constructeur s'écrit comme celui du service de `rides` : `constructor(@Inject('RIDES_CLIENT') private readonly rides: ClientProxy) {}`. Un paramètre décoré s'écrit décorateur, nom, type : `@Body() body: RideRequest`. `send` prend les types de la réponse et des données, comme dans `rides` : `this.rides.send<Ride, RideRequest>(…)`.
```

````solution
`apps/gateway/src/rides.controller.ts` :

```ts
import { Body, Controller, Get, Inject, Param, Post } from '@nestjs/common';
import type { ClientProxy } from '@nestjs/microservices';
import type { Observable } from 'rxjs';
import { RIDES, type Ride, type RideRequest } from '@hopla/contracts';
import { toHttpError } from './to-http-error.js';

@Controller('rides')
export class RidesController {
  constructor(@Inject('RIDES_CLIENT') private readonly rides: ClientProxy) {}

  @Post()
  request(@Body() body: RideRequest): Observable<Ride> {
    return this.rides.send<Ride, RideRequest>(RIDES.request, body).pipe(toHttpError());
  }

  @Get(':id')
  findOne(@Param('id') id: string): Observable<Ride> {
    return this.rides.send<Ride, string>(RIDES.findOne, id).pipe(toHttpError());
  }
}
```
````

### Le port de la gateway

Le `main.ts` de la gateway écoute encore sur le port 3000, sur toutes les adresses de la machine. Elle doit écouter sur le port de la gateway du contrat, et seulement sur `127.0.0.1`, comme les deux autres services.

🚧 **À écrire** : dans `apps/gateway/src/main.ts`, remplacez le contenu par un démarrage qui crée l'application HTTP (`NestFactory.create`, comme avant) et l'écoute avec `app.listen(port, adresse)`, l'un lu dans `GATEWAY_PORT` (le port de la gateway du contrat par défaut), l'autre dans `GATEWAY_HOST` (`127.0.0.1` par défaut).

📖 [Démarrer une application HTTP : `NestFactory.create` et `listen`](https://docs.nestjs.com/first-steps).

```hint
`app.listen` prend le port puis l'adresse : `Number(process.env.GATEWAY_PORT ?? PORTS.gateway)`, puis `process.env.GATEWAY_HOST ?? '127.0.0.1'`. N'oubliez pas d'importer `PORTS` depuis `@hopla/contracts`.
```

````solution
`apps/gateway/src/main.ts` :

```ts
import { NestFactory } from '@nestjs/core';
import { PORTS } from '@hopla/contracts';
import { AppModule } from './app.module.js';

const app = await NestFactory.create(AppModule);
await app.listen(Number(process.env.GATEWAY_PORT ?? PORTS.gateway), process.env.GATEWAY_HOST ?? '127.0.0.1');
```
````

Le contrôle suivant compile la gateway, sans la lancer :

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q "RIDES_CLIENT" apps/gateway/src/app.module.ts || { echo "app.module.ts ne déclare pas le client RIDES_CLIENT."; exit 1; }
npx tsc --noEmit -p apps/gateway/tsconfig.app.json || { echo "La gateway ne compile pas : lisez l'erreur ci-dessus (fichier et ligne)."; exit 1; }
echo "La gateway compile."
```

📖 [Les contrôleurs HTTP de Nest](https://docs.nestjs.com/controllers) · [L'injection d'un client](https://docs.nestjs.com/microservices/basics#client-producer-class).

## 00.9 - Lancer la gateway et demander une course

<!-- goal: run, observe -->

Dans le **terminal 3**, lancez la gateway :

```exec
label: "gateway (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start gateway --watch
```

Le terminal finit cette fois par `Nest application successfully started` : c'est une application HTTP, pas un microservice. Le contrôle suivant vérifie que les trois services écoutent sur leur port :

```verify
for p in 28700 28711 28712; do node -e "require('net').connect($p, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))" || { echo "Rien n'écoute sur le port $p : lisez le terminal du service."; exit 1; }; done
echo "pricing, rides et gateway tournent."
```

Dans le **terminal 4**, demandez une course de 8 km, cette fois en HTTP, comme le ferait l'application mobile :

```exec
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

| Option | Rôle |
|---|---|
| `-s` | silencieux : n'affiche que la réponse |
| `-w ' %{http_code}\n'` | écrit le code HTTP de la réponse après son corps |
| `-X POST` | la méthode HTTP |
| `-H 'Content-Type: application/json'` | annonce un corps JSON, pour que Nest le lise |
| `-d '…'` | le corps de la requête |

La gateway répond 201, « créé », avec la course et son prix. Gardez son identifiant (`id`) : la section 00.10 s'en sert.

```
{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8,"id":"15d6ce12-7d2b-4ea8-b412-05981cd17680","status":"requested","priceCents":1210,"requestedAt":"2026-11-28T13:03:20.464Z"} 201
```

La requête a fait le trajet complet : la gateway a envoyé le message `rides.request` à `rides`, qui a envoyé `pricing.estimate` à `pricing`, et chaque réponse est revenue par le même chemin. Relisez maintenant cette course : tapez la commande suivante dans le terminal 4, en remplaçant `<id>` par son identifiant (le bouton ▶ ne connaît pas votre identifiant).

```bash
curl -s -w ' %{http_code}\n' http://127.0.0.1:28700/rides/<id>
```

Elle répond 200 avec la course. Demandez ensuite une course qui n'existe pas :

```exec
curl -s -w ' %{http_code}\n' http://127.0.0.1:28700/rides/abc
```

La course `abc` n'existe pas : `rides` lève une `RpcException` avec le statut 404, que `toHttpError` traduit en réponse HTTP 404 :

```
{"statusCode":404,"message":"Course abc inconnue"} 404
```

La `RpcException` levée dans `rides` a traversé le réseau jusqu'à la gateway, dans l'`Observable` de `send`, et `toHttpError` l'a transformée en réponse 404. Les courses vivent en mémoire de `rides` : à chaque redémarrage du service, par exemple à chaque fichier enregistré, elles disparaissent.

Suivez maintenant une erreur sur tout le trajet : demandez une course sans distance.

```exec
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau"}'
```

La gateway et `rides` laissent passer la demande ; c'est `pricing` qui la refuse, et son erreur remonte jusqu'au client :

```
{"statusCode":400,"message":"distanceKm doit être un nombre positif"} 400
```

> ⚖️ **Pas de validation à l'entrée.** Une demande invalide traverse deux services avant d'être refusée. En vrai, la gateway la vérifie dès l'arrivée, avec un DTO et le `ValidationPipe` de Nest.

Le contrôle suivant demande une course de 8 km à la gateway et attend le prix de 1210 centimes, puis une course inconnue et attend 404 :

```verify
R=$(curl -s -m 5 -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-check","pickup":"A","dropoff":"B","distanceKm":8}')
[ -z "$R" ] && { echo "La gateway ne répond pas sur le port 28700 : lisez le terminal 3."; exit 1; }
N=$(curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:28700/rides/abc)
[ "$N" = 404 ] || { echo "GET /rides/abc répond $N au lieu de 404 : vérifiez findOne et toHttpError."; exit 1; }
echo "$R" | grep -q '"priceCents":1210' && { echo "La gateway crée une course à 12,10 €, et répond 404 pour une course inconnue."; exit 0; }
echo "Réponse inattendue de la gateway : $R"
echo "Lisez les terminaux 1 à 3 : une erreur de compilation ou de démarrage s'y affiche peut-être."
exit 1
```

## 00.10 - 🧪 Une panne franche : pricing s'arrête

<!-- goal: run, observe -->

Une demande de course passe maintenant par trois services, l'un après l'autre, et chacun attend la réponse du suivant : c'est un **appel synchrone**. Le diagramme suivant montre le trajet d'une demande qui réussit :

```mermaid
sequenceDiagram
  participant C as Client
  participant G as gateway
  participant R as rides
  participant P as pricing
  C->>G: POST /rides
  G->>R: rides.request
  R->>P: pricing.estimate
  P-->>R: 1210 centimes
  R-->>G: la course
  G-->>C: 201 et la course
```

Que se passe-t-il si le dernier maillon manque ? Dans le terminal 1, arrêtez `pricing` avec Ctrl+C. Redemandez ensuite une course dans le terminal 4 :

```exec
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

La demande échoue tout de suite, alors que `rides` et la gateway tournent :

```
{"statusCode":503,"message":"pricing est injoignable (ECONNREFUSED)"} 503
```

Relisez maintenant la course créée en 00.9 : tapez la même commande qu'en 00.9, avec son identifiant.

```bash
curl -s -w ' %{http_code}\n' http://127.0.0.1:28700/rides/<id>
```

La lecture répond toujours 200 : elle n'a pas besoin de `pricing`.

Une panne de `pricing` empêche donc de commander une course, même si tout le reste fonctionne : dans une chaîne d'appels synchrones, **la disponibilité de l'ensemble dépend de celle de chaque maillon**. C'est le début d'une **panne en cascade**. Le message est au moins clair, grâce au `catchError` de `rides` : sans lui, la gateway ne recevrait qu'un `Internal server error`.

Relancez `pricing` dans le terminal 1 avec le bloc « pricing (laisser tourner) » de la section 00.6. `rides` se reconnecte tout seul à l'appel suivant : redemandez une course, elle a de nouveau son prix.

## 00.11 - 🧪 Un service lent : pricing ralentit, le `timeout` coupe

<!-- goal: run, observe -->

Une panne franche se voit tout de suite. Un service **lent** est plus traître : sans limite, chaque appelant attend, et les requêtes s'empilent. C'est le rôle du `timeout(2000)` que vous avez écrit dans `rides`. Le diagramme suivant montre ce qui va se passer :

```mermaid
sequenceDiagram
  participant C as Client
  participant G as gateway
  participant R as rides
  participant P as pricing
  C->>G: POST /rides
  G->>R: rides.request
  R->>P: pricing.estimate
  Note over R: 2 s sans réponse : timeout
  R-->>G: erreur 504
  G-->>C: 504
  Note over P: répond à 3 s, trop tard
```

Dans le terminal 1, arrêtez `pricing` (Ctrl+C), puis relancez-le avec un retard de 3 secondes par réponse, grâce à la variable `PRICING_DELAY_MS` que lit son contrôleur. Si vous oubliez d'arrêter l'ancien, le nouveau échoue avec `EADDRINUSE` : le port 28712 est déjà pris.

```exec
label: "pricing lent (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && PRICING_DELAY_MS=3000 npx nest start pricing --watch
```

Dans le terminal 4, redemandez une course. Le format de `-w` affiche cette fois le code HTTP et la durée totale de la requête (`%{time_total}`, en secondes) :

```exec
curl -s -w ' %{http_code} en %{time_total} s\n' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

La réponse arrive au bout de 2 secondes, et non de 3 : `rides` a cessé d'attendre `pricing`.

```
{"statusCode":504,"message":"pricing ne répond pas à temps"} 504 en 2.012 s
```

Le contrôle suivant refait la demande et attend un 504 en moins de 3 secondes :

```verify
OUT=$(curl -s -m 10 -o /dev/null -w '%{http_code} %{time_total}' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-check","pickup":"A","dropoff":"B","distanceKm":8}')
set -- $OUT
[ "$1" = 504 ] || { echo "Réponse $1 au lieu de 504 : pricing tourne-t-il avec PRICING_DELAY_MS=3000, et rides a-t-il son timeout(2000) ?"; exit 1; }
node -e "process.exit(Number('$2') < 3 ? 0 : 1)" || { echo "504 au bout de $2 s : le délai de rides devrait couper à 2 s."; exit 1; }
echo "rides coupe l'attente au bout de $2 s."
```

Le délai protège `rides` d'une attente sans fin, mais la course n'aboutit pas pour autant. On sait traiter ce problème de plusieurs façons, et la suite du lab en montre deux. Ne pas faire attendre le client pour ce qui peut se faire plus tard, avec une file de messages : c'est l'étape 01. Lancer plusieurs exemplaires d'un service et les trouver sans adresse écrite en dur : ce sont les étapes 04 et 05.

> 💡 **Remarque.** D'autres protections existent, que vous croiserez en entreprise : le **retry avec backoff** (réessayer, en attendant un peu plus à chaque fois), et le **circuit breaker**, ou disjoncteur, qui cesse d'appeler un service en échec pendant un moment pour le laisser se rétablir. Le bit [« Synchrone ou asynchrone »](https://byte-layers.com/fr/bits/sync-async-communication) les présente, avec une simulation où l'on règle le délai et les tentatives.

Pour finir, arrêtez `pricing` (Ctrl+C) et relancez-le sans retard, avec le bloc « pricing (laisser tourner) » de la section 00.6. Ce dernier contrôle vérifie qu'une course a de nouveau son prix :

```verify
R=$(curl -s -m 5 -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-check","pickup":"A","dropoff":"B","distanceKm":8}')
echo "$R" | grep -q '"priceCents":1210' || { echo "La demande de course échoue encore ($R) : relancez pricing sans PRICING_DELAY_MS (section 00.6)."; exit 1; }
echo "pricing répond de nouveau sans retard."
```

## 00.12 - Committer l'étape

Votre code de l'étape est prêt : enregistrez-le dans Git, en premier commit du dépôt, pour pouvoir y revenir. L'option `-c` donne une identité de commit pour cette seule commande, au cas où Git n'en connaît pas encore.

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 00 : trois services qui se parlent en TCP"
```

Les trois services peuvent rester lancés, ou s'arrêter avec Ctrl+C dans chaque terminal ; l'étape suivante dit lesquels relancer.

## Récap

- La CLI de Nest crée le projet (`nest new`), puis le passe en **monorepo** dès qu'on lui ajoute une application (`nest g app`) ou une bibliothèque (`nest g lib`) ; `nest-cli.json` liste les projets, et `nest start <app> --watch` en lance un.
- Un **microservice Nest** démarre avec `NestFactory.createMicroservice` et un transport, ici **TCP** ; il répond à un message avec `@MessagePattern(nom)` et lit ses données avec `@Payload()`.
- Un service en appelle un autre avec un `ClientProxy`, déclaré par `ClientsModule.register`, injecté par son nom avec `@Inject`, et sa méthode `send` (requête-réponse).
- La gateway est une application HTTP : `@Post`, `@Get` et `@Body`, `@Param` y jouent le rôle de `@MessagePattern` et `@Payload`.
- La bibliothèque `@hopla/contracts` garde les noms des messages, les types et les ports au même endroit pour tous les services.
- Une erreur dans un microservice revient à l'appelant dans l'`Observable` ; `RpcException`, `catchError` et la gateway la traduisent en code HTTP lisible.
- Dans une chaîne d'appels synchrones, la panne ou la lenteur d'un service bloque toute la demande ; un `timeout` limite l'attente, sans régler le fond.

L'étape suivante fait passer une partie du travail par une file de messages avec RabbitMQ : le client n'attend plus ce qui peut se faire plus tard, comme la génération de la facture d'une course.
