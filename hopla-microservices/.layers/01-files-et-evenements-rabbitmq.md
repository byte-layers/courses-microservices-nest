---
title: "01 - Ne plus faire attendre le client : files et événements avec RabbitMQ"
description: "Faire passer la facture d'une course par une file RabbitMQ : le client n'attend plus, plusieurs exemplaires d'un service se partagent le travail, un message non acquitté revient. Puis publier un événement « course terminée » que plusieurs services reçoivent, chacun dans sa file, et voir ce que manque un abonné qui arrive tard."
---

Quand un chauffeur termine une course, Hopla doit faire deux choses : **générer la facture**, ce qui prend du temps (2 secondes, simulées ici), et **prévenir le passager** par SMS. Le chauffeur, lui, ne doit pas attendre la facture pour être libre. On confie donc ce travail à un **courtier de messages**, RabbitMQ : `rides` y dépose un message et répond tout de suite ; le service qui fait le travail le prend quand il peut.

```mermaid
flowchart LR
  G[gateway] -- "POST /rides/:id/complete" --> R[rides]
  R -- "dépose un message" --> Q[(file RabbitMQ)]
  Q -- "le prend quand il peut" --> I[invoicing]
```

Vous partez de votre projet de fin d'étape 00. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 00` (voir l'introduction du lab). Les services de l'étape 00 doivent tourner : `pricing`, `rides` et `gateway`, chacun dans son terminal.

## 01.1 - Lancer RabbitMQ

On va lancer RabbitMQ dans un conteneur Docker. Ce contrôle vérifie d'abord que Docker répond :

```verify
docker info >/dev/null 2>&1 || { echo "Docker ne répond pas : lancez Docker Desktop (ou le service docker), puis réessayez."; exit 1; }
echo "Docker est prêt."
```

Le bloc suivant écrit un fichier `compose.yaml` à la racine du projet et démarre RabbitMQ :

```exec
cd ~/byte-layers/microservices/hopla && cat > compose.yaml <<'EOF'
name: hopla

services:
  rabbitmq:
    image: rabbitmq:4.4-management
    hostname: rabbitmq
    environment:
      RABBITMQ_DEFAULT_USER: hopla
      RABBITMQ_DEFAULT_PASS: hopla
    ports:
      - "127.0.0.1:28720:5672"
      - "127.0.0.1:28721:15672"
    volumes:
      - rabbitmq-data:/var/lib/rabbitmq

volumes:
  rabbitmq-data:
EOF
docker compose up -d
```

Ce que dit le fichier :

| Clé | Rôle |
|---|---|
| `image: rabbitmq:4.4-management` | RabbitMQ 4.4, avec son interface web d'administration |
| `hostname: rabbitmq` | un nom de machine fixe : RabbitMQ range ses données sous ce nom, qui doit rester le même d'un démarrage à l'autre |
| `RABBITMQ_DEFAULT_USER`, `RABBITMQ_DEFAULT_PASS` | le compte `hopla` ; le compte `guest` par défaut ne marche que depuis l'intérieur du conteneur |
| `127.0.0.1:28720:5672` | le port AMQP, le protocole des messages, ouvert à votre machine seulement |
| `127.0.0.1:28721:15672` | l'interface web |
| `rabbitmq-data` | un volume : les files, durables, survivent à un redémarrage du conteneur ; leurs messages seulement s'ils sont publiés **persistants**, ce que le client de Nest ne fait pas par défaut (option `persistent: true`) |

Le transport RabbitMQ de Nest s'appuie sur deux bibliothèques AMQP, à installer :

```exec
cd ~/byte-layers/microservices/hopla && npm install amqplib amqp-connection-manager
```

Ouvrez l'interface web, [http://127.0.0.1:28721](http://127.0.0.1:28721), en utilisant les identifiants `hopla` / `hopla`. L'onglet **Queues and Streams** est vide : aucune file pour l'instant.

```gallery
- src: assets/01-rabbitmq-login.png
  caption: L'écran de connexion de l'interface web
- src: assets/01-rabbitmq-overview.png
  caption: "L'accueil, la vue Overview : le résumé du serveur"
- src: assets/01-rabbitmq-queues-empty.png
  caption: "L'onglet Queues and Streams : aucune file pour l'instant"
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
# -u rabbitmq : lancé en root avant le serveur, l'outil créerait un cookie Erlang que RabbitMQ ne pourrait plus lire
docker compose exec -T -u rabbitmq rabbitmq rabbitmq-diagnostics -q ping >/dev/null 2>&1 || { echo "RabbitMQ ne répond pas encore : attendez quelques secondes, ou lisez docker compose logs rabbitmq."; exit 1; }
grep -q '"amqplib"' package.json || { echo "amqplib n'est pas installé."; exit 1; }
echo "RabbitMQ tourne."
```

📖 [L'image Docker officielle de RabbitMQ](https://hub.docker.com/_/rabbitmq).

## 01.2 - invoicing lit une file

Le service `invoicing` génère les factures. Il ne reçoit rien en TCP : il **consomme** une file RabbitMQ.

Créez l'application, et retirez ses exemples de tests :

```exec
cd ~/byte-layers/microservices/hopla && npx nest g app invoicing && rm apps/invoicing/src/*.spec.ts && rm -r apps/invoicing/test
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `npx nest g app invoicing` | la CLI de Nest ajoute une application au monorepo : le dossier `apps/invoicing` (un `main.ts`, un module, un contrôleur, un service) et son entrée dans `nest-cli.json`, pour que `nest start invoicing` sache la lancer |
> | `rm apps/invoicing/src/*.spec.ts` | supprime le test d'exemple du contrôleur, qui ne correspondra plus au code |
> | `rm -r apps/invoicing/test` | supprime le dossier de tests de bout en bout d'exemple |

🚧 **À écrire** : ajoutez au contrat, `libs/contracts/src/index.ts`, l'adresse de RabbitMQ, le nom de la file, le nom du message et la forme de ses données :

```ts
export const RABBITMQ = {
  url: 'amqp://hopla:hopla@127.0.0.1:28720',
  invoicingQueue: 'invoicing.commands',
} as const;

export const INVOICING = { generate: 'invoice.generate' } as const;

export interface GenerateInvoice {
  rideId: string;
  riderId: string;
  priceCents: number;
}
```

> ⚖️ **Un mot de passe dans le code.** L'adresse contient le compte `hopla`, pour rester simple en local. En vrai, elle vient de la variable `RABBITMQ_URL` (que le code lit déjà en priorité) ou d'un gestionnaire de secrets, jamais du dépôt.

`invoicing.commands` : ce message est une **commande**, un ordre adressé à un service précis (« génère la facture »).

### Démarrer sur une file

🚧 **À écrire** : remplacez le contenu de `apps/invoicing/src/main.ts` par ce squelette, et complétez les `TODO` d'après le rôle de chaque option.

```ts
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { RABBITMQ } from '@hopla/contracts';
import { InvoicingModule } from './invoicing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(InvoicingModule, {
  transport: /* TODO */,
  options: {
    urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url],
    queue: /* TODO */,
    noAck: /* TODO */,
    prefetchCount: /* TODO */,
  },
});
await app.listen();
```

| Option | Rôle |
|---|---|
| `transport` | le transport RabbitMQ de Nest (l'énumération `Transport`, comme `TCP` à l'étape 00) |
| `urls` | l'adresse du courtier |
| `queue` | la file à consommer, celle du contrat ; Nest la crée si elle n'existe pas |
| `noAck` | faut-il se passer de l'**acquittement** ? On veut que RabbitMQ garde le message tant que le service n'a pas dit « traité » |
| `prefetchCount` | combien de messages non acquittés le service peut avoir en main ; on veut un seul à la fois |

```hint
`Transport.RMQ`, `RABBITMQ.invoicingQueue`, `noAck: false` (on acquittera soi-même), `prefetchCount: 1`.
```

````solution
`apps/invoicing/src/main.ts` :

```ts
const app = await NestFactory.createMicroservice<MicroserviceOptions>(InvoicingModule, {
  transport: Transport.RMQ,
  options: {
    urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url],
    queue: RABBITMQ.invoicingQueue,
    noAck: false,
    prefetchCount: 1,
  },
});
```
````

### Traiter et acquitter

Le service simule la génération du PDF ; il est fourni. Remplacez le contenu de `apps/invoicing/src/invoicing.service.ts` par :

```ts
import { setTimeout as sleep } from 'node:timers/promises';
import { Injectable, Logger } from '@nestjs/common';

@Injectable()
export class InvoicingService {
  private readonly logger = new Logger('invoicing');

  async generate(rideId: string, priceCents: number, redelivered: boolean): Promise<void> {
    this.logger.log(`facture de la course ${rideId} : début${redelivered ? ' (message redistribué)' : ''}`);
    await sleep(2000); // la génération du PDF prend du temps
    this.logger.log(`facture de la course ${rideId} : prête, ${priceCents / 100} €`);
  }
}
```

Un message qui n'attend pas de réponse se reçoit avec `@EventPattern(nom)`, et non `@MessagePattern`. `@Ctx()` donne en plus le **contexte** RabbitMQ du message (`RmqContext`) : le canal et le message brut, qui servent à l'acquitter.

🚧 **À écrire** : dans `apps/invoicing/src/invoicing.controller.ts`, remplacez `getHello` par une méthode `generate` qui :

1. reçoit le message `INVOICING.generate`, ses données (`GenerateInvoice`) et son contexte ;
2. attend `this.invoicingService.generate(…)`, avec l'identifiant de la course, son prix, et `context.getMessage().fields.redelivered`, qui vaut `true` quand RabbitMQ envoie ce message une deuxième fois ;
3. **puis seulement** acquitte le message : `context.getChannelRef().ack(context.getMessage())`.

Écrivez le décorateur `@EventPattern<string>(INVOICING.generate)`, avec `<string>` : sans lui, Nest 12 attend une méthode sans second paramètre, et TypeScript refuse `@Ctx()`.

```hint
`Ctx`, `EventPattern`, `Payload` et le type `RmqContext` viennent de `@nestjs/microservices`. La signature : `async generate(@Payload() command: GenerateInvoice, @Ctx() context: RmqContext): Promise<void>`.
```

````solution
`apps/invoicing/src/invoicing.controller.ts` :

```ts
import { Controller } from '@nestjs/common';
import { Ctx, EventPattern, Payload, type RmqContext } from '@nestjs/microservices';
import { INVOICING, type GenerateInvoice } from '@hopla/contracts';
import { InvoicingService } from './invoicing.service.js';

@Controller()
export class InvoicingController {
  constructor(private readonly invoicingService: InvoicingService) {}

  @EventPattern<string>(INVOICING.generate)
  async generate(@Payload() command: GenerateInvoice, @Ctx() context: RmqContext): Promise<void> {
    await this.invoicingService.generate(command.rideId, command.priceCents, context.getMessage().fields.redelivered);
    context.getChannelRef().ack(context.getMessage());
  }
}
```
````

Dans un nouveau terminal, lancez `invoicing` :

```exec
label: "invoicing (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start invoicing --watch
```

Dans l'interface web, la file `invoicing.commands` est apparue dans **Queues and Streams**. Cliquez son nom : sa page montre, sous **Details**, un consommateur (*Consumers*).

```gallery
- src: assets/01-rabbitmq-queue-commands.png
  caption: "La page de la file invoicing.commands : un consommateur, aucun message"
```

La commande `rabbitmqctl`, dans le conteneur, donne la même information :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T rabbitmq rabbitmqctl -q list_queues name messages_ready messages_unacknowledged consumers
```

Elle répond par un tableau :

```
name	messages_ready	messages_unacknowledged	consumers
invoicing.commands	0	0	1
```

Les colonnes : le nom de la file, les messages **prêts** (en attente d'un consommateur), les messages **en cours** (envoyés, pas encore acquittés), et le nombre de consommateurs.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose exec -T rabbitmq rabbitmqctl -q list_queues name consumers 2>/dev/null | grep -Eq '^invoicing\.commands[[:space:]]+[1-9]' && { echo "invoicing consomme la file invoicing.commands."; exit 0; }
echo "Pas de consommateur sur invoicing.commands : lisez le terminal d'invoicing."; exit 1
```

📖 [Le transport RabbitMQ de Nest](https://docs.nestjs.com/microservices/rabbitmq) · [L'acquittement des messages](https://www.rabbitmq.com/docs/confirms).

## 01.3 - rides dépose la commande

`rides` reçoit une nouvelle demande : terminer une course. Il la marque terminée, dépose la commande de facture dans la file, et répond sans attendre la facture.

Jusqu'ici, `rides` appelait `pricing` avec `send`, qui attend une réponse. Pour déposer un message sans attendre, le client a une autre méthode :

| | `send(nom, données)` | `emit(nom, données)` |
|---|---|---|
| Reçu par | `@MessagePattern` | `@EventPattern` |
| Réponse | oui : l'appelant l'attend | non : l'appelant continue |
| Ici | `rides` demande le prix à `pricing` | `rides` commande la facture à `invoicing` |

🚧 **À écrire**, en cinq gestes :

1. **Contrat** (`libs/contracts/src/index.ts`) : ajoutez `complete: 'rides.complete'` à `RIDES`, et le statut `'completed'` à `Ride` : `status: 'requested' | 'completed'`.
2. **`rides.module.ts`** : déclarez un deuxième client, `'INVOICING_CLIENT'`, avec le transport RMQ, la même `urls` qu'`invoicing` et la file `RABBITMQ.invoicingQueue`.
3. **`rides.service.ts`** : injectez ce client (`invoicing`), et écrivez `complete(id: string): Ride`, qui retrouve la course avec `findOne`, passe son statut à `'completed'`, appelle `this.invoicing.emit<void, GenerateInvoice>(INVOICING.generate, { … })` avec l'identifiant, le passager et le prix, puis renvoie la course.
4. **`rides.controller.ts`** : une méthode `complete` qui répond à `RIDES.complete` avec un identifiant.
5. **Gateway, `rides.controller.ts`** : une route `POST /rides/:id/complete`, qui envoie l'identifiant en message `RIDES.complete`, comme `findOne`.

```hint
Le client se déclare comme celui de `pricing`, avec `options: { urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url], queue: RABBITMQ.invoicingQueue }`. Dans le service, le constructeur reçoit un second paramètre : `@Inject('INVOICING_CLIENT') private readonly invoicing: ClientProxy`. Dans la gateway, `@Post(':id/complete')`.
```

````solution
`libs/contracts/src/index.ts` :

```ts
export const RIDES = { request: 'rides.request', findOne: 'rides.find-one', complete: 'rides.complete' } as const;
// …
export interface Ride extends RideRequest {
  id: string;
  status: 'requested' | 'completed';
  priceCents: number;
  requestedAt: string;
}
```

`rides.module.ts`, dans le tableau de `ClientsModule.register`, après le client de `pricing` (et `RABBITMQ` dans l'import du contrat) :

```ts
{
  name: 'INVOICING_CLIENT',
  transport: Transport.RMQ,
  options: {
    urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url],
    queue: RABBITMQ.invoicingQueue,
  },
},
```

`rides.service.ts` (`INVOICING` et `GenerateInvoice` dans l'import du contrat) :

```ts
constructor(
  @Inject('PRICING_CLIENT') private readonly pricing: ClientProxy,
  @Inject('INVOICING_CLIENT') private readonly invoicing: ClientProxy,
) {}

complete(id: string): Ride {
  const ride = this.findOne(id);
  ride.status = 'completed';
  this.invoicing.emit<void, GenerateInvoice>(INVOICING.generate, {
    rideId: ride.id,
    riderId: ride.riderId,
    priceCents: ride.priceCents,
  });
  return ride;
}
```

`rides.controller.ts` :

```ts
@MessagePattern(RIDES.complete)
complete(@Payload() id: string): Ride {
  return this.ridesService.complete(id);
}
```

Gateway, `rides.controller.ts` :

```ts
@Post(':id/complete')
complete(@Param('id') id: string): Observable<Ride> {
  return this.rides.send<Ride, string>(RIDES.complete, id).pipe(toHttpError());
}
```
````

`rides` et la gateway, en mode surveillance, redémarrent seuls à chaque fichier enregistré : vérifiez dans leurs terminaux qu'ils compilent sans erreur.

Pour terminer des courses sans recopier d'identifiant, le bloc suivant crée un petit script du lab, `tools/complete-rides.sh` : il crée une course, la termine aussitôt, et recommence autant de fois qu'on le lui demande.

```exec
cd ~/byte-layers/microservices/hopla && cat > tools/complete-rides.sh <<'EOF'
#!/bin/sh
# Crée puis termine N courses par la gateway (une par défaut), et affiche le temps de chaque fin de course.
# Usage : sh tools/complete-rides.sh [N]
GATEWAY=http://127.0.0.1:28700
for i in $(seq 1 "${1:-1}"); do
  ID=$(curl -s -X POST "$GATEWAY/rides" -H 'Content-Type: application/json' \
    -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}' \
    | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
  curl -s -o /dev/null -w "course $ID terminée : %{http_code} en %{time_total} s\n" -X POST "$GATEWAY/rides/$ID/complete"
done
EOF
```

Terminez une course, avec le script :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh
```

La fin de course répond en quelques millisecondes :

```
course b02a1132-e0e5-4626-ae8e-0b19fdf02e92 terminée : 201 en 0.006781 s
```

La facture, elle, se fait à côté, dans le terminal d'`invoicing`, 2 secondes plus tard :

```
[Nest] 77069  - 11/27/2026, 12:22:40 AM     LOG [invoicing] facture de la course b02a1132-… : début
[Nest] 77069  - 11/27/2026, 12:22:42 AM     LOG [invoicing] facture de la course b02a1132-… : prête, 12.1 €
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
R=$(sh tools/complete-rides.sh 2>&1)
echo "$R" | grep -q ': 201 en' || { echo "La fin de course échoue : $R. Lisez les terminaux de rides et de la gateway."; exit 1; }
echo "$R" | grep -Eq ': 201 en 0\.[0-4]' || { echo "La fin de course répond, mais lentement ($R) : rides attend-il la facture ?"; exit 1; }
echo "La fin de course répond tout de suite ; la facture se fait à côté."
```

## 01.4 - 🧪 Consommateurs concurrents : deux exemplaires sur la même file

Un `invoicing` produit une facture toutes les 2 secondes. Aux heures de pointe, il en faut plus. Avec une file, il suffit de lancer un **deuxième exemplaire** du même service, sans rien changer à `rides`.

Le mode surveillance a déjà compilé `invoicing` dans `dist/apps/invoicing`. Dans un nouveau terminal, lancez un deuxième exemplaire depuis ce code compilé ; on évite un second `nest start --watch`, qui recompilerait dans le même dossier :

```exec
label: "invoicing, exemplaire 2 (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && node dist/apps/invoicing/main.js
```

Terminez maintenant quatre courses d'un coup, pour donner du travail aux deux exemplaires :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh 4
```

Regardez les deux terminaux d'`invoicing` : chacun a reçu deux factures, et les quatre sont prêtes en 4 secondes au lieu de 8. Le numéro après `[Nest]` est celui du processus : il distingue les deux exemplaires.

```
[Nest] 77134  …  facture de la course 12516fa4-… : début      (exemplaire 1)
[Nest] 77136  …  facture de la course 3184627a-… : début      (exemplaire 2)
```

Plusieurs consommateurs sur la même file se **partagent** les messages : chaque message va à **un seul** d'entre eux. On parle de **consommateurs concurrents** (*competing consumers*), et la file ainsi partagée s'appelle une **file de travail** (*work queue*). Avec `prefetchCount: 1`, un exemplaire occupé ne reçoit rien de plus : le travail va à celui qui est libre.

La page de la file `invoicing.commands` le montre pendant une rafale plus longue (par exemple `sh tools/complete-rides.sh 8`) : deux consommateurs, des messages qui attendent (*Ready*), et **deux** messages en cours (*Unacked*), un par exemplaire.

```gallery
- src: assets/01-rabbitmq-work-queue.png
  caption: "Pendant une rafale : 2 consommateurs, des messages prêts (Ready), 2 en cours (Unacked)"
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose exec -T rabbitmq rabbitmqctl -q list_queues name consumers 2>/dev/null | grep -Eq '^invoicing\.commands[[:space:]]+([2-9]|[1-9][0-9])' && { echo "Deux consommateurs se partagent invoicing.commands."; exit 0; }
echo "Il n'y a pas deux consommateurs sur invoicing.commands : lancez le deuxième exemplaire."; exit 1
```

## 01.5 - 🧪 Acquittement : la file attend, le message revient

Que devient une commande quand aucun `invoicing` ne tourne ? Arrêtez les **deux** exemplaires (Ctrl+C dans chaque terminal), puis terminez trois courses :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh 3 && docker compose exec -T rabbitmq rabbitmqctl -q list_queues name messages_ready messages_unacknowledged consumers
```

Les fins de course répondent toujours 201 : `rides` ne dépend plus d'`invoicing`. Les trois commandes attendent dans la file :

```
name	messages_ready	messages_unacknowledged	consumers
invoicing.commands	3	0	0
```

Relancez maintenant un exemplaire, avec le bloc « invoicing, exemplaire 2 » de la section 01.4. **Dès que la première ligne `début` s'affiche, arrêtez-le** avec Ctrl+C, avant la ligne `prête`. Le message était envoyé, mais pas acquitté. Si vous l'avez manqué, terminez une autre course et recommencez. Relancez-le une dernière fois : la première facture recommence.

```
facture de la course 856a6b0e-… : début (message redistribué)
facture de la course 856a6b0e-… : prête, 12.1 €
facture de la course 3e85abd7-… : début
```

RabbitMQ a vu la connexion se fermer sans acquittement : il a remis le message dans la file, et l'a redonné avec le drapeau `redelivered`. Si `invoicing` acquittait **avant** de travailler, ou avec `noAck: true`, cette facture serait perdue. L'inverse a un prix : un message peut être traité **deux fois** (le travail était peut-être fini juste avant l'arrêt). Un consommateur doit donc supporter de revoir un message : on dit qu'il doit être **idempotent**.

> 💡 **Remarque.** Un message qui échoue à chaque fois reviendrait sans fin. En vrai, on le rejette (`nack`) après quelques essais, et RabbitMQ l'envoie dans une **file des messages morts** (*dead letter queue*), que l'équipe examine à part.

Une fois les trois factures prêtes, **arrêtez l'exemplaire 2** (Ctrl+C) : lancé depuis le code compilé, il garderait l'ancien code quand la section suivante changera `invoicing`. Relancez ensuite `invoicing` avec son bloc de la section 01.2.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose exec -T rabbitmq rabbitmqctl -q list_queues name messages_ready consumers 2>/dev/null | grep -Eq '^invoicing\.commands[[:space:]]+0[[:space:]]+[1-9]' && { echo "La file est vide et invoicing tourne."; exit 0; }
echo "La file n'est pas vide, ou invoicing ne tourne pas : relancez-le et attendez la fin des factures."; exit 1
```

## 01.6 - Prévenir plusieurs services : un événement et un exchange fanout

Nouveau besoin : à la fin d'une course, le service `notifications` envoie un SMS au passager. Demain, un service d'analyse voudra le savoir aussi. Si `rides` envoie une commande à chacun, il doit connaître tous les services intéressés, et changer à chaque nouveau venu.

On renverse le sens. `rides` publie **une fois** un **événement**, un fait (« la course est terminée »), sans savoir qui l'écoute. RabbitMQ le dépose dans un **exchange** de type **fanout**, qui en met une copie dans **chaque file liée** à lui. Chaque service intéressé a sa propre file. C'est le modèle **publication / abonnement** (*publish/subscribe*, ou *pub/sub*) :

```mermaid
flowchart LR
  R[rides] -- "ride.completed" --> X{{exchange fanout<br>hopla.ride-events}}
  X --> QI[(invoicing.ride-events)]
  X --> QN[(notifications.ride-events)]
  QI --> I1[invoicing 1]
  QI --> I2[invoicing 2]
  QN --> N[notifications]
```

| | Commande | Événement |
|---|---|---|
| Ce qu'il dit | un ordre : « génère la facture » | un fait : « la course est terminée » |
| Destinataires | un service précis | tous ceux que ça intéresse, inconnus de l'émetteur |
| Dans RabbitMQ | une file | un exchange, et une file par service abonné |

Sur le schéma, deux exemplaires d'`invoicing` partagent **leur** file, comme en 01.4 : l'exchange copie le message une fois par file, pas une fois par exemplaire. Pour le revoir, il suffira de relancer l'exemplaire 2, une fois le nouveau code compilé.

🚧 **À écrire** : dans le contrat, remplacez `RABBITMQ`, `INVOICING` et `GenerateInvoice` par :

```ts
export const RABBITMQ = {
  url: 'amqp://hopla:hopla@127.0.0.1:28720',
  rideEvents: 'hopla.ride-events',
  invoicingQueue: 'invoicing.ride-events',
  notificationsQueue: 'notifications.ride-events',
} as const;

export const EVENTS = { rideCompleted: 'ride.completed' } as const;

export interface RideCompleted {
  rideId: string;
  riderId: string;
  priceCents: number;
  completedAt: string;
}
```

Le compilateur signale alors tout ce qui utilisait l'ancienne commande : les terminaux de `rides` et d'`invoicing` affichent les erreurs, qui disparaissent au fil des gestes suivants. Avec Nest, publier dans un exchange fanout ou y lier sa file, ce sont deux options de plus du transport RMQ : le nom de l'exchange et son type.

🚧 **À écrire** :

1. **`rides.module.ts`** : le client `'INVOICING_CLIENT'` devient `'EVENTS_CLIENT'` ; ses options ne donnent plus de file, mais l'exchange et son type.
2. **`rides.service.ts`** : le client injecté devient `events` ; `complete` publie `EVENTS.rideCompleted` avec un `RideCompleted` (date de fin : `new Date().toISOString()`).
3. **`invoicing`, `main.ts`** : ajoutez l'exchange et son type aux options ; la file reste `RABBITMQ.invoicingQueue`, qui vaut maintenant `invoicing.ride-events`. Nest crée l'exchange et y lie la file.
4. **`invoicing`, contrôleur (`invoicing.controller.ts`)** : la méthode reçoit `EVENTS.rideCompleted` et un `RideCompleted`.

```hint
Le client de `rides` : `options: { urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url], exchange: RABBITMQ.rideEvents, exchangeType: 'fanout' }`, sans `queue`. Le nom injecté change dans `@Inject('EVENTS_CLIENT')`. Gardez `@EventPattern<string>(…)` avec son `<string>`.
```

````solution
`rides.module.ts` :

```ts
{
  name: 'EVENTS_CLIENT',
  transport: Transport.RMQ,
  options: {
    urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url],
    exchange: RABBITMQ.rideEvents,
    exchangeType: 'fanout',
  },
},
```

`rides.service.ts` (`EVENTS` et `RideCompleted` dans l'import du contrat) :

```ts
constructor(
  @Inject('PRICING_CLIENT') private readonly pricing: ClientProxy,
  @Inject('EVENTS_CLIENT') private readonly events: ClientProxy,
) {}

complete(id: string): Ride {
  const ride = this.findOne(id);
  ride.status = 'completed';
  this.events.emit<void, RideCompleted>(EVENTS.rideCompleted, {
    rideId: ride.id,
    riderId: ride.riderId,
    priceCents: ride.priceCents,
    completedAt: new Date().toISOString(),
  });
  return ride;
}
```

`invoicing`, `main.ts` :

```ts
options: {
  urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url],
  exchange: RABBITMQ.rideEvents,
  exchangeType: 'fanout',
  queue: RABBITMQ.invoicingQueue,
  noAck: false,
  prefetchCount: 1,
},
```

`invoicing`, `invoicing.controller.ts` :

```ts
@EventPattern<string>(EVENTS.rideCompleted)
async generate(@Payload() event: RideCompleted, @Ctx() context: RmqContext): Promise<void> {
  await this.invoicingService.generate(event.rideId, event.priceCents, context.getMessage().fields.redelivered);
  context.getChannelRef().ack(context.getMessage());
}
```
````

L'ancienne file `invoicing.commands` ne sert plus. Supprimez-la :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T rabbitmq rabbitmqctl delete_queue invoicing.commands
```

### Le service notifications

Créez l'application. Elle n'a pas besoin de service : le bloc retire aussi celui que la CLI génère.

```exec
cd ~/byte-layers/microservices/hopla && npx nest g app notifications && rm apps/notifications/src/*.spec.ts apps/notifications/src/notifications.service.ts && rm -r apps/notifications/test
```

🚧 **À écrire**, dans `apps/notifications/src` ; ce service reprend ce que vous avez fait pour `invoicing`, il est donc moins guidé :

1. **`main.ts`** : comme celui d'`invoicing`, avec `NotificationsModule` et la file `RABBITMQ.notificationsQueue` ; sans `prefetchCount` : on le laisse par défaut, sans limite, car l'envoi d'un SMS est rapide.
2. **`notifications.module.ts`** : retirez `NotificationsService` du module et de ses imports.
3. **`notifications.controller.ts`** : une méthode `notify`, qui reçoit `EVENTS.rideCompleted`, écrit dans le journal `SMS à <passager> : merci d'avoir voyagé avec Hopla, <prix> €` (avec `new Logger('notifications')`, et le prix en euros : `priceCents / 100`), puis acquitte le message.

```hint
Le contrôleur n'injecte plus de service : retirez son constructeur. Il ressemble à celui d'`invoicing` : `@EventPattern<string>(EVENTS.rideCompleted)`, `@Payload()`, `@Ctx()`, puis `context.getChannelRef().ack(context.getMessage())`.
```

````solution
`notifications.controller.ts` :

```ts
import { Controller, Logger } from '@nestjs/common';
import { Ctx, EventPattern, Payload, type RmqContext } from '@nestjs/microservices';
import { EVENTS, type RideCompleted } from '@hopla/contracts';

@Controller()
export class NotificationsController {
  private readonly logger = new Logger('notifications');

  @EventPattern<string>(EVENTS.rideCompleted)
  notify(@Payload() event: RideCompleted, @Ctx() context: RmqContext): void {
    this.logger.log(`SMS à ${event.riderId} : merci d'avoir voyagé avec Hopla, ${event.priceCents / 100} €`);
    context.getChannelRef().ack(context.getMessage());
  }
}
```

`notifications.module.ts` :

```ts
import { Module } from '@nestjs/common';
import { NotificationsController } from './notifications.controller.js';

@Module({
  controllers: [NotificationsController],
})
export class NotificationsModule {}
```

`main.ts` : celui d'`invoicing`, avec `NotificationsModule` (importé de `./notifications.module.js`), `queue: RABBITMQ.notificationsQueue`, et sans `prefetchCount`.
````

**Ne lancez pas encore `notifications`** : la section suivante observe ce qui se passe à son arrivée. Le contrôle vérifie que tout compile, et que la file d'`invoicing` est liée à l'exchange :

```verify
cd ~/byte-layers/microservices/hopla || exit 1
for a in rides invoicing notifications; do npx nest build $a >/dev/null 2>&1 || { echo "$a ne compile pas : lancez npx nest build $a pour lire l'erreur."; exit 1; }; done
docker compose exec -T rabbitmq rabbitmqctl -q list_bindings source_name destination_name 2>/dev/null | grep -Eq '^hopla\.ride-events[[:space:]]+invoicing\.ride-events' || { echo "La file invoicing.ride-events n'est pas liée à l'exchange : invoicing a-t-il redémarré ?"; exit 1; }
echo "Tout compile, et invoicing écoute l'exchange hopla.ride-events."
```

Dans l'interface web, l'onglet **Exchanges** liste maintenant `hopla.ride-events`. Cliquez son nom, puis ouvrez la section **Bindings** : le type est `fanout`, et la file d'`invoicing` y est liée.

```gallery
- src: assets/01-rabbitmq-exchange.png
  caption: "L'exchange hopla.ride-events, de type fanout, et sa liaison vers invoicing.ride-events"
```

📖 [Les exchanges et leurs types (tutoriel « Publish/Subscribe »)](https://www.rabbitmq.com/tutorials/tutorial-three-javascript).

## 01.7 - 🧪 Un abonné qui arrive tard

`notifications` ne tourne pas encore. Terminez une course :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh
```

`invoicing` fait la facture. Lancez maintenant `notifications`, dans un nouveau terminal :

```exec
label: "notifications (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start notifications --watch
```

Il démarre, et n'envoie **aucun SMS** pour la course terminée avant lui. Sa file n'existait pas au moment de l'événement : l'exchange n'avait personne à qui le copier, et l'événement est perdu pour lui. Terminez une autre course :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh
```

Cette fois, les deux services réagissent, chacun dans son terminal :

```
LOG [invoicing] facture de la course 3e8d77bd-… : début
LOG [notifications] SMS à r-42 : merci d'avoir voyagé avec Hopla, 12.1 €
```

Une fois sa file créée, en revanche, `notifications` ne rate plus rien, même arrêté. Arrêtez-le (Ctrl+C), terminez deux courses, puis regardez les files, le temps qu'`invoicing` fasse ses deux factures :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh 2 && sleep 5 && docker compose exec -T rabbitmq rabbitmqctl -q list_queues name messages_ready consumers
```

La file de `notifications` a gardé les deux événements ; celle d'`invoicing` est vide, avec un consommateur :

```
name	messages_ready	consumers
notifications.ride-events	2	0
invoicing.ride-events	0	1
```

L'onglet **Queues and Streams** montre la même chose : deux messages prêts dans la file de `notifications`, aucun dans celle d'`invoicing`.

```gallery
- src: assets/01-rabbitmq-late-subscriber.png
  caption: "notifications arrêté : sa file garde les deux événements, celle d'invoicing est vide"
```

Relancez `notifications` avec son bloc : les deux SMS partent.

Une file garde ce qui arrive **après sa création**, jusqu'à l'acquittement, puis le **supprime**. Elle ne permet ni de relire un événement déjà traité, ni de donner à un nouveau venu l'historique d'avant son arrivée. C'est ce que fait un **journal**, avec Kafka, à l'étape 02.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
Q=$(docker compose exec -T rabbitmq rabbitmqctl -q list_queues name messages_ready consumers 2>/dev/null)
echo "$Q" | grep -Eq '^notifications\.ride-events[[:space:]]+0[[:space:]]+[1-9]' || { echo "notifications ne consomme pas sa file, ou des messages y attendent : relancez-le."; exit 1; }
echo "$Q" | grep -Eq '^invoicing\.ride-events[[:space:]]+[0-9]+[[:space:]]+[1-9]' || { echo "invoicing ne tourne pas : relancez-le."; exit 1; }
echo "invoicing et notifications reçoivent chacun les événements de fin de course."
```

## 01.8 - Committer l'étape

Enregistrez votre travail :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 01 : files et événements avec RabbitMQ"
```

RabbitMQ peut rester lancé : `docker compose stop` l'arrête, `docker compose up -d` le relance avec ses files (vides : les messages non persistants sont perdus), et `docker compose down -v` le supprime avec son volume. Les services peuvent s'arrêter avec Ctrl+C.

## Récap

- Un **courtier de messages** découple l'émetteur du travail : `rides` répond tout de suite, et ne dépend plus de la disponibilité d'`invoicing`.
- `emit` dépose un message sans attendre de réponse ; `@EventPattern` le reçoit. Avec Nest, le transport RabbitMQ se règle par `Transport.RMQ`, `urls` et `queue`.
- Plusieurs exemplaires sur une même file se **partagent** les messages (consommateurs concurrents) ; `prefetchCount` dit combien chacun en prend à la fois.
- Avec `noAck: false`, un message n'est retiré qu'à l'**acquittement** ; sinon il revient, marqué `redelivered`. Un consommateur doit supporter de traiter deux fois le même message.
- Une **commande** va à une file ; un **événement** va à un **exchange**, qui le copie dans la file de chaque abonné.
- Une file ne garde que ce qui arrive après sa création, et supprime chaque message acquitté : pas d'historique, pas de relecture.

L'étape suivante garde les mêmes événements dans un journal, avec Kafka : plusieurs lecteurs, chacun à son rythme, et un nouveau venu qui relit tout depuis le début.
