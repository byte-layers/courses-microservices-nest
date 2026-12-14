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
