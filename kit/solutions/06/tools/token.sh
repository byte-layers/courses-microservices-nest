#!/bin/sh
# Demande à Keycloak un jeton pour un utilisateur du realm hopla, et l'affiche. Mot de passe : l'identifiant, comme dans realm.json.
# Usage : sh tools/token.sh alice
curl -s -X POST http://127.0.0.1:28760/realms/hopla/protocol/openid-connect/token \
  -d grant_type=password -d client_id=hopla-app -d username="$1" -d password="$1" \
  | node -pe 'JSON.parse(require("fs").readFileSync(0)).access_token'
