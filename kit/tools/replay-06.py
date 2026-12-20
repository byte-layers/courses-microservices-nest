# -*- coding: utf-8 -*-
"""Rejoue l'étape 06 comme un apprenant (voir bench.py). Des courses sont terminées avant l'étape, pour que le premier rejeu du
topic ajoute l'historique, comme chez un apprenant qui a suivi les étapes 02 à 05.
Usage : python3 kit/tools/replay-06.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import re, time
from bench import Bench
b = Bench('06', '05'); b.infra()
b.sh('until curl -sf -o /dev/null http://127.0.0.1:28760/realms/hopla; do sleep 2; done')
for s in ('pricing', 'rides'): b.start(s, f'npx nest start {s} --env-file config/local.env')
b.start('gateway', 'npx nest start gateway')
b.start('analytics', 'npx nest start analytics'); time.sleep(5)  # le groupe prend une position, comme depuis l'étape 02
c, out, _ = b.sh('sh tools/complete-rides.sh 2', cwd=b.hopla); b.check('historique : deux courses terminées', out.count('201') == 2, out)
time.sleep(5); b.stop('analytics')
totals = []

def total():
    t = re.findall(r"(\d+) course\(s\), chiffre d'affaires ([\d.]+) €", b.log('analytics')); return t[-1] if t else None

def before(num, n, body):
    if 'reset-offsets' in body: time.sleep(5); totals.append(total()); b.stop('analytics'); time.sleep(2)

def after(num, n, body, out):
    if '28740/rides/$(cat' in body:
        want = '404' if num == '06.1' else '200'; b.check(f'course redemandée après redémarrage : {want}', out.endswith(want), out)
    if num == '06.2' and '-d invoicing' in body:
        b.check('rides ne peut pas ouvrir la base invoicing', 'permission denied for database "invoicing"' in out, out)
        c2, o2, _ = b.sh(body.replace('-d invoicing', '-d rides'), cwd=b.hopla); b.check('rides se connecte à sa base', c2 == 0, o2)
    if num == '06.6' and 'insert into invoices' in body:
        c2, o2, _ = b.sh(body.rstrip().rstrip("'") + " on conflict (ride_id) do nothing'", cwd=b.hopla)
        b.check('facture en double refusée, puis ignorée', 'invoices_pkey' in out and 'INSERT 0 0' in o2, o2)
    if num == '06.6' and 'nest start analytics' in body:
        time.sleep(10); t = total(); b.check(f'premier rejeu : {totals[-1]} puis {t}', t is not None and int(t[0]) > int(totals[-1][0]))
        # « Recommencez » : second rejeu, sans bloc
        b.stop('analytics'); time.sleep(2)
        b.sh('docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9094 --group analytics --reset-offsets --to-earliest --topic ride-events --execute', cwd=b.hopla)
        b.start('analytics', body); time.sleep(10); b.check(f'second rejeu : {t} puis {total()}', total() == t)

def expect_fail(num, body): return (num == '06.2' and '-d invoicing' in body) or 'insert into invoices' in body

b.run('06-une-base-par-service.md', 'Étape 06', before, after, expect_fail)
