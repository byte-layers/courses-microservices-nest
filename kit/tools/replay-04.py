# -*- coding: utf-8 -*-
"""Rejoue l'étape 04 comme un apprenant (voir bench.py). Gestes sans bloc joués ici : Ctrl+C et relance du second pricing
(04.5, 04.7), les ____ de 04.6 (main.ts de kit/solutions/04) et la relance de rides.
Avec HOPLA_CAPTURES=<dossier>, prend aussi les captures de Consul (captures-04.cjs, Playwright par NODE_PATH).
Usage : python3 kit/tools/replay-04.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import json, os, re, time, urllib.request
from bench import Bench, ROOT
b = Bench('04', '03'); b.infra()
for s in ('pricing', 'rides', 'gateway'): b.start(s, f'npx nest start {s} --watch')
CAPTURES = os.environ.get('HOPLA_CAPTURES')
RIDES = 'npx nest start rides --watch --env-file config/local.env'
PRICING2 = 'PRICING_PORT=28713 node --env-file=config/local.env dist/apps/pricing/main.js'
mark = {}

def capture(*names):
    for n in names if CAPTURES else ():
        c, out, _ = b.sh(f'node {ROOT}/kit/tools/captures-04.cjs {n} {CAPTURES}'); b.check(f'capture {n}', c == 0, out)

def consul(path): return json.load(urllib.request.urlopen('http://127.0.0.1:28750' + path))
def passing(name): return sorted(e['Service']['ID'] for e in consul(f'/v1/health/service/{name}?passing'))

def wait_passing(name, ids):
    for _ in range(30):
        if passing(name) == sorted(ids): return True
        time.sleep(1)
    return False

def estimations(key): return len(re.findall(r'estimation de 4 km sur le port', b.log(key)))

def before(num, n, body):
    if num == '04.5' and n == 1:
        b.stop('pricing2'); time.sleep(1); b.check('Ctrl+C : pricing-28713 désinscrit aussitôt', passing('pricing') == ['pricing-28712'])
    if num == '04.5' and 'kill -9' in body:
        b.start('pricing2', PRICING2); b.check('de nouveau deux pricing', wait_passing('pricing', ['pricing-28712', 'pricing-28713']))
    if num == '04.7' and n == 4: b.stop('pricing2')
    if 'for i in 1 2 3 4' in body: mark.update(one=estimations('pricing'), two=estimations('pricing2'))

def after(num, n, body, out):
    if 'docker compose up -d' in body:
        for _ in range(30):
            try: consul('/v1/status/leader'); break
            except Exception: time.sleep(1)
    if '<<' not in body and ('nest start' in body or 'PRICING_PORT=28713' in body):
        mode = 'Consul : http://127.0.0.1:28750' if '--env-file' in body else 'sans Consul : adresse fixe'
        b.check(f'journal : {mode}', mode in out)
    if 'PRICING_PORT=28713' in body:
        b.check('Consul : deux pricing', wait_passing('pricing', ['pricing-28712', 'pricing-28713']))
        if num == '04.3': capture('services', 'pricing')
    if num == '04.7' and n == 2: b.check('rides a disparu de Consul', passing('rides') == [])
    if 'for i in 1 2 3 4' in body:
        one, two = estimations('pricing') - mark['one'], estimations('pricing2') - mark['two']
        b.check('quatre courses créées', out.count('"status":"requested"') == 4, out)
        want = (2, 2) if num == '04.4' else (4, 0)
        b.check(f'estimations : {one} sur 28712, {two} sur 28713, attendu {want}', (one, max(two, 0)) == want)
    if num == '04.5' and 'kill -9' in body: b.stop('pricing2')
    if num == '04.5' and 'seq 1 15' in body:
        codes = out.split(); b.check(f"des 503 d'abord, puis que des 201 ({out})", '503' in codes[:10] and codes[-4:] == ['201'] * 4); capture('critical')

# 04.6 n'a pas d'exec : l'apprenant complète main.ts puis relance rides, avant le verify de la section.
_sh = b.sh
def sh(cmd, *a, **k):
    if 'Il reste des ____ dans apps/rides/src/main.ts' in cmd: b.copy('apps/rides/src/main.ts', 'complète main.ts, relance rides'); b.start('rides', RIDES)
    return _sh(cmd, *a, **k)
b.sh = sh
b.run('04-trouver-les-services-consul.md', 'Étape 04', before, after)
