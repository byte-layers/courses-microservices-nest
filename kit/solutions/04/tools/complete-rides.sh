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
