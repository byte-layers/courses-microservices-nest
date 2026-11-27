---
title: "00 - Trois services qui se parlent en TCP"
description: "Créer de zéro un monorepo NestJS de trois services : une gateway HTTP, et deux microservices, rides et pricing, qui échangent des messages en TCP. Voir passer ces messages sur le réseau, puis observer ce que devient une demande de course quand pricing tombe ou ralentit."
---

Vous créez Hopla de zéro : trois services NestJS, chacun dans son processus. Le client ne parle qu'à la **gateway**, en HTTP ; la gateway transmet la demande au service des courses, `rides`, qui demande le prix au service de tarification, `pricing`. Entre services, pas de HTTP : des **messages** sur une connexion **TCP**.

```mermaid
flowchart LR
  C[client curl] -- "HTTP :28700" --> G[gateway]
  G -- "TCP :28711<br>rides.request" --> R[rides]
  R -- "TCP :28712<br>pricing.estimate" --> P[pricing]
```

La plupart des sections se terminent par un contrôle. Les blocs marqués « laisser tourner » occupent leur terminal : copiez-les chacun dans un **nouveau terminal**, plutôt que de les lancer avec ▶, qui envoie tout dans le même terminal.

## 00.1 - Créer le monorepo

Le projet utilise NestJS 12, qui demande **Node 24** (avec Node 22, l'installation du projet échoue). Ce contrôle vérifie Node et Git :

```verify
[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 24 ] 2>/dev/null || { echo "Node $(node -v 2>/dev/null) : installez Node 24 (nodejs.org, ou nvm install 24)."; exit 1; }
git --version >/dev/null 2>&1 || { echo "Git n'est pas installé."; exit 1; }
echo "Node $(node -v) et Git sont prêts."
```

On crée d'abord un projet Nest classique, la future gateway, avec la CLI de Nest :

```exec
mkdir -p ~/byte-layers/microservices && cd ~/byte-layers/microservices && npx -y @nestjs/cli@12 new gateway --directory hopla --package-manager npm --skip-git --no-observe --skip-skills --no-interactive
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `npx -y @nestjs/cli@12 new gateway` | lance la CLI de Nest 12 sans l'installer, et crée une application nommée `gateway` |
> | `--directory hopla` | dans le dossier `hopla` |
> | `--package-manager npm` | installe les dépendances avec npm |
> | `--skip-git` | sans créer de dépôt Git : vous le créez vous-même plus bas |
> | `--no-observe` | sans le module de télémétrie `@nestjs/observe`, relié à un service en ligne |
> | `--skip-skills` | sans les consignes pour assistants de code |
> | `--no-interactive` | sans poser de questions |

On ajoute ensuite les deux autres services et une bibliothèque partagée. Dès la première application ajoutée, Nest passe le projet en **monorepo** : la gateway déménage dans `apps/gateway`. Enfin, on installe le paquet des microservices de Nest :

```exec
cd ~/byte-layers/microservices/hopla && npx nest g app rides && npx nest g app pricing && npx nest g lib contracts --prefix @hopla && npm install @nestjs/microservices
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `npx nest g app rides` | ajoute une **application** : un programme qui démarre seul, avec son `main.ts` |
> | `npx nest g lib contracts --prefix @hopla` | ajoute une **bibliothèque** : du code partagé, qui ne démarre pas seul ; `--prefix` choisit le début de son nom d'import, `@hopla/contracts` |
> | `npm install @nestjs/microservices` | installe les transports de Nest (TCP ici, RabbitMQ et Kafka plus tard) |

Voici ce que vous obtenez :

| Chemin | Ce que c'est |
|---|---|
| `apps/gateway`, `apps/rides`, `apps/pricing` | les trois applications, chacune avec son `main.ts` |
| `libs/contracts` | une bibliothèque partagée, importable partout sous le nom `@hopla/contracts` |
| `nest-cli.json` | la liste des projets du monorepo (`"monorepo": true`) |
| `tsconfig.json` | l'alias `@hopla/contracts`, dans `paths` |

> ⚖️ **Un seul `package.json`.** Dans le monorepo Nest, les trois services partagent leurs dépendances et leur version de Nest. C'est simple à tenir à jour, mais ils ne sont plus tout à fait indépendants : mettre à jour une dépendance touche les trois. D'autres équipes préfèrent un `package.json` par service, avec npm workspaces ou Turborepo.

La CLI a généré des exemples « Hello World » et leurs tests, dont on ne se sert pas. Le bloc suivant les supprime, crée le `.gitignore` (que `--skip-git` n'a pas créé) et le dépôt Git :

```exec
cd ~/byte-layers/microservices/hopla && rm apps/gateway/src/app.controller.ts apps/gateway/src/app.service.ts apps/*/src/*.spec.ts libs/contracts/src/contracts.* && rm -r apps/*/test && printf 'node_modules/\ndist/\n' > .gitignore && git init -q
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `rm apps/gateway/src/app.controller.ts apps/gateway/src/app.service.ts` | supprime le contrôleur et le service d'exemple de la gateway |
> | `apps/*/src/*.spec.ts` | les tests d'exemple des trois applications ; `*` remplace n'importe quel nom |
> | `libs/contracts/src/contracts.*` | le module et le service d'exemple de la bibliothèque |
> | `rm -r apps/*/test` | les dossiers de tests de bout en bout d'exemple |
> | `printf 'node_modules/\ndist/\n' > .gitignore` | écrit deux lignes dans `.gitignore` : Git ignorera les dépendances et le code compilé |
> | `git init -q` | crée le dépôt Git, sans message |

Le module de la gateway importe encore les deux fichiers supprimés : il ne compile plus, vous le réécrivez en 00.5.

```verify
cd ~/byte-layers/microservices/hopla 2>/dev/null || { echo "Le dossier ~/byte-layers/microservices/hopla n'existe pas."; exit 1; }
grep -q '"monorepo": true' nest-cli.json && [ -d apps/rides ] && [ -d apps/pricing ] && [ -d libs/contracts ] || { echo "Le monorepo est incomplet : relancez la deuxième commande."; exit 1; }
grep -q '"@nestjs/microservices"' package.json || { echo "@nestjs/microservices n'est pas installé."; exit 1; }
[ -f .gitignore ] && [ -d .git ] || { echo "Le .gitignore ou le dépôt Git manque : relancez la dernière commande."; exit 1; }
echo "Le monorepo est prêt : gateway, rides, pricing et contracts."
```

📖 [Le mode monorepo de la CLI Nest](https://docs.nestjs.com/cli/monorepo).

## 00.2 - Le contrat partagé : noms des messages et types

Deux services qui échangent un message doivent être d'accord sur son **nom** et sur la **forme de ses données**. Ce contrat, on l'écrit une fois, dans `@hopla/contracts`, et les trois services l'importent.

🚧 **À écrire** : remplacez le contenu de `libs/contracts/src/index.ts` par les constantes et les types suivants, tous exportés.

| Nom | Contenu |
|---|---|
| `PORTS` | `gateway: 28700`, `rides: 28711`, `pricing: 28712` |
| `RIDES` | `request: 'rides.request'`, `findOne: 'rides.find-one'` |
| `PRICING` | `estimate: 'pricing.estimate'` |
| `RideRequest` | `riderId`, `pickup`, `dropoff` (texte), `distanceKm` (nombre) |
| `Ride` | une `RideRequest`, plus `id`, `status: 'requested'`, `priceCents`, `requestedAt` (date en texte) |
| `EstimateRequest` | `distanceKm` (nombre) |
| `PriceEstimate` | `distanceKm`, `priceCents` (nombres), `currency: 'EUR'` |

```hint
Écrivez les trois constantes avec `as const`, pour que TypeScript garde les valeurs exactes (`'rides.request'`) et non le type `string`. `Ride` s'écrit `interface Ride extends RideRequest { … }`.
```

````solution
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
````

> ⚖️ **Un seul fichier pour trois sortes de choses.** Ce contrat mêle des **réglages** (les ports, qui changent d'un environnement à l'autre), les **noms des messages** et la **forme des données**. On le garde en un fichier pour avancer. Dans un vrai projet, on le découpe, par exemple en `settings.ts`, `messages.ts` et `types.ts` que réexporte `index.ts`, pour que chaque fichier n'ait qu'une raison de changer (le principe de responsabilité unique, le S de SOLID) ; et les réglages viennent plutôt de variables d'environnement.

Le contrôle compile la bibliothèque et cherche les noms des messages :

```verify
cd ~/byte-layers/microservices/hopla || exit 1
npx tsc --noEmit -p libs/contracts/tsconfig.lib.json || { echo "Le contrat ne compile pas : lisez l'erreur ci-dessus."; exit 1; }
node -e 'const s = require("fs").readFileSync("libs/contracts/src/index.ts", "utf8"); for (const v of ["28711", "28712", "rides.request", "rides.find-one", "pricing.estimate"]) if (!s.includes(v)) { console.log("Il manque " + v + " dans le contrat."); process.exit(1); }'
echo "Le contrat compile."
```

## 00.3 - pricing répond à un message

`pricing` calcule le prix d'une course. Ce n'est pas une API HTTP : c'est un **microservice Nest**, qui écoute des messages sur un port TCP et répond à ceux dont il connaît le nom.

### Démarrer en microservice

La CLI a généré un `main.ts` qui démarre un serveur HTTP (`NestFactory.create`). Un microservice se démarre avec `NestFactory.createMicroservice`, qui prend le module et un **transport**.

🚧 **À écrire** : remplacez le contenu de `apps/pricing/src/main.ts` par ce squelette, et complétez les deux `TODO`.

```ts
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { PricingModule } from './pricing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(PricingModule, {
  transport: /* TODO : le transport TCP */,
  options: {
    host: process.env.PRICING_HOST ?? '127.0.0.1',
    port: /* TODO : PRICING_PORT, ou le port de pricing du contrat */,
  },
});
await app.listen();
```

L'adresse se lit dans des variables d'environnement, avec une valeur par défaut : l'étape 05 s'en servira pour lancer les services en conteneurs. Une variable d'environnement est toujours une chaîne : convertissez le port avec `Number(…)`.

```hint
`transport: Transport.TCP` et `port: Number(process.env.PRICING_PORT ?? PORTS.pricing)`.
```

````solution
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

### Calculer le prix

🚧 **À écrire** : dans `apps/pricing/src/pricing.service.ts`, remplacez `getHello` par une méthode `estimate(distanceKm: number): PriceEstimate`.

- Le tarif : 2,50 € de prise en charge, plus 1,20 € par kilomètre, avec un minimum de 7 € par course. Les prix sont en **centimes**, arrondis.
- Si `distanceKm` n'est pas un nombre positif, la méthode lève une `RpcException` (de `@nestjs/microservices`) avec l'objet `{ status: 400, message: 'distanceKm doit être un nombre positif' }`. C'est l'erreur des microservices : elle repart vers l'appelant au lieu de faire tomber le service.

```hint
`Number.isFinite(distanceKm)` écarte à la fois ce qui n'est pas un nombre et `NaN`. Le prix : `Math.max(250 + Math.round(distanceKm * 120), 700)`.
```

````solution
```ts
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
```
````

### Répondre au message `pricing.estimate`

Un contrôleur HTTP associe une méthode à une route (`@Get`). Un contrôleur de microservice l'associe à un **nom de message**, avec `@MessagePattern(nom)` ; `@Payload()` lui passe les données du message.

🚧 **À écrire** : dans `apps/pricing/src/pricing.controller.ts`, remplacez `getHello` et son `@Get()` par une méthode `estimate`, qui répond au message `PRICING.estimate`, reçoit une `EstimateRequest` et renvoie le prix calculé par le service.

```hint
`@MessagePattern(PRICING.estimate)` au-dessus de `estimate(@Payload() data: EstimateRequest): PriceEstimate`, qui renvoie `this.pricingService.estimate(data.distanceKm)`. `MessagePattern` et `Payload` viennent de `@nestjs/microservices`.
```

````solution
```ts
import { Controller } from '@nestjs/common';
import { MessagePattern, Payload } from '@nestjs/microservices';
import { PRICING, type EstimateRequest, type PriceEstimate } from '@hopla/contracts';
import { PricingService } from './pricing.service.js';

@Controller()
export class PricingController {
  constructor(private readonly pricingService: PricingService) {}

  @MessagePattern(PRICING.estimate)
  estimate(@Payload() data: EstimateRequest): PriceEstimate {
    return this.pricingService.estimate(data.distanceKm);
  }
}
```
````

Le module `pricing.module.ts` déclare déjà le contrôleur et le service : rien à y changer. Dans un nouveau terminal, lancez `pricing` en mode surveillance, qui recompile et redémarre le service à chaque fichier enregistré :

```exec
label: "pricing (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start pricing --watch
```

Le terminal finit par `Nest microservice successfully started`. Une erreur de compilation s'affiche ici aussi : c'est ce terminal qu'il faut lire quand un contrôle échoue.

### Voir passer un message

Que circule-t-il sur la connexion TCP ? Pour le voir, on écrit un petit client sans Nest, avec le module `net` de Node. C'est un outil du lab : le bloc suivant le crée dans `tools/tcp.mjs`.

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

`cat > fichier <<'EOF'` écrit dans le fichier tout le texte qui suit, jusqu'à la ligne `EOF`. Le script envoie un objet JSON : le nom du message (`pattern`), ses données (`data`) et un identifiant (`id`), qui permet de retrouver la réponse quand plusieurs messages se croisent. Devant, la longueur du JSON et un `#` : TCP transporte un flot d'octets, sans notion de message, et c'est ce préfixe qui dit au destinataire où le message se termine.

Demandez le prix d'une course de 8 km :

```exec
cd ~/byte-layers/microservices/hopla && node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":8}'
```

Le script affiche ce qui part et ce qui revient :

```
envoyé : 63#{"pattern":"pricing.estimate","data":{"distanceKm":8},"id":"1"}
reçu   : 91#{"response":{"distanceKm":8,"priceCents":1210,"currency":"EUR"},"isDisposed":true,"id":"1"}
```

La réponse porte le même `id`, et `isDisposed: true` : c'est la dernière réponse à ce message. Essayez maintenant une distance négative, puis un nom de message mal orthographié :

```exec
cd ~/byte-layers/microservices/hopla && node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":-2}' && node tools/tcp.mjs 28712 pricing.estimat '{"distanceKm":8}'
```

Les deux réponses, sans la ligne « envoyé » :

```
reçu   : 100#{"err":{"status":400,"message":"distanceKm doit être un nombre positif"},"isDisposed":true,"id":"1"}
reçu   : 103#{"id":"1","status":"error","err":"There is no matching message handler defined in the remote service."}
```

La `RpcException` revient dans `err`. Le nom mal orthographié ne trouve aucun destinataire : c'est pour éviter cette faute que les noms vivent dans le contrat.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
R=$(node tools/tcp.mjs 28712 pricing.estimate '{"distanceKm":8}' 2>&1)
echo "$R" | grep -q '"priceCents":1210' && { echo "pricing répond au message pricing.estimate."; exit 0; }
echo "$R" | grep -q 'ECONNREFUSED' && { echo "pricing ne tourne pas : lisez son terminal."; exit 1; }
echo "$R" | grep -q 'no matching message handler' && { echo "pricing ne connaît pas le message pricing.estimate : vérifiez @MessagePattern."; exit 1; }
echo "Réponse inattendue : $R"; exit 1
```

📖 [Les microservices Nest : transport et messages](https://docs.nestjs.com/microservices/basics).

## 00.4 - rides appelle pricing

`rides` reçoit les demandes de course. Avant de créer une course, il demande son prix à `pricing` : à son tour, il devient **client** d'un autre service.

### Démarrer en microservice

🚧 **À écrire** : `apps/rides/src/main.ts`, sur le modèle de celui de `pricing`, avec `RidesModule`, les variables `RIDES_HOST` et `RIDES_PORT`, et le port `PORTS.rides`.

```hint
Copiez le `main.ts` de `pricing` et remplacez `Pricing`/`PRICING`/`pricing` par `Rides`/`RIDES`/`rides`.
```

````solution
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
````

### Déclarer un client vers pricing

Un client se déclare dans le module, avec `ClientsModule.register` : un nom, qui sert ensuite à l'injecter, un transport et l'adresse du service.

🚧 **À écrire** : dans `apps/rides/src/rides.module.ts`, remplacez `imports: []` par ce bloc, et complétez les `TODO`. `ClientsModule` et `Transport` viennent de `@nestjs/microservices`, `PORTS` du contrat.

```ts
imports: [
  ClientsModule.register([
    {
      name: 'PRICING_CLIENT',
      transport: /* TODO */,
      options: {
        host: process.env.PRICING_HOST ?? '127.0.0.1',
        port: /* TODO */,
      },
    },
  ]),
],
```

Le client vise la même adresse que celle où `pricing` écoute.

```hint
Les mêmes valeurs que dans le `main.ts` de `pricing` : c'est la même adresse, vue de l'autre côté.
```

````solution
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

### Appeler pricing

L'appel tient en une expression ; chaque morceau a un rôle.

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
| `this.pricing.send(nom, données)` | envoie le message et renvoie un `Observable` de la réponse ; les deux types disent ce qu'on reçoit et ce qu'on envoie |
| `timeout(2000)` | échoue si rien n'arrive en 2 secondes, au lieu d'attendre sans fin |
| `catchError(…)` | intercepte l'échec : délai dépassé, service injoignable, ou `RpcException` de `pricing` |
| `throwError(() => new RpcException(…))` | relance l'échec comme une erreur de microservice, qui repartira vers la gateway |
| `lastValueFrom(…)` | transforme l'`Observable` en promesse, qu'on attend avec `await` |

`lastValueFrom`, `timeout`, `catchError` et `throwError` viennent de `rxjs` ; `ClientProxy` et `RpcException` de `@nestjs/microservices` ; `Inject` de `@nestjs/common`.

`pricingFailure` traduit l'échec en `{ status, message }`. Elle est fournie : copiez-la tout en bas de `rides.service.ts`, hors de la classe.

```ts
function pricingFailure(err: unknown) {
  const e = err as { name?: string; code?: string; status?: number; message?: string };
  if (typeof e.status === 'number') return { status: e.status, message: e.message };
  if (e.name === 'TimeoutError') return { status: 504, message: 'pricing ne répond pas à temps' };
  return { status: 503, message: `pricing est injoignable (${e.code ?? e.message})` };
}
```

🚧 **À écrire** : le reste de `apps/rides/src/rides.service.ts`, à la place de `getHello`.

1. Les courses vivent en mémoire, dans une `Map<string, Ride>`.
2. Le constructeur injecte le client avec `@Inject('PRICING_CLIENT') private readonly pricing: ClientProxy`.
3. `async request(data: RideRequest): Promise<Ride>` demande le prix (l'expression ci-dessus), crée la course avec `id: randomUUID()` (de `node:crypto`), `status: 'requested'`, le prix reçu et la date (`new Date().toISOString()`), la range dans la `Map` et la renvoie.
4. `findOne(id: string): Ride` renvoie la course, ou lève une `RpcException` avec `{ status: 404, message: 'Course <id> inconnue' }`.

```hint
`private readonly rides = new Map<string, Ride>();` en haut de la classe ; dans `request`, `this.rides.set(ride.id, ride)` ; dans `findOne`, `this.rides.get(id)`, qui vaut `undefined` si la course n'existe pas.
```

````solution
```ts
import { randomUUID } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import { type ClientProxy, RpcException } from '@nestjs/microservices';
import { catchError, lastValueFrom, throwError, timeout } from 'rxjs';
import { PRICING, type EstimateRequest, type PriceEstimate, type Ride, type RideRequest } from '@hopla/contracts';

@Injectable()
export class RidesService {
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

  findOne(id: string): Ride {
    const ride = this.rides.get(id);
    if (!ride) throw new RpcException({ status: 404, message: `Course ${id} inconnue` });
    return ride;
  }
}

function pricingFailure(err: unknown) {
  const e = err as { name?: string; code?: string; status?: number; message?: string };
  if (typeof e.status === 'number') return { status: e.status, message: e.message };
  if (e.name === 'TimeoutError') return { status: 504, message: 'pricing ne répond pas à temps' };
  return { status: 503, message: `pricing est injoignable (${e.code ?? e.message})` };
}
```
````

> ⚖️ **Un délai écrit en dur, et un seul.** Les 2 secondes restent lisibles dans le code ; en vrai, elles se règlent par configuration. Et seul `rides` a un délai : si `rides` ne répondait plus, la gateway attendrait sans fin. En production, chaque maillon a le sien, plus court que celui de son appelant.

### Répondre aux messages de la gateway

🚧 **À écrire** : `apps/rides/src/rides.controller.ts`, avec deux méthodes : `request`, qui répond à `RIDES.request` avec une `RideRequest`, et `findOne`, qui répond à `RIDES.findOne` avec un identifiant (`string`). Toutes deux délèguent au service.

```hint
Comme dans `pricing` : `@MessagePattern(RIDES.request)` au-dessus de `request(@Payload() data: RideRequest)`, et `@MessagePattern(RIDES.findOne)` au-dessus de `findOne(@Payload() id: string)`.
```

````solution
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

Dans un nouveau terminal, lancez `rides` :

```exec
label: "rides (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start rides --watch
```

Puis envoyez-lui une demande de course, avec l'outil de la section précédente :

```exec
cd ~/byte-layers/microservices/hopla && node tools/tcp.mjs 28711 rides.request '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

La course revient avec son prix : `rides` a lui-même envoyé un message à `pricing` avant de répondre.

```
reçu   : 243#{"response":{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8,"id":"ae721e3f-a0b2-4670-8610-d05f6d90c1b5","status":"requested","priceCents":1210,"requestedAt":"2026-11-26T23:02:37.146Z"},"isDisposed":true,"id":"1"}
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
R=$(node tools/tcp.mjs 28711 rides.request '{"riderId":"r-check","pickup":"A","dropoff":"B","distanceKm":8}' 2>&1)
echo "$R" | grep -q '"priceCents":1210' && { echo "rides crée la course avec le prix de pricing."; exit 0; }
echo "$R" | grep -q 'ECONNREFUSED' && { echo "rides ne tourne pas : lisez son terminal."; exit 1; }
echo "$R" | grep -q 'injoignable' && { echo "rides ne joint pas pricing : vérifiez que pricing tourne, et le port du client."; exit 1; }
echo "Réponse inattendue : $R"; exit 1
```

📖 [Le client d'un microservice : `ClientsModule` et `send`](https://docs.nestjs.com/microservices/basics#client) · [`timeout`](https://rxjs.dev/api/operators/timeout) et [`catchError`](https://rxjs.dev/api/operators/catchError).

## 00.5 - La gateway, seule porte HTTP

La gateway est une application HTTP classique : elle reçoit les requêtes des clients et les transmet à `rides` en messages. C'est le seul service ouvert aux clients.

On génère son contrôleur avec la CLI, qui l'ajoute aussi au module :

```exec
cd ~/byte-layers/microservices/hopla && npx nest g controller rides --project gateway --flat --no-spec
```

`--project gateway` choisit l'application, `--flat` crée le fichier sans sous-dossier, et `--no-spec` sans test.

> 💡 **Remarque.** Notre « gateway » n'est qu'une porte d'entrée écrite avec Nest. Une vraie **passerelle d'API**, avec clés et quotas par client, arrive à l'étape 03 avec Kong.

🚧 **À écrire**, en quatre fichiers de `apps/gateway/src` :

1. `app.module.ts` : retirez `AppController`, `AppService` et leurs imports, et déclarez un client `'RIDES_CLIENT'` vers `rides`, sur le modèle du client de la section 00.4.
2. `to-http-error.ts` : créez-le avec le code ci-dessous, fourni.
3. `rides.controller.ts` : injectez le client, puis écrivez `POST /rides`, qui envoie le corps de la requête en message `RIDES.request`, et `GET /rides/:id`, qui envoie l'identifiant en message `RIDES.findOne`. Chaque méthode renvoie l'`Observable` de `send`, passé dans `.pipe(toHttpError())` : Nest attend la réponse et la renvoie au client.
4. `main.ts` : la gateway écoute sur `PORTS.gateway`, et seulement sur `127.0.0.1` : `app.listen(port, host)`, avec les variables `GATEWAY_PORT` et `GATEWAY_HOST`.

`toHttpError` traduit l'erreur d'un service en réponse HTTP : son statut quand il en a un, sinon 502, « mauvaise passerelle », quand `rides` est injoignable.

```ts
import { HttpException } from '@nestjs/common';
import { type Observable, catchError, throwError } from 'rxjs';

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

Pour le contrôleur, un indice puis la solution des trois autres fichiers :

```hint
Dans le contrôleur, `@Post()` et `@Body() body: RideRequest`, puis `@Get(':id')` et `@Param('id') id: string`. L'appel s'écrit `this.rides.send<Ride, RideRequest>(RIDES.request, body).pipe(toHttpError())`.
```

````solution
`app.module.ts` :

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

`rides.controller.ts` :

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

`main.ts` :

```ts
import { NestFactory } from '@nestjs/core';
import { PORTS } from '@hopla/contracts';
import { AppModule } from './app.module.js';

const app = await NestFactory.create(AppModule);
await app.listen(Number(process.env.GATEWAY_PORT ?? PORTS.gateway), process.env.GATEWAY_HOST ?? '127.0.0.1');
```
````

Dans un nouveau terminal, lancez la gateway :

```exec
label: "gateway (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start gateway --watch
```

Demandez une course, cette fois en HTTP, comme le ferait l'application mobile. `-w` ajoute le code HTTP à la fin de la réponse :

```exec
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

La gateway répond 201, « créé », avec la course et son prix :

```
{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8,"id":"15d6ce12-7d2b-4ea8-b412-05981cd17680","status":"requested","priceCents":1210,"requestedAt":"2026-11-26T23:03:20.464Z"} 201
```

Le bloc suivant crée une course, garde son identifiant, relit la course, puis demande une course qui n'existe pas :

```exec
ID=$(curl -s -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id') && curl -s -w ' %{http_code}\n' http://127.0.0.1:28700/rides/$ID && curl -s -w ' %{http_code}\n' http://127.0.0.1:28700/rides/abc
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `ID=$(…)` | range dans la variable `ID` ce qu'affiche la commande entre parenthèses |
> | `curl -s -X POST … \| node -pe '…'` | crée la course ; le `\|` passe sa réponse JSON à Node, qui en affiche le champ `id` |
> | `curl … /rides/$ID` | relit la course par son identifiant |
> | `curl … /rides/abc` | demande une course qui n'existe pas |

La dernière répond `{"statusCode":404,"message":"Course abc inconnue"} 404` : l'erreur levée dans `rides` a traversé le réseau jusqu'au client, avec son statut. Les courses vivent en mémoire de `rides` : à chaque redémarrage du service, elles disparaissent.

Suivez maintenant une erreur sur tout le trajet : demandez une course sans distance.

```exec
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau"}'
```

La gateway et `rides` laissent passer la demande ; c'est `pricing` qui la refuse, et son erreur remonte jusqu'au client :

```
{"statusCode":400,"message":"distanceKm doit être un nombre positif"} 400
```

> ⚖️ **Pas de validation à l'entrée.** Une demande invalide traverse deux services avant d'être refusée. En vrai, la gateway la vérifie dès l'arrivée, avec un DTO et le `ValidationPipe` de Nest.

```verify
R=$(curl -s -m 5 -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-check","pickup":"A","dropoff":"B","distanceKm":8}')
echo "$R" | grep -q '"priceCents":1210' && { echo "La gateway crée une course à 12,10 €."; exit 0; }
[ -z "$R" ] && { echo "La gateway ne répond pas sur le port 28700 : lisez son terminal."; exit 1; }
echo "Réponse inattendue de la gateway : $R"; exit 1
```

📖 [Les contrôleurs HTTP de Nest](https://docs.nestjs.com/controllers).

## 00.6 - 🧪 pricing tombe

Une demande de course traverse trois services, et chacun attend la réponse du suivant : c'est un **appel synchrone**.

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

Arrêtez `pricing` avec Ctrl+C dans son terminal, puis redemandez une course :

```exec
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

La réponse arrive tout de suite, en erreur :

```
{"statusCode":503,"message":"pricing est injoignable (ECONNREFUSED)"} 503
```

`rides` et la gateway tournent, et pourtant on ne peut plus commander : dans une chaîne d'appels synchrones, **la disponibilité de l'ensemble dépend de chaque maillon**. Le message est au moins clair, grâce au `catchError` de `rides`.

Relancez `pricing` dans son terminal avec le bloc « pricing (laisser tourner) » de la section 00.3 : `rides` se reconnecte tout seul au message suivant.

## 00.7 - 🧪 pricing ralentit

Un service **lent** est plus traître qu'un service arrêté : on ne sait pas s'il va répondre, et sans limite l'appelant l'attend aussi longtemps qu'il le faut. Pour l'observer, on ralentit `pricing` à volonté.

🚧 **À écrire** : dans le contrôleur de `pricing`, faites attendre `estimate` pendant `PRICING_DELAY_MS` millisecondes (0 si la variable n'existe pas) avant de calculer le prix. La méthode devient `async`.

```hint
`import { setTimeout as sleep } from 'node:timers/promises';` donne une attente qu'on peut `await` : `await sleep(Number(process.env.PRICING_DELAY_MS ?? 0));`. Le type de retour devient `Promise<PriceEstimate>`.
```

````solution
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

Arrêtez `pricing` (Ctrl+C), puis relancez-le avec 3 secondes de retard :

```exec
label: "pricing lent (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && PRICING_DELAY_MS=3000 npx nest start pricing --watch
```

Redemandez une course ; `%{time_total}` affiche en plus la durée de la requête :

```exec
curl -s -w ' %{http_code} en %{time_total} s\n' -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}'
```

Cette fois, la réponse se fait attendre :

```
{"statusCode":504,"message":"pricing ne répond pas à temps"} 504 en 2.008 s
```

La réponse arrive au bout de 2 secondes, et non de 3 : `rides` a cessé d'attendre. Le `timeout` protège `rides`, mais la course n'aboutit pas. L'étape 01 évite de faire attendre le client pour ce qui peut se faire plus tard, avec une file de messages.

> 💡 **Remarque.** Deux autres protections reviennent souvent : le **retry avec backoff**, qui réessaie en attendant un peu plus à chaque fois, et le **circuit breaker**, ou disjoncteur, qui cesse un moment d'appeler un service en échec. Le bit [« Synchrone ou asynchrone »](https://byte-layers.com/fr/bits/sync-async-communication) les montre en simulation.

Pour finir, arrêtez `pricing` et relancez-le sans retard, avec le bloc « pricing (laisser tourner) » de la section 00.3.

```verify
R=$(curl -s -m 5 -X POST http://127.0.0.1:28700/rides -H 'Content-Type: application/json' -d '{"riderId":"r-check","pickup":"A","dropoff":"B","distanceKm":8}')
echo "$R" | grep -q '"priceCents":1210' || { echo "La demande échoue encore ($R) : relancez pricing sans PRICING_DELAY_MS."; exit 1; }
grep -q 'PRICING_DELAY_MS' ~/byte-layers/microservices/hopla/apps/pricing/src/pricing.controller.ts || { echo "Le contrôleur de pricing ne lit pas PRICING_DELAY_MS."; exit 1; }
echo "pricing répond de nouveau sans retard."
```

## 00.8 - Committer l'étape

Enregistrez votre travail dans Git, pour pouvoir y revenir. Les options `-c user.name=… -c user.email=…` donnent un auteur au commit pour cette seule commande, au cas où Git ne serait pas encore configuré sur votre machine ; elles ne changent pas votre configuration.

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 00 : trois services en TCP"
```

Les trois services peuvent rester lancés, ou s'arrêter avec Ctrl+C ; l'étape suivante dira lesquels relancer.

## Récap

- Un **monorepo Nest** réunit plusieurs applications et des bibliothèques partagées : `nest g app`, `nest g lib`, `nest start <app> --watch`.
- Un **microservice Nest** démarre avec `createMicroservice` et un transport (ici TCP), et répond à un nom de message avec `@MessagePattern`.
- Un service en appelle un autre avec un `ClientProxy`, déclaré par `ClientsModule.register` et injecté par son nom ; `send` attend une réponse.
- Sur le réseau, un message est un JSON (nom, données, identifiant) précédé de sa longueur ; une `RpcException` revient dans la réponse.
- Dans une chaîne d'appels synchrones, la panne ou la lenteur d'un service bloque toute la demande ; un `timeout` borne l'attente sans régler le fond.

L'étape suivante, à venir, fait passer une partie du travail par une file de messages avec RabbitMQ.
