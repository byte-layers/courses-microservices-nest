---
title: "05 - Savoir qui appelle : des jetons Keycloak, vérifiés par Kong et la gateway"
description: "Ajouter Keycloak, faire vérifier par Kong la signature des jetons, et par la gateway le rôle de l'utilisateur : 401 sans jeton valide, 403 sans le bon rôle."
---

Depuis l'étape 03, Kong laisse entrer une **application** qui présente sa clé : `passenger-app-key`, l'appli passager. Mais derrière une même appli, il y a des milliers d'utilisateurs, et Hopla ne sait pas **lequel** appelle : n'importe qui avec l'appli peut terminer une course, un geste réservé au chauffeur.

Il faut **authentifier** l'utilisateur, savoir qui il est, puis l'**autoriser** ou non, selon ce qu'il a le droit de faire. On confie l'authentification à un **fournisseur d'identité**, ici **Keycloak** : il garde les comptes et les mots de passe, et à la connexion il remet à l'utilisateur un **jeton** (*JWT*, *JSON Web Token*). Le jeton dit qui est l'utilisateur et quels **rôles** il a ; Keycloak le **signe** avec sa clé privée, et quiconque a la clé publique peut vérifier qu'il n'a pas été modifié.

```mermaid
flowchart LR
  U[alice, dans l'appli] -- "1. identifiant, mot de passe" --> KC[Keycloak]
  KC -- "2. jeton signé" --> U
  U -- "3. clé de l'appli + jeton" --> K[kong]
  K -- "4. signature vérifiée" --> G[gateway]
  G -- "5. rôle vérifié" --> R[rides]
```

Le travail se partage en deux : **Kong** vérifie, à la porte, que le jeton est signé par Keycloak et pas expiré (**401** sinon) ; la **gateway** Nest lit le rôle de l'utilisateur et refuse une route qui n'est pas pour ce rôle (**403**). La clé de l'appli reste : elle dit **quelle application** appelle, le jeton dit **quel utilisateur**.

**Cette étape est donnée** : Keycloak arrive avec ses comptes, et l'essentiel du code est fourni. Vous l'expérimentez (🧪), vous recopiez la clé publique de Keycloak dans la configuration de Kong (05.3), et vous écrivez la règle qui réserve une route aux chauffeurs (05.4).

Vous partez de votre projet de fin d'étape 04. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 04` (voir l'introduction du lab). Trois services tournent, chacun dans son terminal, avec les conteneurs (`docker compose up -d`) :

| Terminal | Commande |
|---|---|
| `pricing` | `npx nest start pricing --env-file config/local.env` |
| `rides` | `npx nest start rides --env-file config/local.env` |
| `gateway` | `npx nest start gateway --watch` : c'est le service que vous allez modifier |

Seule la gateway a besoin de `--watch` ici ; l'enlever aux autres soulage votre machine. Sur un Kafka neuf, recréez le topic avec le bloc de la section 02.2.

## 05.1 - Lancer Keycloak avec les comptes de Hopla

Keycloak range ses comptes dans un **realm** : un espace isolé, avec ses utilisateurs, ses rôles et ses applications clientes. Celui de Hopla est fourni, prêt à importer, dans le dépôt du lab. Le bloc suivant clone ce dépôt dans `~/byte-layers/microservices/course`, ou le met à jour si vous l'avez déjà cloné pour rattraper une étape :

```exec
if [ -e ~/byte-layers/microservices/course/.git ]; then git -C ~/byte-layers/microservices/course pull -q; else git clone -q https://github.com/byte-layers/courses-microservices-nest ~/byte-layers/microservices/course; fi
```

> 🔍 **Comprendre la commande**
>
> | Morceau | Rôle |
> |---|---|
> | `if [ -e ~/…/course/.git ]; then …; else …; fi` | si le dossier `course` est déjà un dépôt Git, faire la première commande, sinon la seconde |
> | `git -C ~/…/course pull -q` | mettre à jour ce dépôt, sans se placer dedans (`-C`), sans afficher le détail (`-q`) |
> | `git clone -q <adresse> ~/…/course` | cloner le dépôt du lab dans `course` |

Copiez le realm dans votre projet :

```exec
cd ~/byte-layers/microservices/hopla && mkdir -p ops/keycloak && cp ~/byte-layers/microservices/course/kit/solutions/05/ops/keycloak/realm.json ops/keycloak/
```

| Dans `realm.json` | Rôle |
|---|---|
| `"realm": "hopla"` | le nom du realm |
| `roles` : `passenger`, `driver` | les deux rôles : passager, chauffeur |
| `users` : `alice`, `bob` | deux comptes de test, mot de passe identique à l'identifiant ; `alice` a le rôle `passenger`, `bob` le rôle `driver` |
| `clients` : `hopla-app` | l'application qui demande des jetons ; `directAccessGrantsEnabled` lui permet d'envoyer identifiant et mot de passe directement, ce qui suffit pour un `curl` |
| `components` : `hopla-rsa` | la **paire de clés** qui signe les jetons, fixée dans le fichier pour que la clé publique ne change pas d'un lancement à l'autre |

> ⚠️ **Une clé privée dans un fichier, pour le lab seulement.** En vrai, Keycloak génère ses clés et les garde ; une clé privée ne se commite jamais.

Ajoutez le service `keycloak` à `compose.yaml`, dans `services:`, après `consul` (et avant la section `volumes:` de fin de fichier) :

```yaml
  keycloak:
    image: quay.io/keycloak/keycloak:26.8.2
    command: ["start-dev", "--import-realm"]
    environment:
      KC_BOOTSTRAP_ADMIN_USERNAME: admin
      KC_BOOTSTRAP_ADMIN_PASSWORD: admin
      KC_HOSTNAME: http://localhost:28760
      JAVA_OPTS_KC_HEAP: -Xms64m -Xmx512m
    volumes:
      - ./ops/keycloak/realm.json:/opt/keycloak/data/import/realm.json:ro
    ports:
      - 127.0.0.1:28760:8080
```

| Élément | Rôle |
|---|---|
| `start-dev --import-realm` | le mode de développement (sans HTTPS, base intégrée), qui importe au démarrage les fichiers de `/opt/keycloak/data/import` |
| `KC_BOOTSTRAP_ADMIN_…` | le compte d'administration de la console, `admin` / `admin` |
| `KC_HOSTNAME` | l'adresse publique de Keycloak : elle est écrite dans chaque jeton, comme **émetteur** (*issuer*), quelle que soit l'adresse par laquelle on l'a joint |
| `JAVA_OPTS_KC_HEAP` | plafonner la mémoire de Keycloak (Java) à 512 Mo |
| `127.0.0.1:28760:8080` | publier la console et l'API de Keycloak sur votre machine |

Lancez-le, puis attendez qu'il réponde, environ 20 secondes :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d keycloak && until curl -sf -o /dev/null http://127.0.0.1:28760/realms/hopla; do sleep 2; done && echo "Keycloak répond"
```

Ouvrez la console, http://localhost:28760/admin, avec `admin` / `admin`. En haut à gauche, choisissez le realm **hopla** ; dans **Users**, `alice` et `bob` ; dans **Realm roles**, `passenger` et `driver`.

```verify
curl -sf -o /dev/null http://127.0.0.1:28760/realms/hopla || { echo "Le realm hopla ne répond pas sur http://127.0.0.1:28760 : lisez docker compose logs keycloak."; exit 1; }
echo "Keycloak tourne, avec le realm hopla."
```

📖 [Keycloak dans un conteneur](https://www.keycloak.org/server/containers), [importer un realm](https://www.keycloak.org/server/importExport).

## 05.2 - Obtenir un jeton et le lire

<!-- goal: observe -->

L'appli passager connecte `alice` : elle envoie son identifiant et son mot de passe à Keycloak, qui répond par un jeton. Faites-le avec `curl` : le bloc suivant range le jeton dans la variable `A`, l'affiche, puis décode et affiche son contenu.

```exec
A=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=alice -d password=alice | node -e "process.stdin.on('data', (d) => process.stdout.write(JSON.parse(d).access_token))"); echo "$A"; echo; echo "$A" | node -e "process.stdin.on('data', (d) => console.log(JSON.parse(Buffer.from(String(d).split('.')[1], 'base64url'))))"
```

| Morceau | Rôle |
|---|---|
| `…/realms/hopla/protocol/openid-connect/token` | l'adresse où Keycloak délivre les jetons du realm `hopla` |
| `-d grant_type=password -d client_id=hopla-app` | demander un jeton pour l'application `hopla-app`, en donnant identifiant et mot de passe |
| `node -e "…access_token…"` | lire la réponse JSON et n'en garder que le champ `access_token` |
| `A=$(…)` | ranger le jeton dans la variable `A` |
| `split('.')[1]` puis `Buffer.from(…, 'base64url')` | prendre la deuxième partie du jeton et la décoder |

Le jeton est une longue chaîne en trois parties séparées par des points : un en-tête, un **contenu** (*payload*) et une **signature**. Les deux premières ne sont pas chiffrées, seulement encodées en *base64url* : n'importe qui peut les lire. Le contenu décodé :

| Champ | Ce qu'il dit |
|---|---|
| `iss` | l'émetteur (*issuer*) : `http://localhost:28760/realms/hopla`, l'adresse publique de Keycloak, fixée par la variable `KC_HOSTNAME` de `compose.yaml` |
| `preferred_username` | l'utilisateur : `alice` |
| `realm_access.roles` | ses rôles : `[ 'passenger' ]` |
| `iat`, `exp` | l'heure d'émission et l'heure d'expiration, en secondes : le jeton vaut 5 minutes |

Chaque essai de la suite aura besoin d'un jeton. Rangez cette demande dans un petit outil, `tools/token.sh` :

```exec
cd ~/byte-layers/microservices/hopla && cat > tools/token.sh <<'EOF'
#!/bin/sh
# Demande à Keycloak un jeton pour un utilisateur du realm hopla, et l'affiche. Mot de passe : l'identifiant, comme dans realm.json.
# Usage : sh tools/token.sh alice
curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token \
  -d grant_type=password -d client_id=hopla-app -d username="$1" -d password="$1" \
  | node -pe 'JSON.parse(require("fs").readFileSync(0)).access_token'
EOF
```

🧪 Lisez avec lui les rôles de `bob` :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/token.sh bob | node -e "process.stdin.on('data', (d) => console.log(JSON.parse(Buffer.from(String(d).split('.')[1], 'base64url')).realm_access))"
```

`{ roles: [ 'driver' ] }` : chaque utilisateur reçoit un jeton à son nom, avec ses rôles.

Lisible ne veut pas dire modifiable : la **signature** couvre l'en-tête et le contenu. Changer un seul caractère du contenu rend la signature fausse, et seul Keycloak, qui a la clé privée, peut en calculer une juste.

> 💡 **Le jeton expire après 5 minutes.** Chaque bloc de la suite demande un jeton neuf avec `tools/token.sh`. Une durée courte a une raison : un jeton signé reste valable jusqu'à son expiration, même si le compte est désactivé entre-temps, car personne ne redemande à Keycloak s'il est encore bon.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
[ -f tools/token.sh ] || { echo "tools/token.sh n'existe pas : relancez le bloc qui l'écrit."; exit 1; }
sh tools/token.sh alice | grep -q '^eyJ' || { echo "Keycloak ne délivre pas de jeton à alice : lisez docker compose logs keycloak."; exit 1; }
echo "Keycloak délivre un jeton à alice."
```

📖 [La structure d'un JWT](https://jwt.io/introduction).

## 05.3 - À compléter : faire vérifier le jeton par Kong

<!-- goal: secure, configure -->

Kong doit refuser une requête sans jeton valide. Son plugin **`jwt`** vérifie la signature et l'expiration ; il lui faut la **clé publique** de Keycloak, et de quoi reconnaître l'émetteur. Dans `ops/kong/kong.yml`, ajoutez le plugin juste après le plugin `key-auth`, dans `plugins:` du service `hopla-gateway` :

```yaml
      - name: jwt
        config:
          key_claim_name: iss
          claims_to_verify:
            - exp
```

Puis, à la fin du fichier, dans `consumers:`, un consumer qui représente l'émetteur des jetons, Keycloak : Kong y range sa clé publique.

```yaml
  - username: keycloak-hopla
    jwt_secrets:
      - key: http://localhost:28760/realms/hopla
        algorithm: RS256
        rsa_public_key: |
          -----BEGIN PUBLIC KEY-----
          ____
          -----END PUBLIC KEY-----
```

| Élément | Rôle |
|---|---|
| `key_claim_name: iss` | chercher, dans le jeton, le champ `iss` (*issuer*, l'émetteur) : sa valeur désigne la clé qui doit avoir signé |
| `claims_to_verify: [exp]` | refuser un jeton expiré |
| `key`, dans `jwt_secrets` | la valeur attendue dans `iss` : l'émetteur de Keycloak |
| `algorithm: RS256` | une signature RSA : vérifiée avec la clé publique |
| `rsa_public_key` | la clé publique de Keycloak, entre ses deux lignes d'en-tête |

🚧 **À compléter** : remplacez `____` par la clé publique du realm. Keycloak la publie dans un document JSON, à l'adresse du realm, http://127.0.0.1:28760/realms/hopla : à vous d'y lire la clé.

```hint
Le champ s'appelle `public_key`. Pour n'afficher que lui : `curl -s http://127.0.0.1:28760/realms/hopla | node -e "process.stdin.on('data', (d) => console.log(JSON.parse(d).public_key))"`. La clé tient sur une seule ligne : collez-la à la place de `____`, avec la même indentation que les lignes `-----BEGIN…` et `-----END…`. Le texte qui suit `rsa_public_key: |` est un bloc YAML : chaque ligne garde les espaces du début.
```

````solution
`ops/kong/kong.yml`, le consumer complet (la clé du realm de Hopla, fixée dans `realm.json`) :

```yaml
  - username: keycloak-hopla
    jwt_secrets:
      - key: http://localhost:28760/realms/hopla
        algorithm: RS256
        rsa_public_key: |
          -----BEGIN PUBLIC KEY-----
          MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAvJ4Mv75q1kKDXoEr4bOGgwnX7E1OzJoL/bhlmzfPlPA9Y4WytAdmnwefXtUF/UskGfqoQJPj2fpBsDEPOma2uL9B6dFiSJdV63Ispm0MV4tcX7h0vWGTrtrIpOxhh3+WWPIz2xw8iQGe4oE3EeMgKjrfhjTYddzo7wrl4JR6LppB+ZOGGO1fe6UKdKXiLEhHSApEwvXzm7fvEXK63hZ/oDivVsnD0WJP8A8hy8gfF4ev9OsTQi2WhBw3DA2iWblB/UB/XIfsojVOKNuGPz96X/J1DgYsEOwQn9fiO5G2IYrkB7DVKoBeIFGtCoJ1PG6Zlh4Cc+9WNemLEMD0PwLRBwIDAQAB
          -----END PUBLIC KEY-----
```
````

Demandez à Kong de relire son fichier, sans redémarrer le conteneur :

```exec
cd ~/byte-layers/microservices/hopla && docker compose exec -T kong kong reload
```

Le terminal affiche `Kong reloaded`, et Kong applique le nouveau fichier environ une seconde plus tard.

🧪 Demandez une course avec la clé de l'appli passager, mais **sans jeton** :

```exec
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'
```

`401` : la clé ne suffit plus. Kong n'a même pas transmis la requête à la gateway.

L'outil `tools/complete-rides.sh` passait par la gateway, sans jeton. Réécrivez-le : `alice` demande la course avec l'appli passager, `bob`, chauffeur, la termine avec l'appli chauffeur, tous deux par Kong.

```exec
cd ~/byte-layers/microservices/hopla && cat > tools/complete-rides.sh <<'EOF'
#!/bin/sh
# Crée puis termine N courses par Kong (une par défaut), et affiche le temps de chaque fin de course.
# alice (passagère) demande la course avec l'appli passager, bob (chauffeur) la termine avec l'appli chauffeur.
# Usage, depuis le dossier du projet : sh tools/complete-rides.sh [N]
KONG=http://127.0.0.1:28740
A=$(sh tools/token.sh alice)
B=$(sh tools/token.sh bob)
for i in $(seq 1 "${1:-1}"); do
  ID=$(curl -s -X POST "$KONG/rides" -H 'apikey: passenger-app-key' -H "Authorization: Bearer $A" -H 'Content-Type: application/json' \
    -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}' \
    | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
  curl -s -o /dev/null -w "course $ID terminée : %{http_code} en %{time_total} s\n" -X POST "$KONG/rides/$ID/complete" -H 'apikey: driver-app-key' -H "Authorization: Bearer $B"
done
EOF
```

Terminez une course avec lui :

```exec
cd ~/byte-layers/microservices/hopla && sh tools/complete-rides.sh
```

`course … terminée : 201` : avec un jeton valide, tout passe.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'name: jwt' ops/kong/kong.yml || { echo "kong.yml n'a pas de plugin jwt."; exit 1; }
grep -q '____' ops/kong/kong.yml && { echo "kong.yml contient encore ____ : collez la clé publique."; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
[ "$code" = 401 ] || { echo "Sans jeton, Kong répond $code au lieu de 401 : kong.yml a-t-il le plugin jwt, et kong reload a-t-il écrit Kong reloaded ?"; exit 1; }
A=$(sh tools/token.sh alice)
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
[ "$code" = 201 ] || { echo "Avec le jeton d'alice, Kong répond $code au lieu de 201 : la clé publique est-elle complète, sur une ligne ?"; exit 1; }
echo "Kong refuse les requêtes sans jeton et accepte celles d'alice."
```

📖 [Le plugin JWT de Kong](https://developer.konghq.com/plugins/jwt/).

## 05.4 - Faire vérifier le rôle par la gateway

<!-- goal: secure -->

Un jeton valide ne suffit pas : terminer une course est réservé aux chauffeurs, la demander aux passagers. Kong vérifie que le jeton est authentique ; la règle « quel rôle pour quelle route » appartient à la gateway, qui définit les routes. Dans Nest, ce contrôle est un **garde** (*guard*) : une classe que Nest appelle avant la méthode du contrôleur, et qui laisse passer ou lève une exception.

Écrivez d'abord le garde, `RolesGuard`, et le décorateur `@Roles`, dans `apps/gateway/src/roles.guard.ts` :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/gateway/src/roles.guard.ts <<'EOF'
import {
  type CanActivate,
  type ExecutionContext,
  ForbiddenException,
  Injectable,
  SetMetadata,
  UnauthorizedException,
} from '@nestjs/common';
import { Reflector } from '@nestjs/core';

// @Roles('passenger') : les rôles qui peuvent appeler cette route.
export const Roles = (...roles: string[]) => SetMetadata('roles', roles);

@Injectable()
export class RolesGuard implements CanActivate {
  constructor(private readonly reflector: Reflector) {}

  canActivate(context: ExecutionContext): boolean {
    const allowed = this.reflector.get<string[]>('roles', context.getHandler());
    if (!allowed) return true;

    // Kong a déjà vérifié la signature et l'expiration du jeton : la gateway ne fait que le lire.
    const header: string = context.switchToHttp().getRequest().headers.authorization ?? '';
    const payload = header.replace(/^Bearer /, '').split('.')[1];
    if (!payload) throw new UnauthorizedException('jeton absent');
    const claims = JSON.parse(Buffer.from(payload, 'base64url').toString('utf8'));

    const roles: string[] = claims.realm_access?.roles ?? [];
    if (!allowed.some((role) => roles.includes(role))) {
      throw new ForbiddenException(`rôle requis : ${allowed.join(' ou ')} ; rôles du jeton : ${roles.join(', ') || 'aucun'}`);
    }
    return true;
  }
}
EOF
```

| Élément | Rôle |
|---|---|
| `SetMetadata('roles', roles)` | attacher à une méthode la liste des rôles permis ; `@Roles('driver')` est un raccourci |
| `Reflector` | relire, dans le garde, la liste attachée à la méthode appelée |
| `headers.authorization` | l'en-tête `Authorization: Bearer <jeton>` que Kong a laissé passer |
| `Buffer.from(payload, 'base64url')` | décoder le contenu du jeton, encodé en base64url |
| `ForbiddenException` | répondre **403** : on sait qui vous êtes, ce n'est pas pour vous |

Posez-le ensuite sur le contrôleur de la gateway, `apps/gateway/src/rides.controller.ts`. Deux routes ont leur règle : demander une course est réservé au rôle `passenger`, la lire est permis aux deux rôles. La troisième, `complete`, n'en a pas encore :

```exec
cd ~/byte-layers/microservices/hopla && cat > apps/gateway/src/rides.controller.ts <<'EOF'
import { Body, Controller, Get, Inject, Param, Post, UseGuards } from '@nestjs/common';
import type { ClientProxy } from '@nestjs/microservices';
import type { Observable } from 'rxjs';
import { RIDES, type Ride, type RideRequest } from '@hopla/contracts';
import { Roles, RolesGuard } from './roles.guard.js';
import { toHttpError } from './to-http-error.js';

@Controller('rides')
@UseGuards(RolesGuard)
export class RidesController {
  constructor(@Inject('RIDES_CLIENT') private readonly rides: ClientProxy) {}

  @Post()
  @Roles('passenger')
  request(@Body() body: RideRequest): Observable<Ride> {
    return this.rides.send<Ride, RideRequest>(RIDES.request, body).pipe(toHttpError());
  }

  @Get(':id')
  @Roles('passenger', 'driver')
  findOne(@Param('id') id: string): Observable<Ride> {
    return this.rides.send<Ride, string>(RIDES.findOne, id).pipe(toHttpError());
  }

  @Post(':id/complete')
  // TODO : le décorateur @Roles, pour réserver cette route au rôle driver
  complete(@Param('id') id: string): Observable<Ride> {
    return this.rides.send<Ride, string>(RIDES.complete, id).pipe(toHttpError());
  }
}
EOF
```

`@UseGuards(RolesGuard)` applique le garde à toutes les routes du contrôleur ; une route sans `@Roles` reste ouverte à tout jeton valide. 🧪 Vérifiez-le : `alice`, passagère, demande une course et la termine elle-même.

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: passenger-app-key' -H "authorization: Bearer $A"
```

`201`, et la course est `completed` : rien ne l'en empêche.

🚧 **À écrire** : dans `rides.controller.ts`, réservez la route `complete` au rôle `driver`. La gateway tourne en `--watch` : elle redémarre dès que vous enregistrez.

```hint
Une seule ligne, sous `@Post(':id/complete')`. Les deux autres routes montrent la forme : `@Roles('passenger')`.
```

````solution
`apps/gateway/src/rides.controller.ts` :

```typescript
import { Body, Controller, Get, Inject, Param, Post, UseGuards } from '@nestjs/common';
import type { ClientProxy } from '@nestjs/microservices';
import type { Observable } from 'rxjs';
import { RIDES, type Ride, type RideRequest } from '@hopla/contracts';
import { Roles, RolesGuard } from './roles.guard.js';
import { toHttpError } from './to-http-error.js';

@Controller('rides')
@UseGuards(RolesGuard)
export class RidesController {
  constructor(@Inject('RIDES_CLIENT') private readonly rides: ClientProxy) {}

  @Post()
  @Roles('passenger')
  request(@Body() body: RideRequest): Observable<Ride> {
    return this.rides.send<Ride, RideRequest>(RIDES.request, body).pipe(toHttpError());
  }

  @Get(':id')
  @Roles('passenger', 'driver')
  findOne(@Param('id') id: string): Observable<Ride> {
    return this.rides.send<Ride, string>(RIDES.findOne, id).pipe(toHttpError());
  }

  @Post(':id/complete')
  @Roles('driver')
  complete(@Param('id') id: string): Observable<Ride> {
    return this.rides.send<Ride, string>(RIDES.complete, id).pipe(toHttpError());
  }
}
```
````

Attendez que la gateway ait redémarré dans son terminal, puis rejouez la tentative d'`alice` :

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: passenger-app-key' -H "authorization: Bearer $A"
```

`403` : « rôle requis : driver ; rôles du jeton : passenger ». Le jeton est valide, Kong l'a laissé passer ; c'est la gateway qui refuse. `bob`, lui, est chauffeur : il termine la course demandée par `alice`, depuis l'appli chauffeur.

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice); B=$(sh tools/token.sh bob)
id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: driver-app-key' -H "authorization: Bearer $B"
```

`201`. La règle est dans le code de la gateway : ni Kong ni Keycloak n'ont changé.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
A=$(sh tools/token.sh alice); B=$(sh tools/token.sh bob)
id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
[ -n "$id" ] || { echo "alice ne peut pas demander de course."; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: passenger-app-key' -H "authorization: Bearer $A")
[ "$code" = 403 ] || { echo "alice termine une course avec le code $code au lieu de 403 : la route complete a-t-elle @Roles('driver'), et la gateway tourne-t-elle en --watch ?"; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: driver-app-key' -H "authorization: Bearer $B")
[ "$code" = 201 ] || { echo "bob termine la course avec le code $code au lieu de 201."; exit 1; }
echo "Le passager demande, le chauffeur termine."
```

📖 [Les gardes de Nest](https://docs.nestjs.com/guards).

## 05.5 - 🧪 Modifier le jeton

<!-- goal: observe -->

Le contenu du jeton est lisible : `alice` peut-elle le modifier pour se donner le rôle `driver` ? Le bloc suivant prend son jeton, remplace ses rôles par `driver` dans le contenu, garde la signature d'origine (variable `F`), puis essaie de terminer une course par Kong.

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
F=$(echo "$A" | node -e "process.stdin.on('data', (d) => { const [h, p, s] = String(d).trim().split('.'); const c = JSON.parse(Buffer.from(p, 'base64url')); c.realm_access.roles = ['driver']; console.log([h, Buffer.from(JSON.stringify(c)).toString('base64url'), s].join('.')); })")
id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: passenger-app-key' -H "authorization: Bearer $F"
```

`401` « Invalid signature » : le contenu a changé, la signature ne correspond plus. Kong a vu la modification, et n'a rien transmis à la gateway.

Sur votre machine, la gateway écoute aussi sur son propre port, 28700. Envoyez-lui directement le même faux jeton, sans passer par Kong :

```exec
cd ~/byte-layers/microservices/hopla && A=$(sh tools/token.sh alice)
F=$(echo "$A" | node -e "process.stdin.on('data', (d) => { const [h, p, s] = String(d).trim().split('.'); const c = JSON.parse(Buffer.from(p, 'base64url')); c.realm_access.roles = ['driver']; console.log([h, Buffer.from(JSON.stringify(c)).toString('base64url'), s].join('.')); })")
id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28700/rides/$id/complete -H 'apikey: passenger-app-key' -H "authorization: Bearer $F"
```

`201` : `alice` a terminé la course avec un jeton falsifié. La gateway lit le rôle dans le jeton, mais ne vérifie pas sa signature : elle compte sur Kong pour l'avoir fait.

> ⚖️ **Fermer la porte, ou vérifier partout ?** À l'étape 07, la gateway n'aura plus de port publié sur votre machine : il faudra passer par Kong. Mais un programme placé dans le même réseau qu'elle pourra toujours la joindre. En production, chaque service vérifie donc aussi la signature, avec la clé publique que Keycloak publie (bibliothèques Node.js `jose` ou `passport-jwt`), ou le réseau est cloisonné pour que seul Kong joigne la gateway. Les deux se combinent : la porte refuse tôt, chaque service vérifie ce qui le concerne.

> 💡 **OpenID Connect.** Keycloak parle **OpenID Connect**, le protocole standard de connexion : l'adresse des jetons en fait partie. Une vraie appli ne voit jamais le mot de passe : elle redirige l'utilisateur vers la page de connexion de Keycloak, qui la rappelle ensuite avec un code à échanger contre le jeton (le flux *authorization code*). Le plugin d'OpenID Connect de Kong, qui ferait cette redirection, est réservé à l'offre payante ; le plugin `jwt` utilisé ici est libre.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
A=$(sh tools/token.sh alice)
F=$(echo "$A" | node -e "process.stdin.on('data', (d) => { const [h, p, s] = String(d).trim().split('.'); const c = JSON.parse(Buffer.from(p, 'base64url')); c.realm_access.roles = ['driver']; console.log([h, Buffer.from(JSON.stringify(c)).toString('base64url'), s].join('.')); })")
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:28740/rides/x -H 'apikey: passenger-app-key' -H "authorization: Bearer $F")
[ "$code" = 401 ] || { echo "Par Kong, un jeton modifié reçoit $code au lieu de 401."; exit 1; }
echo "Par Kong, un jeton modifié est refusé."
```

## 05.6 - Committer

Enregistrez votre travail dans Git :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 05 : jetons Keycloak vérifiés par Kong, rôles par la gateway"
```

## Récap

- Un **fournisseur d'identité**, Keycloak, garde les comptes et délivre des **jetons** (JWT) **signés** : qui est l'utilisateur, ses **rôles**, l'expiration.
- Le contenu d'un jeton se **lit** par tous ; la **signature** empêche de le modifier : seule la clé privée de Keycloak la calcule, la clé publique la vérifie.
- **Kong** vérifie la signature et l'expiration à la porte (**401**) ; la **gateway** vérifie le rôle par un **garde** Nest (**403**).
- La **clé** dit quelle application appelle, le **jeton** quel utilisateur : les deux se combinent.

L'étape suivante donne à chaque service sa propre base de données.
