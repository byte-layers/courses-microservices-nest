---
title: "06 - Savoir qui appelle : un jeton par utilisateur, vérifié à la porte avec Keycloak"
description: "Ajouter Keycloak, faire vérifier par Kong la signature des jetons, et par la gateway le rôle de l'utilisateur : 401 sans jeton valide, 403 sans le bon rôle."
---

Depuis l'étape 03, Kong laisse entrer une **application** qui présente sa clé : `passenger-app-key`, l'appli passager. Mais derrière une même appli, il y a des milliers d'utilisateurs, et Hopla ne sait pas **lequel** appelle : n'importe qui avec l'appli peut terminer une course, ce qui revient au chauffeur.

Il faut **authentifier l'utilisateur** : savoir qui il est, et ce qu'il a le droit de faire. On confie ce travail à un **fournisseur d'identité**, ici **Keycloak** : il garde les comptes et les mots de passe, et à la connexion il remet à l'utilisateur un **jeton** (*JWT*, *JSON Web Token*). Le jeton dit qui est l'utilisateur et quels **rôles** il a ; Keycloak le **signe** avec sa clé privée, et quiconque a la clé publique peut vérifier qu'il n'a pas été modifié.

```mermaid
flowchart LR
  U[alice, dans l'appli] -- "1. identifiant, mot de passe" --> KC[Keycloak]
  KC -- "2. jeton signé" --> U
  U -- "3. clé de l'appli + jeton" --> K[kong]
  K -- "4. signature vérifiée" --> G[gateway]
  G -- "5. rôle vérifié" --> R[rides]
```

Le travail se partage en deux : **Kong** vérifie, à la porte, que le jeton est signé par Keycloak et pas expiré (**401** sinon) ; la **gateway** lit le rôle et refuse une route qui n'est pas pour lui (**403**). La clé de l'appli reste : elle dit **quelle application** appelle, le jeton dit **quel utilisateur**.

**Cette étape est donnée** : Keycloak arrive avec ses comptes, et le code est fourni. Vous l'expérimentez (🧪), et vous recopiez vous-même la clé publique de Keycloak dans la configuration de Kong (06.3).

Vous partez de votre projet de fin d'étape 05, l'application lancée par `docker compose up -d`. Pour repartir de l'état fourni : `sh ~/byte-layers/microservices/course/kit/catch-up.sh 05` (voir l'introduction du lab).

## 06.1 - Lancer Keycloak avec les comptes de Hopla

<!-- goal: run -->

Keycloak range ses comptes dans un **realm** : un espace isolé, avec ses utilisateurs, ses rôles et ses applications clientes. Celui de Hopla est fourni, prêt à importer. Copiez-le depuis le dépôt du cours :

```exec
cd ~/byte-layers/microservices/hopla && mkdir -p ops/keycloak && cp ~/byte-layers/microservices/course/kit/solutions/06/ops/keycloak/realm.json ops/keycloak/
```

| Dans `realm.json` | Rôle |
|---|---|
| `"realm": "hopla"` | le nom du realm |
| `roles` : `passenger`, `driver` | les deux rôles : passager, chauffeur |
| `users` : `alice`, `bob` | deux comptes de test, mot de passe identique à l'identifiant ; `alice` a le rôle `passenger`, `bob` le rôle `driver` |
| `clients` : `hopla-app` | l'application qui demande des jetons ; `directAccessGrantsEnabled` lui permet d'envoyer identifiant et mot de passe directement, ce qui suffit pour un `curl` |
| `components` : `hopla-rsa` | la **paire de clés** qui signe les jetons, fixée dans le fichier pour que la clé publique ne change pas d'un lancement à l'autre |

> ⚠️ **Une clé privée dans un fichier, pour le lab seulement.** En vrai, Keycloak génère ses clés et les garde ; une clé privée ne se commite jamais.

Ajoutez le service `keycloak` à `compose.yaml`, dans `services:`, après `kong` (et avant la section `volumes:` de fin de fichier) :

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

## 06.2 - Obtenir un jeton et le lire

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
| `iss` | l'émetteur : `http://localhost:28760/realms/hopla`, l'adresse de `KC_HOSTNAME` |
| `preferred_username` | l'utilisateur : `alice` |
| `realm_access.roles` | ses rôles : `[ 'passenger' ]` |
| `iat`, `exp` | l'heure d'émission et l'heure d'expiration, en secondes : le jeton vaut 5 minutes |

Lisible ne veut pas dire modifiable : la **signature** couvre l'en-tête et le contenu. Changer un seul caractère du contenu rend la signature fausse, et seul Keycloak, qui a la clé privée, peut en calculer une juste.

> 💡 **Le jeton expire après 5 minutes.** Chaque bloc de la suite en redemande un.

```verify
r=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=alice -d password=alice)
echo "$r" | grep -q access_token || { echo "Keycloak ne délivre pas de jeton à alice : $r"; exit 1; }
echo "Keycloak délivre un jeton à alice."
```

📖 [La structure d'un JWT](https://jwt.io/introduction).

## 06.3 - À compléter : faire vérifier le jeton par Kong

<!-- goal: secure, configure -->

Kong doit refuser une requête sans jeton valide. Son plugin **`jwt`** vérifie la signature et l'expiration ; il lui faut la **clé publique** de Keycloak, et de quoi reconnaître l'émetteur. Dans `ops/kong/kong.yml`, ajoutez le plugin sous celui de `key-auth`, dans `plugins:` du service `hopla-gateway` :

```yaml
      - name: jwt
        config:
          key_claim_name: iss
          claims_to_verify:
            - exp
```

Puis, à la fin du fichier, dans `consumers:`, un consumer pour Keycloak :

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
| `key_claim_name: iss` | chercher, dans le jeton, le champ `iss` : sa valeur désigne la clé qui doit avoir signé |
| `claims_to_verify: [exp]` | refuser un jeton expiré |
| `key`, dans `jwt_secrets` | la valeur attendue dans `iss` : l'émetteur de Keycloak |
| `algorithm: RS256` | une signature RSA : vérifiée avec la clé publique |
| `rsa_public_key` | la clé publique de Keycloak, entre ses deux lignes d'en-tête |

🚧 **À compléter** : remplacez `____` par la clé publique du realm. Keycloak la publie à l'adresse du realm, dans le champ `public_key` :

```exec
curl -s http://127.0.0.1:28760/realms/hopla | node -e "process.stdin.on('data', (d) => console.log(JSON.parse(d).public_key))"
```

```hint
La clé tient sur une seule ligne : collez-la à la place de `____`, avec la même indentation que les lignes `-----BEGIN…` et `-----END…`. Le texte qui suit `rsa_public_key: |` est un bloc YAML : chaque ligne garde les espaces du début.
```

Kong lit `kong.yml` au démarrage : redémarrez-le, puis attendez qu'il réponde de nouveau, quelques secondes.

```exec
cd ~/byte-layers/microservices/hopla && docker compose restart kong && until curl -s -o /dev/null http://127.0.0.1:28740; do sleep 1; done && echo "Kong répond"
```

🧪 Demandez une course comme à l'étape 05, avec la clé de l'appli mais **sans jeton** :

```exec
curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}'
```

`401` : la clé ne suffit plus. Kong n'a même pas transmis la requête à la gateway.

L'outil `tools/complete-rides.sh` doit maintenant présenter un jeton. Le bloc suivant le réécrit : `alice` demande la course avec l'appli passager, `bob`, chauffeur, la termine avec l'appli chauffeur.

```exec
cd ~/byte-layers/microservices/hopla && cat > tools/complete-rides.sh <<'EOF'
#!/bin/sh
# Crée puis termine N courses par Kong (une par défaut), et affiche le temps de chaque fin de course.
# alice (passagère) demande la course avec l'appli passager, bob (chauffeur) la termine avec l'appli chauffeur.
# Usage : sh tools/complete-rides.sh [N]
KONG=http://127.0.0.1:28740
token() {
  curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token \
    -d grant_type=password -d client_id=hopla-app -d username="$1" -d password="$1" \
    | node -pe 'JSON.parse(require("fs").readFileSync(0)).access_token'
}
A=$(token alice)
B=$(token bob)
for i in $(seq 1 "${1:-1}"); do
  ID=$(curl -s -X POST "$KONG/rides" -H 'apikey: passenger-app-key' -H "Authorization: Bearer $A" -H 'Content-Type: application/json' \
    -d '{"riderId":"r-42","pickup":"Capitole","dropoff":"Gare Matabiau","distanceKm":8}' \
    | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
  curl -s -o /dev/null -w "course $ID terminée : %{http_code} en %{time_total} s\n" -X POST "$KONG/rides/$ID/complete" -H 'apikey: driver-app-key' -H "Authorization: Bearer $B"
done
EOF
sh tools/complete-rides.sh
```

`course … terminée : 201` : avec un jeton valide, tout passe.

```verify
cd ~/byte-layers/microservices/hopla || exit 1
grep -q 'name: jwt' ops/kong/kong.yml || { echo "kong.yml n'a pas de plugin jwt."; exit 1; }
grep -q '____' ops/kong/kong.yml && { echo "kong.yml contient encore ____ : collez la clé publique."; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
[ "$code" = 401 ] || { echo "Sans jeton, Kong répond $code au lieu de 401 : Kong a-t-il redémarré ? (docker compose logs kong)"; exit 1; }
A=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=alice -d password=alice | node -e "process.stdin.on('data', (d) => process.stdout.write(JSON.parse(d).access_token))")
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}')
[ "$code" = 201 ] || { echo "Avec le jeton d'alice, Kong répond $code au lieu de 201 : la clé publique est-elle complète, sur une ligne ?"; exit 1; }
echo "Kong refuse les requêtes sans jeton et accepte celles d'alice."
```

📖 [Le plugin JWT de Kong](https://developer.konghq.com/plugins/jwt/).

## 06.4 - Faire vérifier le rôle par la gateway

<!-- goal: secure, implement -->

Kong sait que le jeton est authentique, pas ce que la route demande : c'est la gateway qui connaît ses routes. Une course se demande en passager, se termine en chauffeur. Dans Nest, ce contrôle est un **garde** (*guard*) : une classe que Nest appelle avant la méthode du contrôleur, et qui laisse passer ou lève une exception.

Le bloc suivant écrit le garde `RolesGuard` et le décorateur `@Roles`, puis les pose sur le contrôleur de la gateway :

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
cat > apps/gateway/src/rides.controller.ts <<'EOF'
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
EOF
```

| Élément | Rôle |
|---|---|
| `SetMetadata('roles', roles)` | attacher à une méthode la liste des rôles permis ; `@Roles('driver')` est un raccourci |
| `Reflector` | relire, dans le garde, la liste attachée à la méthode appelée |
| `headers.authorization` | l'en-tête `Authorization: Bearer <jeton>` que Kong a laissé passer |
| `Buffer.from(payload, 'base64url')` | décoder le contenu du jeton, comme en 06.2 |
| `ForbiddenException` | répondre **403** : on sait qui vous êtes, ce n'est pas pour vous |
| `@UseGuards(RolesGuard)` | appliquer le garde à toutes les routes du contrôleur |

Reconstruisez l'image de la gateway et relancez-la :

```exec
cd ~/byte-layers/microservices/hopla && docker compose up -d --build --wait gateway
```

🧪 `alice` demande une course, puis essaie de la terminer ; `bob`, chauffeur, termine ensuite la même course depuis l'appli chauffeur, avec sa clé `driver-app-key` :

```exec
A=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=alice -d password=alice | node -e "process.stdin.on('data', (d) => process.stdout.write(JSON.parse(d).access_token))"); B=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=bob -d password=bob | node -e "process.stdin.on('data', (d) => process.stdout.write(JSON.parse(d).access_token))"); id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id'); echo "course $id"; echo "alice :"; curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: passenger-app-key' -H "authorization: Bearer $A"; echo "bob :"; curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: driver-app-key' -H "authorization: Bearer $B"
```

Pour `alice`, `403` : « rôle requis : driver ; rôles du jeton : passenger ». Le jeton est valide, Kong l'a laissé passer ; la gateway refuse. Pour `bob`, `201`, et la course est `completed`.

```verify
A=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=alice -d password=alice | node -e "process.stdin.on('data', (d) => process.stdout.write(JSON.parse(d).access_token))"); B=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=bob -d password=bob | node -e "process.stdin.on('data', (d) => process.stdout.write(JSON.parse(d).access_token))")
id=$(curl -s -X POST http://127.0.0.1:28740/rides -H 'apikey: passenger-app-key' -H "authorization: Bearer $A" -H 'content-type: application/json' -d '{"riderId":"r1","pickup":"Gare","dropoff":"Capitole","distanceKm":4}' | node -pe 'JSON.parse(require("fs").readFileSync(0)).id')
[ -n "$id" ] || { echo "alice ne peut pas demander de course."; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: passenger-app-key' -H "authorization: Bearer $A")
[ "$code" = 403 ] || { echo "alice termine une course avec le code $code au lieu de 403 : la gateway a-t-elle été reconstruite ? (docker compose up -d --build gateway)"; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:28740/rides/$id/complete -H 'apikey: driver-app-key' -H "authorization: Bearer $B")
[ "$code" = 201 ] || { echo "bob termine la course avec le code $code au lieu de 201."; exit 1; }
echo "Le passager demande, le chauffeur termine."
```

📖 [Les gardes de Nest](https://docs.nestjs.com/guards).

## 06.5 - Modifier le jeton 🧪

<!-- goal: observe -->

Le contenu du jeton est lisible : `alice` peut-elle s'y écrire le rôle `driver` ? Le bloc suivant prend son jeton, remplace ses rôles par `driver` dans le contenu, garde la signature d'origine, et essaie de terminer une course (l'identifiant `x` suffit : on regarde qui refuse) :

```exec
A=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=alice -d password=alice | node -e "process.stdin.on('data', (d) => process.stdout.write(JSON.parse(d).access_token))"); F=$(echo "$A" | node -e "process.stdin.on('data', (d) => { const [h, p, s] = String(d).trim().split('.'); const c = JSON.parse(Buffer.from(p, 'base64url')); c.realm_access.roles = ['driver']; console.log([h, Buffer.from(JSON.stringify(c)).toString('base64url'), s].join('.')); })"); curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:28740/rides/x/complete -H 'apikey: passenger-app-key' -H "authorization: Bearer $F"
```

`401` « Invalid signature » : le contenu a changé, la signature ne correspond plus. Kong l'a vu avant la gateway.

> ⚖️ **La gateway lit le jeton sans vérifier sa signature.** Elle fait confiance à Kong, et elle peut : depuis l'étape 05, la gateway n'est joignable que par Kong, dans le réseau Compose. Si un service est joignable par un autre chemin, il doit vérifier lui-même la signature, avec la clé publique que Keycloak publie (bibliothèques `jose` ou `passport-jwt`). Les deux se combinent : la porte refuse tôt, chaque service vérifie ce qui le concerne.

> 💡 **OpenID Connect.** Keycloak parle **OpenID Connect**, le protocole standard de connexion : l'adresse des jetons en fait partie. Une vraie appli n'envoie pas le mot de passe à elle-même : elle redirige l'utilisateur vers la page de connexion de Keycloak (*authorization code flow*). Le plugin d'OpenID Connect de Kong, qui ferait cette redirection, est réservé à l'offre payante ; le plugin `jwt` utilisé ici est libre.

```verify
A=$(curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token -d grant_type=password -d client_id=hopla-app -d username=alice -d password=alice | node -e "process.stdin.on('data', (d) => process.stdout.write(JSON.parse(d).access_token))"); F=$(echo "$A" | node -e "process.stdin.on('data', (d) => { const [h, p, s] = String(d).trim().split('.'); const c = JSON.parse(Buffer.from(p, 'base64url')); c.realm_access.roles = ['driver']; console.log([h, Buffer.from(JSON.stringify(c)).toString('base64url'), s].join('.')); })")
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:28740/rides/x -H 'apikey: passenger-app-key' -H "authorization: Bearer $F")
[ "$code" = 401 ] || { echo "Un jeton modifié reçoit $code au lieu de 401."; exit 1; }
echo "Un jeton modifié est refusé."
```

## 06.6 - Committer

Enregistrez votre travail dans Git :

```exec
cd ~/byte-layers/microservices/hopla && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -q -m "Étape 06 : jetons Keycloak vérifiés par Kong, rôles par la gateway"
```

## Récap

- Un **fournisseur d'identité**, Keycloak, garde les comptes et délivre des **jetons** (JWT) **signés** : qui est l'utilisateur, ses **rôles**, l'expiration.
- Le contenu d'un jeton se **lit** par tous ; la **signature** empêche de le modifier : seule la clé privée de Keycloak la calcule, la clé publique la vérifie.
- **Kong** vérifie la signature et l'expiration à la porte (**401**) ; la **gateway** vérifie le rôle par un **garde** Nest (**403**).
- La **clé** dit quelle application appelle, le **jeton** quel utilisateur : les deux se combinent.

L'étape suivante donne à chaque service sa propre base de données.
