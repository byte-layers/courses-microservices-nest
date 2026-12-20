# -*- coding: utf-8 -*-
"""Rejoue l'étape 07 comme un apprenant (voir bench.py). Gestes sans bloc joués ici : le Dockerfile (07.3) et les trois services de
compose.yaml (07.4), copiés de kit/solutions/07 ; la ligne de journal modifiée en 07.8. Vérifie que apps/ et libs/ ne changent pas.
Usage : python3 kit/tools/replay-07.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import os, re, time
from bench import Bench
b = Bench('07', '06'); b.infra()

def who(out): return set(re.findall(r'(pricing-\d)\s+\|.*estimation', out))

def before(num, n, body):
    if 'hopla-debut' in body and 'date' in body: time.sleep(2)  # le banc va plus vite qu'un apprenant : changer de seconde
    if num == '07.3' and 'docker build' in body: b.copy('Dockerfile', 'écrit le Dockerfile avec ARG APP')
    if num == '07.4' and 'up -d --build' in body: b.copy('compose.yaml', 'écrit pricing, rides et gateway')
    if num == '07.8' and 'logs -f' in body:
        p = os.path.join(b.hopla, 'apps/pricing/src/pricing.controller.ts'); t = open(p).read(); open(p, 'w').write(t.replace('estimation de', 'estimation en dev de'))
        ok = False
        for _ in range(10):
            time.sleep(5); b.sh('sh tools/complete-rides.sh', cwd=b.hopla); out = b.sh('docker compose logs pricing', cwd=b.hopla)[1]
            if 'estimation en dev de' in out: ok = True; break
        b.check('fichier enregistré : pricing redémarre dans son conteneur', ok, out); return 'skip'

def after(num, n, body, out):
    if 'tcp.mjs' in body: b.check('pricing répond depuis son conteneur', '"priceCents":730' in out, out)
    if num == '07.4' and 'complete-rides' in body:
        b.check('course terminée et facturée', 'terminée : 201' in out and 'facture de la course' in out, out)
        c, o, _ = b.sh('git status --porcelain apps libs', cwd=b.hopla); b.check('apps/ et libs/ inchangés', o == '', o)
        o = b.sh('docker compose logs rides pricing', cwd=b.hopla)[1]; b.check('journal : sans Consul', o.count('sans Consul : adresse fixe') >= 2, o)
    if 'lookup' in body: b.check('trois adresses', out.count('address') == 3, out)
    if 'for i in 1 2 3 4 5 6' in body: b.check('six 201', out.split() == ['201'] * 6, out)
    if num == '07.5' and 'grep estimation' in body: b.check(f'un seul exemplaire ({who(out)})', len(who(out)) == 1 and ('hopla-debut' not in body or 'pricing-1' not in who(out)), out)

b.run('07-tout-en-conteneurs.md', 'Étape 07', before, after, optional=('07.8',))
