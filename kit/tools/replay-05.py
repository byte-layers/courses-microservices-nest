# -*- coding: utf-8 -*-
"""Rejoue l'étape 05 comme un apprenant (voir bench.py). Gestes sans bloc joués ici : le service keycloak de compose.yaml (05.1),
la configuration jwt de kong.yml (05.3) et la règle @Roles (05.4), copiés de kit/solutions/05.
Usage : python3 kit/tools/replay-05.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import time
from bench import Bench
b = Bench('05', '04'); b.infra()
for s in ('pricing', 'rides'): b.start(s, f'npx nest start {s} --env-file config/local.env')
b.start('gateway', 'npx nest start gateway --watch')
tries = []

def before(num, n, body):
    if 'git clone' in body: print('   (banc) clone sauté : le dépôt du cours est relié à ~/byte-layers/microservices/course'); return 'skip'
    if 'up -d keycloak' in body: b.copy('compose.yaml', 'ajoute le service keycloak')
    if 'kong reload' in body: b.copy('ops/kong/kong.yml', 'ajoute le plugin jwt et le consumer, colle la clé publique')
    if num == '05.4' and '/complete' in body and len(tries) == 1 and '<<' not in body:
        b.copy('apps/gateway/src/rides.controller.ts', "écrit @Roles('driver')"); time.sleep(8)

def after(num, n, body, out):
    if 'kong reload' in body: time.sleep(2)  # Kong applique le fichier rechargé une seconde plus tard environ
    if num == '05.2' and 'username=alice' in body and '<<' not in body: b.check("jeton d'alice décodé", "'passenger'" in out and 'alice' in out, out)
    if num == '05.2' and 'token.sh bob' in body: b.check('rôle de bob', "'driver'" in out, out)
    if num == '05.3' and body.startswith('curl'): b.check('401 sans jeton', out.endswith('401'), out)
    if num == '05.3' and body.strip().endswith('complete-rides.sh'): b.check('outil : 201', 'terminée : 201' in out, out)
    if num == '05.4' and '<<' in body: time.sleep(6)  # la gateway en --watch redémarre
    if num == '05.4' and '/complete' in body and '<<' not in body:
        tries.append(out); want = ['201', '403', '201'][len(tries) - 1]; b.check(f'essai {len(tries)} : {want}', out.endswith(want), out)
    if num == '05.5' and '28740/rides/$id' in body: b.check('jeton falsifié par Kong : 401', 'Invalid signature' in out and out.endswith('401'), out)
    if num == '05.5' and '28700/rides/$id' in body: b.check('jeton falsifié sur la gateway : 201', out.endswith('201'), out)

b.run('05-savoir-qui-appelle-keycloak.md', 'Étape 05', before, after)
