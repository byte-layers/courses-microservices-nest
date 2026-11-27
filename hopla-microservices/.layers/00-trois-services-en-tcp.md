---
title: "00 - Trois services qui se parlent en TCP"
description: "Installer le projet Hopla, comprendre ses trois services et le contrat qu'ils partagent, les lancer, puis brancher le calcul du prix : un service qui répond à un message, un autre qui l'appelle. Observer enfin ce que devient une demande de course quand la tarification tombe ou ralentit."
---

Dans cette première étape, vous installez Hopla et vous le faites tourner : trois services NestJS, dont un seul est ouvert aux clients. Il manque une chose, le prix des courses, et c'est vous qui le branchez : un service répond à une question, un autre la lui pose. Vous finissez par observer ce qui arrive à une demande de course quand le service de tarification s'arrête ou ralentit, le défaut que les étapes suivantes viendront corriger.

> **Contrat de niveau.** Vous êtes à l'aise en TypeScript et vous avez déjà écrit une petite API NestJS : un module, un contrôleur, un service injecté. Ce qui est propre aux micro-services (le transport TCP de Nest, les messages, le client qui appelle un autre service, les erreurs entre services) est expliqué avant d'être utilisé. Chaque geste sur un fichier est écrit en toutes lettres.

Les sections 00.1 à 00.7 sont un **support** : chaque geste est un bloc `exec` que le bouton ▶ lance, et vous pouvez les jouer sans tout comprendre avant de lire les explications. Les sections 00.8 et 00.9 sont l'**exercice** : vous écrivez le code, avec des indices et une solution en recours. Les sections 00.10 et 00.11 sont des expériences à observer.

## 00.1 - Vérifier Node et Git

Le projet utilise NestJS 12, qui demande au moins Node 22.12 ; le lab est testé avec Node 24. Ce contrôle vérifie la version de Node et la présence de Git :

```verify
node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit(a > 22 || (a === 22 && b >= 12) ? 0 : 1)' || { echo "Node $(node -v) est trop ancien : installez Node 22.12 ou plus récent (24 recommandé)."; exit 1; }
git --version >/dev/null 2>&1 || { echo "Git n'est pas installé : installez-le puis rouvrez le terminal."; exit 1; }
echo "Node $(node -v) et Git sont disponibles."
```

Si votre Node est trop ancien, installez la version 24 depuis [nodejs.org](https://nodejs.org/en/download), ou avec un gestionnaire de versions comme `nvm` (`nvm install 24`).

## 00.2 - Cloner le kit du lab

Le kit regroupe ce que le lab vous fournit : le projet de départ (`kit/app`), l'état de fin de chaque étape (`kit/solutions`) et le script de rattrapage (`kit/catch-up.sh`). Clonez le dépôt dans `~/byte-layers/microservices/course`, sauf s'il est déjà là :

```exec
[ -d ~/byte-layers/microservices/course/kit ] || git clone https://github.com/byte-layers/courses-microservices-nest ~/byte-layers/microservices/course
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `[ -d ~/byte-layers/microservices/course/kit ]` | teste si le dossier `kit` existe déjà dans le clone |
> | `\|\|` | n'exécute la suite que si le test a échoué : on ne clone pas deux fois |
> | `git clone <adresse> <dossier>` | copie le dépôt dans le dossier donné, en créant les dossiers parents |

Si le clone existait déjà d'une session précédente, mettez-le à jour avec `git -C ~/byte-layers/microservices/course pull`. Le contrôle suivant vérifie que le kit est en place :

```verify
C=~/byte-layers/microservices/course
[ -f "$C/kit/app/package.json" ] && [ -f "$C/kit/catch-up.sh" ] || { echo "Le kit n'est pas dans $C : relancez la commande de la section 00.2."; exit 1; }
echo "Le kit du lab est dans $C."
```

## 00.3 - Copier le projet et installer ses dépendances

Votre projet ne doit pas vivre dans le clone : vous allez le modifier, et le clone doit rester intact pour les rattrapages. Copiez le projet de départ dans `~/byte-layers/microservices/hopla`, qui devient le vôtre :

```exec
mkdir -p ~/byte-layers/microservices/hopla && cp -R ~/byte-layers/microservices/course/kit/app/. ~/byte-layers/microservices/hopla/
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `mkdir -p …/hopla` | crée le dossier du projet, sans erreur s'il existe déjà |
> | `&&` | n'enchaîne que si la commande précédente a réussi |
> | `cp -R …/kit/app/. …/hopla/` | copie récursivement le contenu de `kit/app`, fichiers cachés compris (le `.` final) |

Parmi ces fichiers cachés, un `.gitignore` exclut de Git les dossiers produits par l'installation et la compilation (`node_modules`, `dist`). Ne relancez pas cette copie plus tard : elle écraserait vos modifications.

Le projet est un **monorepo Nest** : un seul dépôt, un seul `package.json`, et plusieurs applications rangées sous `apps/` (`gateway`, `rides`, `pricing`), plus une bibliothèque partagée sous `libs/` (`contracts`). Le fichier `nest-cli.json` les déclare, pour que la CLI de Nest sache les compiler et les lancer une à une. Une seule commande installe les dépendances de tout le projet, avec les versions figées dans `package-lock.json` :

```exec
cd ~/byte-layers/microservices/hopla && npm install
```

Avec npm 11 (livré avec Node 24) sur macOS, l'installation finit par un avertissement `allow-scripts` qui cite `fsevents` : npm n'exécute plus les scripts d'installation des paquets sans votre accord. `fsevents` est un paquet facultatif, propre à macOS, dont le lab n'a pas besoin : vous pouvez ignorer l'avertissement.

Faites enfin de ce dossier un dépôt Git, avec un premier commit. Le rattrapage écrase vos fichiers par l'état de fin d'étape : un commit vous permet de comparer (`git diff`) ou de revenir en arrière. L'option `-c` donne une identité de commit pour cette seule commande, au cas où Git n'en connaît pas encore.

```exec
cd ~/byte-layers/microservices/hopla && git init -q && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Point de départ"
```

Le contrôle suivant vérifie la copie, l'installation et le commit :

```verify
D=~/byte-layers/microservices/hopla
[ -f "$D/package.json" ] && [ -d "$D/apps/rides" ] || { echo "Le projet n'est pas copié dans $D : relancez la première commande de la section 00.3."; exit 1; }
[ -d "$D/node_modules/@nestjs/microservices" ] || { echo "Les dépendances ne sont pas installées : lancez npm install dans $D."; exit 1; }
(cd "$D" && git log --oneline | grep -q .) || { echo "Le dossier n'a pas de commit : relancez la dernière commande de la section 00.3."; exit 1; }
echo "Le projet est copié, installé, et son premier commit est fait."
```

## 00.4 - Trois services et le transport TCP de Nest

Un **micro-service** est un programme qui fait une seule partie du métier, avec son propre processus, et qui parle aux autres par le réseau. On découpe ainsi une application pour que chaque partie puisse évoluer, être déployée et monter en charge sans les autres ; en échange, chaque appel entre deux parties traverse le réseau, et peut échouer. Ce lab vous montre les deux côtés.

Le point de départ de Hopla compte trois services. Le schéma suivant montre le trajet d'une demande de course tel qu'il sera à la fin de cette étape ; le dernier appel, de `rides` vers `pricing`, est celui que vous allez écrire :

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

Pourquoi une gateway ? Les clients ne connaissent qu'une adresse, et les services restent derrière, sur des ports que personne d'autre n'appelle. Ici, `gateway` est un petit service frontal écrit avec Nest. À l'étape 03, un vrai produit de passerelle d'API, Kong, viendra se placer devant lui, avec les clés et les quotas par client.

Entre les services, Nest propose plusieurs **transports** : la manière dont un message voyage d'un service à l'autre. Ce point de départ utilise le plus simple, **TCP** : `rides` et `pricing` ne sont pas des serveurs HTTP mais des **microservices Nest**, qui écoutent des messages sur un port. Trois pièces font le travail :

| Pièce | Où | Rôle |
|---|---|---|
| `NestFactory.createMicroservice(…, { transport: Transport.TCP })` | `main.ts` de `rides` et `pricing` | démarre le service en écoute TCP, sans serveur HTTP |
| `@MessagePattern('nom.du.message')` | contrôleur du service appelé | désigne la méthode qui répond à ce message, comme `@Get()` désigne celle qui répond à une route |
| `ClientProxy` et sa méthode `send(nom, données)` | service ou contrôleur appelant | envoie un message et renvoie la réponse sous forme d'`Observable` (RxJS) |

Ouvrez `~/byte-layers/microservices/hopla/apps/pricing/src/main.ts` dans votre éditeur : vous y trouvez le premier de ces trois morceaux. L'adresse vient de variables d'environnement, avec le port du contrat (section suivante) par défaut :

```ts
const app = await NestFactory.createMicroservice<MicroserviceOptions>(PricingModule, {
  transport: Transport.TCP,
  options: {
    host: process.env.PRICING_HOST ?? '127.0.0.1',
    port: Number(process.env.PRICING_PORT ?? PORTS.pricing), // 28712
  },
});
await app.listen();
```

`send` attend une réponse : c'est le mode **requête-réponse**, celui de cette étape. Nest a aussi un mode **événement**, `emit` d'un côté et `@EventPattern` de l'autre, où l'appelant n'attend rien ; l'étape 01 s'en sert.

> 💡 **Remarque.** Le transport TCP de Nest est commode pour apprendre, mais son format est propre à Nest : aucune bibliothèque courante d'un autre langage ne le parle. En production, on choisit plutôt HTTP, gRPC ou un courtier de messages. Les étapes 01 et 02 passent à RabbitMQ et Kafka, et le code de vos contrôleurs changera très peu : c'est l'intérêt de l'abstraction des transports de Nest.

📖 [Les micro-services avec NestJS](https://docs.nestjs.com/microservices/basics) · [Le transport TCP](https://docs.nestjs.com/microservices/basics#getting-started).

## 00.5 - Le contrat partagé entre les services

Pour qu'un message arrive, l'appelant et l'appelé doivent s'accorder sur son nom et sur la forme de ses données. Plutôt que de recopier ces chaînes dans chaque service, Hopla les range dans une bibliothèque partagée, `libs/contracts`, que les trois services importent sous le nom `@hopla/contracts`. Voici son fichier, `libs/contracts/src/index.ts` :

```ts
// Réglages : où joindre chaque service
export const PORTS = { gateway: 28700, rides: 28711, pricing: 28712 } as const;

// Noms des messages
export const RIDES = { request: 'rides.request', findOne: 'rides.find-one' } as const;
export const PRICING = { estimate: 'pricing.estimate' } as const;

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
```

Le prix est en **centimes** (`priceCents`), un entier : on évite ainsi les erreurs d'arrondi des nombres à virgule sur des montants.

Le nom `@hopla/contracts` n'est pas un paquet npm : c'est un **alias** déclaré dans `tsconfig.json` (rubrique `paths`), qui pointe vers ce fichier. À la compilation, la CLI de Nest inclut la bibliothèque dans chaque service qui l'importe : il n'y a rien à construire à part, et un changement du contrat est pris en compte au prochain redémarrage des services.

> ⚖️ **Un seul fichier pour trois sortes de choses.** Ce contrat mêle des **réglages** (les ports, qui changent d'un environnement à l'autre), les **noms des messages** et la **forme des données**. On le garde en un fichier pour avancer. Dans un vrai projet, on le découpe, par exemple en `settings.ts`, `messages.ts` et `types.ts` que réexporte `index.ts`, pour que chaque fichier n'ait qu'une raison de changer (le principe de responsabilité unique, le S de SOLID) ; et les réglages viennent plutôt de variables d'environnement.

> ⚖️ **Un contrat partagé, un couplage assumé.** Une bibliothèque commune garde les noms justes partout, mais elle lie les services entre eux : changer le contrat oblige à recompiler et redéployer tous ceux qui l'importent. Dans une grande organisation, on publie plutôt le contrat sous forme de schéma (OpenAPI, AsyncAPI, Protobuf) et on le fait évoluer sans casser les anciens appelants. Pour ce lab, la bibliothèque partagée suffit.

## 00.6 - Lancer les trois services

Chaque service est un processus à part : vous allez les lancer dans **trois terminaux**, et en garder un quatrième pour vos commandes. C'est un peu plus de fenêtres, mais vous pourrez arrêter un seul service plus loin et voir ce qui arrive aux autres.

Ouvrez donc quatre terminaux (ou quatre onglets), numérotés de 1 à 4 dans la suite. Les trois blocs ci-dessous restent occupés tant que le service tourne : **copiez-les** dans leur terminal plutôt que de les lancer avec ▶, qui envoie toutes les commandes dans un seul terminal, `byte_layers`. Les autres blocs de l'étape se lancent avec ▶, ou se tapent dans le terminal 4.

Dans le **terminal 1**, lancez `pricing`. `npx nest start pricing --watch` compile l'application `pricing` du monorepo et la démarre en mode surveillance : à chaque fichier enregistré, le service se recompile et redémarre tout seul.

```exec
label: "pricing (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start pricing --watch
```

Dans le **terminal 2**, lancez `rides` :

```exec
label: "rides (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start rides --watch
```

Dans le **terminal 3**, lancez `gateway` :

```exec
label: "gateway (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start gateway --watch
```

Chaque terminal finit par une ligne de ce genre, ici celle de `pricing`, suivie de `No typescript errors found.` :

```
[Nest] 43300  - 11/27/2026, 1:19:34 PM     LOG [NestMicroservice] Nest microservice successfully started +7ms
```

Pour la gateway, la ligne dit `Nest application successfully started` : c'est une application HTTP, pas un microservice. Les services n'écoutent que sur `127.0.0.1` : personne d'autre que votre machine ne peut les joindre. Le contrôle suivant vérifie que les trois ports sont ouverts :

```verify
for p in 28700 28711 28712; do node -e "require('net').connect($p, '127.0.0.1').on('connect', () => process.exit(0)).on('error', () => process.exit(1))" || { echo "Rien n'écoute sur le port $p : vérifiez le terminal du service (section 00.6)."; exit 1; }; done
echo "pricing, rides et gateway tournent."
```

## 00.7 - Demander une course à la gateway

Dans le **terminal 4**, demandez une course de 8 km. La requête est un `POST` HTTP avec un corps JSON, envoyé à la gateway :

```exec
curl -s -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

| Option | Rôle |
|---|---|
| `-s` | silencieux : n'affiche que la réponse |
| `-X POST` | la méthode HTTP |
| `-H 'Content-Type: application/json'` | annonce un corps JSON, pour que Nest le lise |
| `-d '…'` | le corps de la requête |

La réponse est la course créée, sur une ligne (son identifiant change à chaque fois) :

```
{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8,"id":"0811336a-982a-48ec-bb6d-531da8d4d92c","status":"requested","priceCents":0,"requestedAt":"2026-11-26T22:33:41.774Z"}
```

La course existe, mais son prix vaut `0` : `rides` ne demande encore rien à `pricing`. Avant de corriger cela, suivez le trajet de la requête dans le code, de la porte jusqu'au service.

La gateway reçoit le `POST` dans `apps/gateway/src/rides.controller.ts` et le transmet tel quel à `rides`, sous forme de message :

```ts
@Post()
request(@Body() body: RideRequest): Observable<Ride> {
  return this.rides.send<Ride, RideRequest>(RIDES.request, body).pipe(toHttpError());
}
```

`this.rides` est un `ClientProxy` vers `rides`, enregistré dans `apps/gateway/src/app.module.ts` avec `ClientsModule.register` et injecté par son nom, `'RIDES_CLIENT'`. La méthode renvoie directement l'`Observable` de `send` : Nest attend la réponse et la renvoie au client HTTP. `toHttpError()`, définie dans `apps/gateway/src/to-http-error.ts`, traduit une erreur venue d'un service en réponse HTTP ; vous la verrez à l'œuvre plus bas.

De l'autre côté, `apps/rides/src/rides.controller.ts` répond à ce message :

```ts
@MessagePattern(RIDES.request)
request(@Payload() data: RideRequest): Promise<Ride> {
  return this.ridesService.request(data);
}
```

`@Payload()` donne les données du message, comme `@Body()` donne le corps d'une requête HTTP. Le travail se fait dans `RidesService.request`, qui crée la course et la range dans une `Map` en mémoire.

Retrouvez maintenant une course qui n'existe pas, en affichant le code HTTP de la réponse (`-w ' %{http_code}'` l'écrit après le corps) :

```exec
curl -s -w ' %{http_code}\n' http://127.0.0.1:28700/rides/abc
```

La gateway répond par une erreur 404, avec un message :

```
{"statusCode":404,"message":"Course abc inconnue"} 404
```

`rides` a levé une `RpcException` avec `{ status: 404, message }` (voir `findOne` dans `rides.service.ts`). Une exception dans un microservice Nest n'est pas une réponse HTTP : elle revient à l'appelant comme une erreur dans l'`Observable`. C'est `toHttpError()`, dans la gateway, qui la transforme en réponse 404.

📖 [Les clients (`ClientProxy`)](https://docs.nestjs.com/microservices/basics#client) · [Les exceptions dans un microservice](https://docs.nestjs.com/microservices/exception-filters).

## 00.8 - pricing répond à un message : `@MessagePattern`

Le calcul du prix existe déjà : `PricingService.estimate(distanceKm)`, dans `apps/pricing/src/pricing.service.ts`. Le tarif est une prise en charge de 2,50 €, plus 1,20 € par kilomètre, avec un minimum de 7 € par course ; une distance nulle ou négative est refusée par une `RpcException` de statut 400.

Mais personne ne peut appeler ce calcul depuis l'extérieur. Pour le constater, le kit fournit un petit outil, `tools/tcp.mjs` : il envoie un message à un service en TCP et affiche ce qui part et ce qui revient, exactement comme le ferait un autre service. On lui donne le port, le nom du message et les données en JSON :

```exec
cd ~/byte-layers/microservices/hopla && node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":8}'
```

`pricing` reçoit bien le message, mais répond qu'aucune méthode ne s'en occupe :

```
envoyé : 63#{"pattern":"pricing.estimate","data":{"distanceKm":8},"id":"1"}
reçu   : 103#{"id":"1","status":"error","err":"There is no matching message handler defined in the remote service."}
```

Le transport TCP de Nest envoie du JSON précédé de sa longueur et d'un `#` : `pattern` est le nom du message, `data` ses données, et `id` permet de retrouver la réponse qui correspond à la question.

C'est votre premier exercice. Ouvrez `apps/pricing/src/pricing.controller.ts`. Il contient déjà tout ce qu'il faut autour de la méthode à écrire :

| Déjà dans le fichier | À quoi il sert |
|---|---|
| les imports de `MessagePattern`, `Payload`, `PRICING`, `EstimateRequest` et `PriceEstimate` | ce dont votre méthode a besoin |
| `sleep`, importé de `node:timers/promises` | une pause asynchrone : `await sleep(3000)` attend 3 secondes |
| la classe `PricingController`, avec son constructeur qui injecte `PricingService` sous le nom `pricingService` | et un commentaire `TODO`, à la place de la méthode |

La méthode attendra aussi un temps lu dans la variable d'environnement `PRICING_DELAY_MS` (0 si elle est absente) : un retard artificiel, qui servira à la section 00.11.

> ⚖️ **Un retard volontaire dans le code.** `PRICING_DELAY_MS` est un artifice de lab : il permet de simuler un service lent sans outil supplémentaire. En vrai, on n'écrit pas ce genre de crochet dans le code de production ; on injecte les pannes et les lenteurs de l'extérieur, avec un proxy ou un outil d'ingénierie du chaos.

🚧 **À écrire** : remplacez le commentaire `TODO` par une méthode `estimate` qui :

| Ce qu'elle fait | Comment |
|---|---|
| répond au message `pricing.estimate` | le décorateur `@MessagePattern(…)`, avec le nom pris dans `PRICING` |
| reçoit la distance | un paramètre décoré par `@Payload()`, de type `EstimateRequest` |
| simule un service lent si on le demande | `await sleep(Number(process.env.PRICING_DELAY_MS ?? 0))` ; une variable d'environnement est une chaîne, `Number(…)` la convertit |
| renvoie le prix | `this.pricingService.estimate(…)` avec la distance reçue ; la méthode est `async` et renvoie `Promise<PriceEstimate>` |

Voici le squelette de la méthode à compléter ; les commentaires `TODO` marquent ce que vous écrivez :

```ts
// TODO : le décorateur qui associe la méthode au message PRICING.estimate
async estimate(/* TODO : les données du message, décorées par @Payload() */): Promise<PriceEstimate> {
  // TODO : attendre PRICING_DELAY_MS millisecondes (0 par défaut)
  // TODO : renvoyer le prix calculé par this.pricingService
}
```

Si vous bloquez, un indice puis la solution :

```hint
Le décorateur se place juste au-dessus de la méthode : `@MessagePattern(PRICING.estimate)`. Le paramètre s'écrit `@Payload() data: EstimateRequest`, et la distance se lit dans `data.distanceKm`.
```

````solution
```ts
@MessagePattern(PRICING.estimate)
async estimate(@Payload() data: EstimateRequest): Promise<PriceEstimate> {
  await sleep(Number(process.env.PRICING_DELAY_MS ?? 0));
  return this.pricingService.estimate(data.distanceKm);
}
```

Le fichier complet est dans le kit : [`kit/solutions/00/apps/pricing/src/pricing.controller.ts`](https://github.com/byte-layers/courses-microservices-nest/blob/main/kit/solutions/00/apps/pricing/src/pricing.controller.ts).
````

Enregistrez : dans le terminal 1, Nest recompile et redémarre `pricing`, qui affiche de nouveau `Nest microservice successfully started`. Une erreur de compilation s'affiche à la même place, avec le fichier et la ligne.

Reposez ensuite la question à `pricing`. `curl` ne servirait à rien ici : `pricing` ne parle pas HTTP, mais le protocole TCP de Nest, que `tools/tcp.mjs` utilise.

```exec
cd ~/byte-layers/microservices/hopla && node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":8}'
```

Cette fois, `pricing` renvoie le prix d'une course de 8 km, en centimes, dans le champ `response` :

```
envoyé : 63#{"pattern":"pricing.estimate","data":{"distanceKm":8},"id":"1"}
reçu   : 91#{"response":{"distanceKm":8,"priceCents":1210,"currency":"EUR"},"isDisposed":true,"id":"1"}
```

Le contrôle suivant pose la même question à `pricing` et attend 1210 centimes :

```verify
cd ~/byte-layers/microservices/hopla || exit 1
R=$(node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":8}' 2>&1)
echo "$R" | grep -q '"priceCents":1210' && { echo "pricing répond au message pricing.estimate."; exit 0; }
echo "$R" | grep -q 'no matching message handler' && { echo "pricing ne répond pas encore au message pricing.estimate : vérifiez le décorateur @MessagePattern (section 00.8)."; exit 1; }
echo "$R" | grep -q 'ECONNREFUSED' && { echo "pricing ne tourne pas : lisez le terminal 1, une erreur de compilation s'y affiche peut-être."; exit 1; }
echo "Réponse inattendue de pricing : $R"
exit 1
```

📖 [Les motifs de messages (`@MessagePattern`)](https://docs.nestjs.com/microservices/basics#request-response).

## 00.9 - rides appelle pricing : `ClientProxy` et `send`

`rides` doit maintenant appeler `pricing` avant de créer une course. Il lui faut un client vers `pricing`, comme la gateway en a un vers `rides`, puis l'appel lui-même. Cela se fait en deux fichiers, dans cet ordre : le module d'abord, le service ensuite. Si vous enregistrez le service avant le module, `rides` affiche un temps l'erreur `Nest can't resolve dependencies of the RidesService`, qui disparaît quand le module est enregistré à son tour.

### Déclarer le client pricing avec `ClientsModule`

Le client se déclare dans le module, avec `ClientsModule.register` : on lui donne un nom, qui sert de jeton d'injection, un transport et l'adresse du service. Ouvrez `apps/rides/src/rides.module.ts`. Son tableau `imports` est vide, à part un commentaire `TODO` ; les imports de `ClientsModule`, `Transport` et `PORTS` sont déjà en tête du fichier. Inspirez-vous de `apps/gateway/src/app.module.ts`, qui déclare de la même façon un client vers `rides`, nommé `'RIDES_CLIENT'`.

🚧 **À écrire** : remplacez le commentaire `TODO` du tableau `imports` par la déclaration suivante, en complétant les deux trous :

```ts
ClientsModule.register([
  {
    name: 'PRICING_CLIENT',
    transport: /* TODO : le transport TCP */,
    options: {
      host: process.env.PRICING_HOST ?? '127.0.0.1',
      port: /* TODO : PRICING_PORT, ou le port de pricing pris dans PORTS */,
    },
  },
]),
```

L'adresse se lit d'abord dans des variables d'environnement (`PRICING_HOST`, `PRICING_PORT`), avec une valeur par défaut. Une variable d'environnement est toujours une chaîne : convertissez le port avec `Number(…)`.

```hint
Le transport s'écrit `Transport.TCP`, et le port `Number(process.env.PRICING_PORT ?? PORTS.pricing)`.
```

### Appeler pricing : `send`, `timeout`, `catchError`

Ouvrez `apps/rides/src/rides.service.ts`. Tous les imports nécessaires sont déjà en tête du fichier, ainsi que la fonction `pricingFailure`, tout en bas. La méthode `request` crée une course avec `priceCents: 0` ; deux commentaires `TODO` marquent où injecter le client et où l'appeler.

L'appel tient en une expression, mais chaque morceau a un rôle. `send` renvoie un `Observable` ; on le transforme en promesse pour l'attendre avec `await`, et on se protège de deux pannes : un service qui ne répond pas, et un service qui répond par une erreur.

```ts
const estimate = await lastValueFrom(
  this.pricing.send<PriceEstimate, EstimateRequest>(PRICING.estimate, { distanceKm: data.distanceKm }).pipe(
    timeout(2000),
    catchError((err: unknown) => throwError(() => new RpcException(pricingFailure(err)))),
  ),
);
```

| Morceau | Rôle |
|---|---|
| `this.pricing.send<PriceEstimate, EstimateRequest>(nom, données)` | envoie le message ; les deux types disent ce qu'on reçoit et ce qu'on envoie |
| `.pipe(…)` | applique des opérateurs RxJS à la réponse, dans l'ordre |
| `timeout(2000)` | échoue si aucune réponse n'arrive en 2 secondes, au lieu d'attendre sans fin |
| `catchError(…)` | intercepte l'échec : délai dépassé, service injoignable, ou erreur renvoyée par `pricing` |
| `pricingFailure(err)` | traduit l'échec en `{ status, message }` : 504 pour un délai dépassé, 503 pour un service injoignable, et le statut renvoyé par `pricing` s'il en a envoyé un (400 pour une distance invalide) |
| `throwError(() => new RpcException(…))` | relance l'échec comme une erreur de microservice, que la gateway saura traduire en HTTP |
| `lastValueFrom(…)` | transforme l'`Observable` en promesse, résolue avec la réponse |

🚧 **À écrire** dans `rides.service.ts`, en trois gestes :

1. Remplacez le commentaire `TODO (étape 00) : injecter le client vers pricing` par un constructeur qui injecte le client : `@Inject('PRICING_CLIENT')` devant un paramètre `private readonly pricing: ClientProxy`.
2. Au début de `request`, remplacez le commentaire `TODO` par l'appel ci-dessus, qui range la réponse dans `estimate`.
3. Dans l'objet `ride`, remplacez `priceCents: 0` par le prix reçu, `estimate.priceCents`.

> ⚖️ **Des noms et un délai écrits en dur.** Le nom `'PRICING_CLIENT'` est répété dans le module et dans le service : une faute de frappe d'un côté, et Nest ne trouve plus le client. Dans un vrai projet, on le range dans une constante exportée, comme les noms des messages du contrat. Les 2 secondes sont écrites dans le code pour rester lisibles. En vrai, ce délai se règle par configuration, et se choisit plus court que celui de l'appelant : si la gateway abandonne au bout d'une seconde, attendre `pricing` deux secondes ne sert à rien.

Si vous bloquez, un indice puis la solution complète des deux fichiers :

```hint
Le constructeur s'écrit `constructor(@Inject('PRICING_CLIENT') private readonly pricing: ClientProxy) {}`. Sans `@Inject('PRICING_CLIENT')`, Nest ne sait pas quel client injecter, et `rides` refuse de démarrer avec l'erreur `Nest can't resolve dependencies of the RidesService`.
```

````solution
Dans `apps/rides/src/rides.module.ts` :

```ts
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
```

Dans `apps/rides/src/rides.service.ts` :

```ts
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

Les fichiers complets sont dans le kit, sous [`kit/solutions/00/apps/rides/src`](https://github.com/byte-layers/courses-microservices-nest/tree/main/kit/solutions/00/apps/rides/src).
````

Enregistrez les deux fichiers : `rides` redémarre dans le terminal 2. Redemandez alors la même course de 8 km, dans le terminal 4 :

```exec
curl -s -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

La course a maintenant un prix : 2,50 € plus 8 × 1,20 €, soit 12,10 €. Gardez son identifiant (`id`) : la section suivante s'en sert.

```
{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8,"id":"04cf5c85-54ea-4d5a-9b19-603d89be059d","status":"requested","priceCents":1210,"requestedAt":"2026-11-26T22:32:39.584Z"}
```

Le contrôle suivant demande une course de 8 km à la gateway et attend le prix de 1210 centimes :

```verify
R=$(curl -s -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-check","pickup":"A","dropoff":"B","distanceKm":8}')
echo "$R" | grep -q '"priceCents":1210' && { echo "La course a son prix : 12,10 € pour 8 km."; exit 0; }
echo "$R" | grep -q '"priceCents":0' && { echo "Le prix vaut toujours 0 : rides n'appelle pas encore pricing (section 00.9)."; exit 1; }
echo "Réponse inattendue de la gateway : $R"
echo "Lisez les terminaux 1 et 2 : une erreur de compilation ou de démarrage s'y affiche."
exit 1
```

📖 [`ClientsModule` et l'injection d'un client](https://docs.nestjs.com/microservices/basics#client) · [Les opérateurs RxJS `timeout`](https://rxjs.dev/api/operators/timeout) et [`catchError`](https://rxjs.dev/api/operators/catchError).

## 00.10 - 🧪 Une panne franche : pricing s'arrête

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

Que se passe-t-il si le dernier maillon manque ? Dans le terminal 1, arrêtez `pricing` avec Ctrl+C. Redemandez ensuite une course dans le terminal 4, en affichant le code HTTP de la réponse :

```exec
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

La demande échoue tout de suite, alors que `rides` et la gateway tournent :

```
{"statusCode":503,"message":"pricing est injoignable (ECONNREFUSED)"} 503
```

Lisez maintenant la course créée à la fin de la section 00.9, en remplaçant `<id>` par son identifiant. Une course plus ancienne a disparu : `rides` garde ses courses en mémoire, et chaque redémarrage du service, à chaque fichier enregistré, les efface.

```exec
curl -s -w ' %{http_code}\n' http://127.0.0.1:28700/rides/<id>
```

La lecture répond toujours 200 : elle n'a pas besoin de `pricing`.

Une panne de `pricing` empêche donc de commander une course, même si tout le reste fonctionne : dans une chaîne d'appels synchrones, **la disponibilité de l'ensemble dépend de celle de chaque maillon**. C'est le début d'une **panne en cascade**. Le message est au moins clair, grâce au `catchError` : sans lui, la gateway ne recevrait qu'un `Internal server error`.

Relancez `pricing` dans le terminal 1 avec le bloc « pricing (laisser tourner) » de la section 00.6. `rides` se reconnecte tout seul à l'appel suivant : redemandez une course, elle a de nouveau son prix.

## 00.11 - 🧪 Un service lent : pricing ralentit, le `timeout` coupe

Une panne franche se voit tout de suite. Un service **lent** est plus traître : sans limite, chaque appelant attend, et les requêtes s'empilent. C'est le rôle du `timeout(2000)` que vous avez écrit. Le diagramme suivant montre ce qui va se passer :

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

Dans le terminal 1, arrêtez `pricing` (Ctrl+C), puis relancez-le avec un retard de 3 secondes par réponse, grâce à la variable `PRICING_DELAY_MS` que lit le contrôleur. Si vous oubliez d'arrêter l'ancien, le nouveau échoue avec `EADDRINUSE` : le port 28712 est déjà pris.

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

Le délai protège `rides` d'une attente sans fin, mais la course n'aboutit pas pour autant. On sait traiter ce problème de plusieurs façons, et la suite du lab en montre deux. Ne pas faire attendre le client pour ce qui peut se faire plus tard, avec une file de messages : c'est l'étape 01. Lancer plusieurs exemplaires d'un service et les trouver sans adresse écrite en dur : ce sont les étapes 04 et 05.

> 💡 **Remarque.** D'autres protections existent, que vous croiserez en entreprise : le **retry avec backoff** (réessayer, en attendant un peu plus à chaque fois), et le **circuit breaker**, ou disjoncteur, qui cesse d'appeler un service en échec pendant un moment pour le laisser se rétablir. Le bit [« Synchrone ou asynchrone »](https://byte-layers.com/fr/bits/sync-async-communication) les présente, avec une simulation où l'on règle le délai et les tentatives.

Pour finir, arrêtez `pricing` (Ctrl+C) et relancez-le sans retard, avec le bloc « pricing (laisser tourner) » de la section 00.6. Le contrôle suivant vérifie qu'une course a de nouveau son prix :

```verify
R=$(curl -s -m 5 -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-check","pickup":"A","dropoff":"B","distanceKm":8}')
echo "$R" | grep -q '"priceCents":1210' || { echo "La demande de course échoue encore ($R) : relancez pricing sans PRICING_DELAY_MS (section 00.6)."; exit 1; }
echo "pricing répond de nouveau sans retard."
```

## 00.12 - Committer l'étape

Votre code de l'étape est prêt : enregistrez-le dans Git avant de passer à la suite, pour pouvoir y revenir. Si Git répond `nothing to commit`, c'est que tout est déjà enregistré, par exemple après un rattrapage.

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 00 : pricing répond, rides l'appelle"
```

Les trois services peuvent rester lancés, ou s'arrêter avec Ctrl+C dans chaque terminal ; l'étape suivante dira lesquels relancer.

## Récap

- Hopla compte trois services : la **gateway**, seule ouverte aux clients en HTTP, et `rides` et `pricing`, des **microservices Nest** qui écoutent des messages en **TCP**.
- Un service répond à un message avec `@MessagePattern(nom)` et lit ses données avec `@Payload()` ; un autre l'appelle avec un `ClientProxy`, déclaré par `ClientsModule.register` et injecté par son nom, et sa méthode `send` (requête-réponse).
- Le paquet `@hopla/contracts` garde les noms des messages, les types et les ports au même endroit pour tous les services.
- Une erreur dans un microservice revient à l'appelant dans l'`Observable` ; `RpcException`, `catchError` et la gateway la traduisent en code HTTP lisible.
- Dans une chaîne d'appels synchrones, la panne ou la lenteur d'un service bloque toute la demande ; un `timeout` limite l'attente, sans régler le fond.

L'étape suivante fait passer une partie du travail par une file de messages avec RabbitMQ : le client n'attend plus ce qui peut se faire plus tard, comme la génération de la facture d'une course.
