---
title: "02 - Garder l'histoire : un journal d'événements avec Kafka"
description: "Publier les fins de course dans un journal Kafka plutôt que dans des files : chaque groupe de lecteurs avance à son rythme, plusieurs exemplaires se partagent les partitions, et un nouveau service relit tout l'historique depuis le début."
---

L'équipe produit de Hopla veut un tableau de bord : le nombre de courses et le **chiffre d'affaires depuis le lancement**. À l'étape 01, vous avez vu qu'un abonné qui arrive tard ne reçoit rien de ce qui s'est passé avant lui, et qu'une file supprime chaque message acquitté. Un nouveau service `analytics` ne pourrait donc compter que les courses terminées après son arrivée.

Il faut un **journal** : une suite d'événements écrits les uns après les autres, que personne ne supprime en les lisant. Chaque lecteur retient où il en est, et un nouveau venu peut repartir du début. C'est le modèle de **Kafka**.

```mermaid
flowchart LR
  R[rides] -- "écrit à la fin" --> T[(journal ride-events)]
  T -- "lit à son rythme" --> I[invoicing]
  T -- "lit à son rythme" --> N[notifications]
  T -- "relit depuis le début" --> A[analytics]
```

Vous partez de votre projet de fin d'étape 01. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 01` (voir l'introduction du lab). `pricing`, `rides` et `gateway` doivent tourner, chacun dans son terminal, et RabbitMQ aussi (`docker compose up -d`).

## 02.1 - Lancer Kafka

On va lancer Kafka, lui aussi, dans un conteneur Docker. Ce contrôle vérifie d'abord que Docker répond :

```verify
docker info >/dev/null 2>&1 || { echo "Docker ne répond pas : lancez Docker Desktop (ou le service docker), puis réessayez."; exit 1; }
echo "Docker est prêt."
```

Le bloc suivant réécrit `compose.yaml` : il garde RabbitMQ, que vos services utilisent encore, et ajoute Kafka. Puis il démarre le tout.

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

  kafka:
    image: apache/kafka:4.4.0
    hostname: kafka
    environment:
      KAFKA_NODE_ID: 1
      KAFKA_PROCESS_ROLES: broker,controller
      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@kafka:9093
      KAFKA_LISTENERS: HOST://:9092,DOCKER://:9094,CONTROLLER://:9093
      KAFKA_ADVERTISED_LISTENERS: HOST://127.0.0.1:28730,DOCKER://kafka:9094
      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: HOST:PLAINTEXT,DOCKER:PLAINTEXT,CONTROLLER:PLAINTEXT
      KAFKA_CONTROLLER_LISTENER_NAMES: CONTROLLER
      KAFKA_INTER_BROKER_LISTENER_NAME: DOCKER
      KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_MIN_ISR: 1
      KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS: 0
      KAFKA_AUTO_CREATE_TOPICS_ENABLE: "false"
      KAFKA_LOG_DIRS: /var/lib/kafka/data
    ports:
      - "127.0.0.1:28730:9092"
    volumes:
      - kafka-data:/var/lib/kafka/data

volumes:
  rabbitmq-data:
  kafka-data:
EOF
docker compose up -d
```

Le réglage est long : ce Kafka unique joue tous les rôles d'un cluster. Ce que disent ses réglages :

| Réglage | Rôle |
|---|---|
| `KAFKA_PROCESS_ROLES: broker,controller` | ce Kafka **stocke les messages** (broker) et **tient l'état du cluster** (controller) : un seul nœud, sans ZooKeeper (mode KRaft) |
| `KAFKA_NODE_ID`, `KAFKA_CONTROLLER_QUORUM_VOTERS` | son numéro, et la liste des controllers : lui seul |
| `KAFKA_LISTENERS` | trois portes : `HOST` pour vos services sur la machine, `DOCKER` pour les outils dans les conteneurs, `CONTROLLER` pour lui-même |
| `KAFKA_ADVERTISED_LISTENERS` | l'adresse que Kafka **donne** aux clients pour revenir le voir : `127.0.0.1:28730` depuis la machine, `kafka:9094` depuis Docker |
| `KAFKA_LISTENER_SECURITY_PROTOCOL_MAP`, `KAFKA_CONTROLLER_LISTENER_NAMES` | les trois portes parlent en clair (`PLAINTEXT`, sans chiffrement : suffisant en local), et `CONTROLLER` est celle du controller |
| `KAFKA_INTER_BROKER_LISTENER_NAME: DOCKER` | la porte par laquelle les nœuds d'un cluster se parlent entre eux ; ici il n'y en a qu'un |
| `…_REPLICATION_FACTOR: 1`, `…_MIN_ISR: 1` | Kafka garde ses propres données en plusieurs copies ; avec un seul nœud, une copie |
| `KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS: 0` | ne pas attendre 3 secondes avant de distribuer le travail à un groupe qui démarre |
| `KAFKA_AUTO_CREATE_TOPICS_ENABLE: "false"` | pas de création automatique : vous créez le journal vous-même, à la section suivante |
| `KAFKA_LOG_DIRS`, `kafka-data` | le dossier où Kafka écrit le journal, et le volume qui le garde d'un redémarrage du conteneur à l'autre |

Le transport Kafka de Nest s'appuie sur la bibliothèque `kafkajs` :

```exec
cd ~/byte-layers/microservices/hopla && npm install kafkajs
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --list >/dev/null 2>&1 || { echo "Kafka ne répond pas encore : attendez une dizaine de secondes, ou lisez docker compose logs kafka."; exit 1; }
grep -q '"kafkajs"' package.json || { echo "kafkajs n'est pas installé."; exit 1; }
echo "Kafka tourne."
```

📖 [L'image Docker officielle de Kafka](https://hub.docker.com/r/apache/kafka).

## 02.2 - Un topic, trois partitions

Dans Kafka, un journal s'appelle un **topic**. Hopla en crée un pour la vie des courses, `ride-events`. Un topic est découpé en **partitions** : plusieurs journaux côte à côte, chacun lu dans l'ordre.

```mermaid
flowchart LR
  subgraph T[topic ride-events]
    P0["partition 0 : offset 0, 1, 2…"]
    P1["partition 1 : offset 0, 1…"]
    P2["partition 2 : offset 0, 1, 2, 3…"]
  end
```

| Mot | Ce que c'est |
|---|---|
| **topic** | le journal, désigné par son nom |
| **partition** | un morceau du topic ; chaque message va dans une seule partition |
| **offset** | le numéro d'un message dans sa partition : 0, 1, 2… |
| **clé** | une valeur attachée au message ; tous les messages de même clé vont dans la **même partition**, donc restent dans l'ordre |

Créez le topic, avec trois partitions, par l'outil `kafka-topics.sh` fourni dans le conteneur :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --create --topic ride-events --partitions 3
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `docker compose exec -T kafka` | lancer une commande dans le conteneur `kafka`, sans terminal interactif |
> | `/opt/kafka/bin/kafka-topics.sh` | l'outil de Kafka qui gère les topics ; les autres outils sont dans le même dossier |
> | `--bootstrap-server kafka:9094` | le Kafka à joindre, par la porte `DOCKER` |
> | `--create --topic ride-events --partitions 3` | créer le topic `ride-events`, découpé en trois partitions |

Kafka répond `Created topic ride-events.` La même commande, avec `--describe` à la place de `--create --partitions 3`, montre les trois partitions :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --describe --topic ride-events
```

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --describe --topic ride-events 2>/dev/null | grep -q 'PartitionCount: 3' && { echo "Le topic ride-events a trois partitions."; exit 0; }
echo "Le topic ride-events n'existe pas, ou n'a pas trois partitions : relancez le bloc de création."; exit 1
```

Pourquoi trois partitions et une clé ? Une course vit plusieurs événements : prise en charge, fin, paiement. Avec l'identifiant de la course pour clé, tous ses événements tombent dans la même partition, **dans l'ordre** ; les courses différentes, elles, se répartissent sur les trois partitions, que plusieurs exemplaires d'un service pourront lire en parallèle.

> 💡 **Remarque.** Dans ce lab, `ride-events` ne porte qu'une sorte d'événement, la fin de course, et chaque lecteur le suppose. Le jour où un deuxième type y arrive, chaque message porte son type (`type: 'ride.completed'`), et chaque lecteur ignore ceux qui ne le concernent pas : sinon `invoicing` facturerait une prise en charge.

📖 [Les concepts de Kafka : topics, partitions, offsets](https://kafka.apache.org/documentation/#intro_concepts_and_terms).

## 02.3 - rides écrit dans le journal

`rides` publie aujourd'hui la fin de course dans l'exchange RabbitMQ. Il va l'écrire dans le topic à la place. Arrêtez d'abord `invoicing` et `notifications` (Ctrl+C dans leurs terminaux) : ils lisent RabbitMQ, qui ne recevra plus rien ; ils passent à Kafka à la section suivante.

🚧 **À écrire**, en trois gestes.

1. **Contrat** : ajoutez à `libs/contracts/src/index.ts` l'adresse de Kafka et le nom du topic. Laissez `RABBITMQ` et `EVENTS` pour l'instant : `invoicing` et `notifications` s'en servent encore.

```ts
export const KAFKA = {
  brokers: ['127.0.0.1:28730'],
  rideEvents: 'ride-events',
} as const;
```

2. **`rides.module.ts`** : remplacez le client `'EVENTS_CLIENT'` RabbitMQ par un client Kafka. Complétez les `TODO` :

```ts
      {
        name: 'EVENTS_CLIENT',
        transport: /* TODO */,
        options: {
          client: { clientId: 'rides', brokers: /* TODO */ },
          producerOnlyMode: /* TODO */,
        },
      },
```

| Option | Rôle |
|---|---|
| `transport` | le transport Kafka de Nest |
| `client.clientId` | le nom sous lequel `rides` se présente à Kafka, utile dans ses journaux |
| `client.brokers` | la liste des Kafka à joindre ; `kafkajs` attend un tableau modifiable, d'où une copie de celui du contrat |
| `producerOnlyMode` | `rides` ne fait qu'**écrire** : sans cette option, le client Kafka de Nest s'inscrit aussi comme lecteur, pour recevoir des réponses dont `emit` n'a pas besoin |

```hint
`Transport.KAFKA`, `brokers: [...KAFKA.brokers]`, `producerOnlyMode: true`. Importez `KAFKA` du contrat, et retirez `RABBITMQ` de l'import.
```

````solution
`apps/rides/src/rides.module.ts`, dans `ClientsModule.register` :

```ts
      {
        name: 'EVENTS_CLIENT',
        transport: Transport.KAFKA,
        options: {
          client: { clientId: 'rides', brokers: [...KAFKA.brokers] },
          producerOnlyMode: true,
        },
      },
```
````

3. **`rides.service.ts`** : avec Kafka, le premier argument d'`emit` est le **nom du topic**, et les données peuvent être un message complet, avec une **clé** et une **valeur**. Dans `complete`, rangez l'événement dans une constante `event`, puis publiez-le dans `KAFKA.rideEvents`, avec une clé qui range tous les événements d'une même course dans la même partition.

```hint
Le message : `{ key: ride.id, value: event }`. Importez `KAFKA` à la place d'`EVENTS`.
```

````solution
`apps/rides/src/rides.service.ts` :

```ts
  complete(id: string): Ride {
    const ride = this.findOne(id);
    ride.status = 'completed';
    const event: RideCompleted = {
      rideId: ride.id,
      riderId: ride.riderId,
      priceCents: ride.priceCents,
      completedAt: new Date().toISOString(),
    };
    this.events.emit(KAFKA.rideEvents, { key: ride.id, value: event });
    return ride;
  }
```
````

`rides` redémarre seul (`--watch`). Au premier événement, son terminal affiche un avertissement de `kafkajs` sur son « partitioner » par défaut, qui a changé en version 2 ; il ne concerne pas un projet neuf. Terminez trois courses :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh 3
```

### Lire le journal

Personne ne lit encore le topic. L'outil `kafka-console-consumer.sh` affiche ce qu'il contient, depuis le début :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9094 --topic ride-events --from-beginning --max-messages 3 --formatter-property print.partition=true --formatter-property print.offset=true --formatter-property print.key=true
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `kafka-console-consumer.sh … --topic ride-events` | lire le topic et afficher chaque message |
> | `--from-beginning` | partir du premier message, et non des prochains à venir |
> | `--max-messages 3` | s'arrêter après trois messages ; sans cette option, l'outil attend la suite jusqu'à Ctrl+C |
> | `--formatter-property print.partition=true` … | afficher aussi la partition, l'offset et la clé de chaque message |

Chaque ligne donne la partition, l'offset, la clé (l'identifiant de la course) et l'événement :

```
Partition:2	Offset:0	f4cd827b-…	{"rideId":"f4cd827b-…","riderId":"r-42","priceCents":1210,"completedAt":"…"}
Partition:1	Offset:0	b2928ff4-…	{"rideId":"b2928ff4-…","riderId":"r-42","priceCents":1210,"completedAt":"…"}
Partition:2	Offset:1	34b0ec62-…	{"rideId":"34b0ec62-…","riderId":"r-42","priceCents":1210,"completedAt":"…"}
```

Les partitions dépendent des clés, les vôtres seront différentes. L'outil écrit aussi deux lignes d'information, dont `Processed a total of 3 messages`. **Relancez le même bloc** : les trois événements sont toujours là. Lire ne supprime rien, contrairement à une file RabbitMQ.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
N=$(docker compose exec -T kafka /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server kafka:9094 --topic ride-events 2>/dev/null | awk -F: '{s+=$3} END {print s+0}')
[ "$N" -ge 3 ] && { echo "Le topic ride-events contient $N événements."; exit 0; }
echo "Le topic contient $N événements : rides a-t-il redémarré ? Lisez son terminal, puis terminez trois courses."; exit 1
```

📖 [Le transport Kafka de Nest](https://docs.nestjs.com/microservices/kafka).

## 02.4 - invoicing et notifications lisent le journal

Un service qui lit Kafka fait partie d'un **groupe de consommateurs**, désigné par un nom. Kafka retient, pour chaque groupe et chaque partition, l'offset du prochain message à lire (le dernier traité, plus un) : c'est la **position** du groupe. `invoicing` et `notifications` seront deux groupes : chacun lit tout le topic, à son rythme.

### Rejoindre un groupe

🚧 **À écrire** : remplacez le contenu de `apps/invoicing/src/main.ts` par ce squelette, et complétez les `TODO` :

```ts
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { KAFKA } from '@hopla/contracts';
import { InvoicingModule } from './invoicing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(InvoicingModule, {
  transport: /* TODO */,
  options: {
    client: { clientId: 'invoicing', brokers: /* TODO */ },
    consumer: { groupId: /* TODO */ },
    postfixId: '',
  },
});
app.enableShutdownHooks(); // à l'arrêt (Ctrl+C), quitter le groupe tout de suite
await app.listen();
```

| Option | Rôle |
|---|---|
| `consumer.groupId` | le nom du **groupe de consommateurs** : un groupe par service, qui porte son nom |
| `postfixId: ''` | sans elle, Nest ajoute `-server` aux noms : le groupe s'appellerait `invoicing-server` |
| `app.enableShutdownHooks()` | à l'arrêt, Nest ferme proprement la connexion et le service **quitte son groupe** ; sinon, Kafka ne le retire qu'au bout de 30 secondes sans nouvelles |

```hint
`Transport.KAFKA`, `brokers: [...KAFKA.brokers]`, `groupId: 'invoicing'`.
```

````solution
`apps/invoicing/src/main.ts` :

```ts
  transport: Transport.KAFKA,
  options: {
    client: { clientId: 'invoicing', brokers: [...KAFKA.brokers] },
    consumer: { groupId: 'invoicing' },
    postfixId: '',
  },
```
````

### Recevoir un événement du topic

Avec Kafka, `@EventPattern` reçoit le **nom du topic**. Il n'y a plus d'acquittement message par message : quand la méthode a fini, `kafkajs` enregistre la nouvelle position du groupe, peu après et par lots (Kafka dit « commit de l'offset »). Le message, lui, reste dans le journal.

> ⚠️ **Si le service tombe avant le commit**, sa position n'a pas avancé : au redémarrage, il relit les derniers messages, et une facture peut être générée deux fois. Comme avec RabbitMQ, la livraison est « au moins une fois » : `invoicing` doit rester **idempotent**, par exemple en ignorant une course déjà facturée.

Le service n'a plus de drapeau « redistribué » à afficher. Remplacez `apps/invoicing/src/invoicing.service.ts` par :

```ts
import { setTimeout as sleep } from 'node:timers/promises';
import { Injectable, Logger } from '@nestjs/common';

@Injectable()
export class InvoicingService {
  private readonly logger = new Logger('invoicing');

  async generate(rideId: string, priceCents: number): Promise<void> {
    this.logger.log(`facture de la course ${rideId} : début`);
    await sleep(2000); // la génération du PDF prend du temps
    this.logger.log(`facture de la course ${rideId} : prête, ${priceCents / 100} €`);
  }
}
```

🚧 **À écrire** : dans `invoicing.controller.ts`, la méthode `generate` reçoit maintenant `KAFKA.rideEvents` et l'événement, sans contexte, et appelle `generate` avec l'identifiant de la course et son prix.

```hint
Sans `@Ctx()`, `@EventPattern(KAFKA.rideEvents)` suffit, sans `<string>`. Retirez `Ctx` et `RmqContext` des imports, et `EVENTS` au profit de `KAFKA`.
```

````solution
`apps/invoicing/src/invoicing.controller.ts` :

```ts
import { Controller } from '@nestjs/common';
import { EventPattern, Payload } from '@nestjs/microservices';
import { KAFKA, type RideCompleted } from '@hopla/contracts';
import { InvoicingService } from './invoicing.service.js';

@Controller()
export class InvoicingController {
  constructor(private readonly invoicingService: InvoicingService) {}

  @EventPattern(KAFKA.rideEvents)
  async generate(@Payload() event: RideCompleted): Promise<void> {
    await this.invoicingService.generate(event.rideId, event.priceCents);
  }
}
```
````

🚧 **À écrire** : même chose pour `notifications`, moins guidé puisque vous venez de le faire pour `invoicing`, avec le groupe `notifications` : son `main.ts` comme celui d'`invoicing`, et, dans `notifications.controller.ts`, sa méthode `notify` sur `KAFKA.rideEvents`, sans acquittement.

```hint
Dans le contrôleur : `@EventPattern(KAFKA.rideEvents)`, sans `@Ctx()` ni `.ack(…)` ; retirez `Ctx` et `RmqContext` des imports, et importez `KAFKA` à la place d'`EVENTS`. Dans `main.ts`, `KAFKA` remplace `RABBITMQ`.
```

````solution
`main.ts` : celui d'`invoicing`, avec `NotificationsModule` (importé de `./notifications.module.js`), `clientId: 'notifications'` et `groupId: 'notifications'`.

`notifications.controller.ts` :

```ts
import { Controller, Logger } from '@nestjs/common';
import { EventPattern, Payload } from '@nestjs/microservices';
import { KAFKA, type RideCompleted } from '@hopla/contracts';

@Controller()
export class NotificationsController {
  private readonly logger = new Logger('notifications');

  @EventPattern(KAFKA.rideEvents)
  notify(@Payload() event: RideCompleted): void {
    this.logger.log(`SMS à ${event.riderId} : merci d'avoir voyagé avec Hopla, ${event.priceCents / 100} €`);
  }
}
```
````

Relancez `invoicing` dans son terminal :

```exec
label: "invoicing (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start invoicing --watch
```

Puis `notifications` dans le sien :

```exec
label: "notifications (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start notifications --watch
```

Au démarrage, `kafkajs` est bavard. Trois messages sont attendus, sans gravité :

| Message | Ce qu'il veut dire |
|---|---|
| `ERROR [Connection] Response GroupCoordinator … The group coordinator is not available` | au premier démarrage d'un groupe, Kafka prépare le suivi des positions ; `kafkajs` réessaie, puis affiche `Consumer has joined the group` |
| `WARN … KafkaJS v2.0.0 switched default partitioner` | le même avertissement que dans `rides` |
| `TimeoutNegativeWarning: … is a negative number` | `kafkajs` donne à Node 24 une durée négative, que Node remplace par 1 ms |

Ni facture ni SMS pour les trois courses de la section précédente : elles sont dans le journal, mais un **nouveau groupe commence par défaut à la fin** du topic, aux messages qui arrivent après lui. Terminez une course :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh
```

Les deux services réagissent, comme à l'étape 01 : une facture prête deux secondes plus tard, un SMS.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
for g in invoicing notifications; do
  docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --describe --group $g --state 2>/dev/null | grep -q Stable || { echo "Le groupe $g n'a pas de membre actif : $g tourne-t-il ? Lisez son terminal."; exit 1; }
done
echo "invoicing et notifications lisent le topic ride-events, chacun dans son groupe."
```

## 02.5 - 🧪 Chacun à son rythme

`notifications` envoie un SMS en un instant ; `invoicing` met deux secondes par facture. Comme avec deux files à l'étape 01, chacun avance seul ; mais ici, le message n'existe **qu'une fois**, et chaque groupe a sa **position** dans le journal. Terminez cinq courses, puis regardez tout de suite la position du groupe `invoicing` :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh 5 && docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --describe --group invoicing
```

Les cinq SMS sont déjà partis. Pour `invoicing`, une ligne par partition :

```
GROUP      TOPIC        PARTITION  CURRENT-OFFSET  LOG-END-OFFSET  LAG  CONSUMER-ID       …
invoicing  ride-events  0          -               4               -    invoicing-1b7a…   …
invoicing  ride-events  1          2               4               2    invoicing-1b7a…   …
invoicing  ride-events  2          -               1               -    invoicing-1b7a…   …
```

| Colonne | Ce qu'elle dit |
|---|---|
| `CURRENT-OFFSET` | la position du groupe : le prochain message qu'il lira |
| `LOG-END-OFFSET` | la fin de la partition : le prochain message qui y sera écrit |
| `LAG` | le **retard** : les messages écrits que le groupe n'a pas encore traités |

Un `-` veut dire que le groupe n'a **encore rien enregistré** sur cette partition : il est arrivé après les messages qui s'y trouvaient, et aucun message nouveau n'y a encore été lu. Vos chiffres dépendent des partitions de vos courses.

Relancez la commande seule une dizaine de secondes plus tard : le retard est revenu à 0 partout où le groupe a une position. Chaque groupe a **sa** position ; celle de `notifications` est à la fin depuis longtemps.

### Deux exemplaires dans le même groupe

Comme à l'étape 01, un deuxième exemplaire d'`invoicing` peut prendre une part du travail. La version compilée suffit (`nest start` l'a construite dans `dist`). Dans un nouveau terminal :

```exec
label: "invoicing, exemplaire 2 (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && node dist/apps/invoicing/main.js
```

Il rejoint le groupe `invoicing`, et Kafka **redistribue les partitions** entre les deux membres. La colonne `CONSUMER-ID` le montre :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --describe --group invoicing
```

Un exemplaire lit deux partitions, l'autre une. Terminez six courses : en général, les factures se répartissent entre les deux terminaux, selon la partition de chaque course (la commande précédente dit qui lit quelle partition).

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh 6
```

Dans un groupe, **une partition n'est lue que par un seul membre**. C'est ce qui garde l'ordre des événements d'une même course, et c'est aussi une limite : avec trois partitions, un quatrième exemplaire n'aurait rien à lire. Le nombre de partitions fixe le parallélisme maximal d'un groupe.

Arrêtez l'exemplaire 2 (Ctrl+C) : il quitte le groupe, et l'exemplaire 1 reprend les trois partitions.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
D=$(docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --describe --group invoicing 2>/dev/null)
echo "$D" | grep -q 'ride-events' || { echo "Le groupe invoicing n'existe pas : invoicing tourne-t-il ?"; exit 1; }
M=$(echo "$D" | awk '$2=="ride-events" {print $7}' | sort -u | grep -c '^invoicing')
[ "$M" -ge 1 ] && { echo "Le groupe invoicing a $M membre(s) actif(s)."; exit 0; }
echo "Le groupe invoicing n'a plus de membre : relancez invoicing avec son bloc."; exit 1
```

📖 [Les groupes de consommateurs](https://kafka.apache.org/documentation/#intro_consumers).

## 02.6 - 🧪 Un nouveau venu relit tout

Voici enfin le service du tableau de bord. `analytics` compte les courses et additionne leurs prix. À son premier démarrage, son groupe partira **du début** du topic.

Créez l'application, et retirez ses exemples de tests et son service :

```exec
cd ~/byte-layers/microservices/hopla && npx nest g app analytics && rm apps/analytics/src/*.spec.ts apps/analytics/src/analytics.service.ts && rm -r apps/analytics/test
```

🚧 **À écrire**, dans `apps/analytics/src` ; seule l'option `fromBeginning` est nouvelle, le reste reprend `invoicing` :

1. **`main.ts`** : celui d'`invoicing`, avec `AnalyticsModule`, `clientId` et `groupId` à `'analytics'`, et une option de plus : `subscribe: { fromBeginning: true }`. Elle ne joue qu'au **premier** démarrage du groupe, quand Kafka n'a encore aucune position pour lui ; ensuite, le groupe reprend où il en était.
2. **`analytics.module.ts`** : retirez `AnalyticsService` du module et de ses imports.
3. **`analytics.controller.ts`** : deux compteurs, le nombre de courses et le total en centimes, et une méthode `count` sur `KAFKA.rideEvents` qui les augmente et écrit dans le journal `partition <p>, offset <o> : <n> course(s), chiffre d'affaires <total> €`. La partition et l'offset viennent du **contexte** Kafka du message : `@Ctx() context: KafkaContext`, puis `context.getPartition()` et `context.getMessage().offset`.

```hint
Avec `@Ctx()`, il faut de nouveau `@EventPattern<string>(KAFKA.rideEvents)`, comme à l'étape 01. `Ctx`, `EventPattern`, `Payload` et le type `KafkaContext` viennent de `@nestjs/microservices`. Les compteurs sont deux propriétés de la classe : `private rides = 0;` et `private revenueCents = 0;`.
```

````solution
`analytics.controller.ts` :

```ts
import { Controller, Logger } from '@nestjs/common';
import { Ctx, EventPattern, type KafkaContext, Payload } from '@nestjs/microservices';
import { KAFKA, type RideCompleted } from '@hopla/contracts';

@Controller()
export class AnalyticsController {
  private readonly logger = new Logger('analytics');
  private rides = 0;
  private revenueCents = 0;

  @EventPattern<string>(KAFKA.rideEvents)
  count(@Payload() event: RideCompleted, @Ctx() context: KafkaContext): void {
    this.rides += 1;
    this.revenueCents += event.priceCents;
    const where = `partition ${context.getPartition()}, offset ${context.getMessage().offset}`;
    this.logger.log(`${where} : ${this.rides} course(s), chiffre d'affaires ${this.revenueCents / 100} €`);
  }
}
```

`analytics.module.ts` :

```ts
import { Module } from '@nestjs/common';
import { AnalyticsController } from './analytics.controller.js';

@Module({
  controllers: [AnalyticsController],
})
export class AnalyticsModule {}
```

`main.ts`, les options :

```ts
  transport: Transport.KAFKA,
  options: {
    client: { clientId: 'analytics', brokers: [...KAFKA.brokers] },
    consumer: { groupId: 'analytics' },
    subscribe: { fromBeginning: true },
    postfixId: '',
  },
```
````

Lancez `analytics`, dans un nouveau terminal :

```exec
label: "analytics (laisser tourner)"
---
cd ~/byte-layers/microservices/hopla && npx nest start analytics --watch
```

Il lit **tout** l'historique, y compris les trois courses de la section 02.3, que personne n'avait traitées :

```
LOG [analytics] partition 1, offset 0 : 1 course(s), chiffre d'affaires 12.1 €
…
LOG [analytics] partition 2, offset 5 : 15 course(s), chiffre d'affaires 181.5 €
```

Votre total dépend du nombre de courses terminées depuis 02.3. Les messages arrivent partition par partition : l'ordre est garanti **dans** une partition, pas entre les partitions.

### Relire, encore

Les compteurs d'`analytics` vivent en mémoire : un redémarrage les remet à zéro, alors que le groupe reprend à sa position. Le total affiché est alors **faux** : il ne compte que les courses lues depuis le redémarrage. Un vrai service range ses compteurs dans une base, avec la position qui leur correspond, ou relit tout à chaque démarrage. Pour recompter depuis le début, on **déplace la position du groupe**. Arrêtez `analytics` (Ctrl+C), puis :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --group analytics --topic ride-events --reset-offsets --to-earliest --execute
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `--group analytics --topic ride-events` | la position de quel groupe, sur quel topic |
> | `--reset-offsets --to-earliest` | la ramener au premier message de chaque partition |
> | `--execute` | appliquer ; sans cette option, l'outil montre seulement ce qu'il ferait |

Kafka refuse tant que le groupe a un membre actif (`Assignments can only be reset if the group 'analytics' is inactive`) : vérifiez qu'`analytics` est bien arrêté. Sans `app.enableShutdownHooks()` dans son `main.ts`, il ne quitte pas son groupe à l'arrêt, et Kafka attend 30 secondes avant de l'en retirer. La commande répond par la nouvelle position, 0 sur chaque partition. Relancez `analytics` avec son bloc : il recompte tout, et retombe sur le même total.

C'est ce qui rend un journal précieux : après un bug dans un calcul, on corrige le service et on **rejoue l'historique**. Un nouveau service, lui, démarre avec tout le passé. Rejouer n'a de sens que pour un lecteur qui **calcule**, comme `analytics` : ramener au début `invoicing` ou `notifications` referait toutes les factures et renverrait tous les SMS.

> 💡 **Remarque. Jusqu'à quand ?** Un journal ne grandit pas sans fin : Kafka supprime les messages au-delà d'une **durée de rétention**, 7 jours par défaut, réglable par topic (`retention.ms`), jusqu'à « jamais ». Un tableau de bord « depuis le lancement » demande une rétention longue, ou un résumé tenu à jour dans une base.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
D=$(docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --describe --group analytics 2>/dev/null)
echo "$D" | grep -q 'ride-events' || { echo "Le groupe analytics n'existe pas : analytics a-t-il démarré ?"; exit 1; }
NOPOS=$(echo "$D" | awk '$2=="ride-events" && $4=="-" && $5!="0" {n++} END {print n+0}')
[ "$NOPOS" -eq 0 ] || { echo "analytics n'a encore rien lu sur $NOPOS partition(s) : a-t-il démarré avec subscribe: { fromBeginning: true } ?"; exit 1; }
LAG=$(echo "$D" | awk '$2=="ride-events" {s+=$6} END {print s+0}')
[ "$LAG" -eq 0 ] || { echo "analytics a encore $LAG événement(s) à lire : tourne-t-il ?"; exit 1; }
echo "analytics a lu tout le topic ride-events."
```

📖 [Rétention et réglages des topics](https://kafka.apache.org/documentation/#topicconfigs_retention.ms).

## 02.7 - Une file ou un journal ?

Plus aucun service de Hopla n'utilise RabbitMQ : la commande de facture a laissé place à l'événement à la section 01.6, et l'événement passe maintenant par Kafka. Les deux outils ne font pas le même travail :

| | Une file (RabbitMQ) | Un journal (Kafka) |
|---|---|---|
| Un message lu | est **supprimé** à l'acquittement | **reste**, jusqu'à la fin de la rétention |
| Plusieurs services reçoivent le même message | par un exchange, qui le copie dans la file de chacun | chaque groupe lit le même topic |
| Un abonné qui arrive tard | ne reçoit que ce qui arrive après la création de sa file | peut repartir du début |
| Partager le travail | les exemplaires sur une file se partagent les messages, un par un | les membres d'un groupe se partagent les **partitions** |
| Un message qui échoue | revient seul (pas d'acquittement), ou part dans une file de messages morts | bloque sa partition, ou est mis de côté par le code |
| Pour Hopla | une **commande** : « génère cette facture », un travail à distribuer | un **événement** : « la course est terminée », un fait que d'autres liront, même plus tard |

Beaucoup d'architectures ont les deux : une file pour distribuer des tâches, un journal pour garder les faits.

> ⚖️ **Une simplification du lab.** Générer un PDF de deux secondes est justement une tâche à distribuer : en production, `invoicing` lirait l'événement dans Kafka et déposerait une commande « génère le PDF » dans une file, que des exemplaires sans limite de partitions se partageraient. Le lab s'en tient à Kafka pour garder un seul courtier à faire tourner dans les étapes suivantes : on retire RabbitMQ.

> 💡 **Remarque.** RabbitMQ a aussi un journal, les **streams**, lisibles depuis n'importe quelle position. Le partage entre groupes, les partitions et l'écosystème autour de Kafka en font l'outil le plus répandu pour ce besoin.

Arrêtez RabbitMQ et supprimez son volume :

```exec
cd ~/byte-layers/microservices/hopla && docker compose rm -sf rabbitmq && docker volume rm hopla_rabbitmq-data
```

🚧 **À écrire**, pour finir le ménage :

1. Dans `compose.yaml`, retirez le service `rabbitmq` et la ligne `rabbitmq-data:` sous `volumes`.
2. Dans le contrat, retirez `RABBITMQ` et `EVENTS` : plus personne ne les importe.
3. Désinstallez les bibliothèques AMQP :

```exec
cd ~/byte-layers/microservices/hopla && npm uninstall amqplib amqp-connection-manager
```

````solution
`compose.yaml` :

```yaml
name: hopla

services:
  kafka:
    image: apache/kafka:4.4.0
    # … les réglages de Kafka, inchangés

volumes:
  kafka-data:
```
````

```verify
cd ~/byte-layers/microservices/hopla || exit 1
docker compose config --services 2>/dev/null | grep -qx rabbitmq && { echo "compose.yaml déclare encore le service rabbitmq."; exit 1; }
grep -q 'RABBITMQ' libs/contracts/src/index.ts && { echo "Le contrat contient encore RABBITMQ."; exit 1; }
grep -q '"amqplib"' package.json && { echo "amqplib est encore installé."; exit 1; }
for a in gateway rides pricing invoicing notifications analytics; do npx nest build $a >/dev/null 2>&1 || { echo "$a ne compile pas : lancez npx nest build $a pour lire l'erreur."; exit 1; }; done
echo "RabbitMQ est retiré, et les six services compilent."
```

## 02.8 - Committer l'étape

Enregistrez votre travail :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 02 : journal d'événements avec Kafka"
```

Kafka peut rester lancé : `docker compose stop` l'arrête, `docker compose up -d` le relance avec son journal, et `docker compose down -v` le supprime avec son volume. Si vous repartez un jour de l'état fourni de fin d'étape 02 sur un Kafka neuf, recréez d'abord le topic avec le bloc de la section 02.2.

## Récap

- Un **journal** garde les événements après leur lecture ; chaque lecteur retient sa position. Dans Kafka, le journal est un **topic**, découpé en **partitions**, où chaque message a un **offset**.
- Avec Nest, `Transport.KAFKA` ; `emit(topic, { key, value })` écrit, `@EventPattern(topic)` lit. La **clé** envoie les messages d'une même course dans la même partition, donc dans l'ordre.
- Un **groupe de consommateurs** a sa propre position : chaque groupe avance à son rythme, et son **retard** se lit avec `kafka-consumer-groups.sh --describe`.
- Les membres d'un groupe se partagent les **partitions** : leur nombre fixe le parallélisme maximal.
- Un nouveau groupe commence à la fin du topic, sauf avec `fromBeginning` ; on peut aussi **ramener sa position au début** pour rejouer l'historique, dans la limite de la rétention.
- Une **file** convient à une commande, un travail à distribuer ; un **journal** à un événement, un fait que d'autres liront, même plus tard.

L'étape suivante met une seule porte d'entrée devant Hopla : une passerelle d'entrée, Kong, avec une clé et un quota par application cliente.
