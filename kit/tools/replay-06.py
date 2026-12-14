# -*- coding: utf-8 -*-
"""Rejoue l'étape 06 comme un apprenant, dans un HOME isolé : rattrapage de l'étape 05 par kit/catch-up.sh, toute
l'application lancée par Compose, puis chaque exec et chaque verify du texte, dans l'ordre. Le dépôt du cours est
relié à ~/byte-layers/microservices/course, d'où 06.1 copie realm.json. Les gestes décrits sans bloc sont joués ici :
le service keycloak ajouté à compose.yaml (06.1) et la configuration jwt de kong.yml (06.3), copiés de kit/solutions/06.
Usage : python3 kit/tools/replay-06.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import os, re, sys, shutil, subprocess, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/06')
HOME = os.path.abspath(sys.argv[1]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
os.makedirs(os.path.dirname(HOPLA)); os.symlink(ROOT, os.path.join(HOME, 'byte-layers/microservices/course'))
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm'))
env.setdefault('DOCKER_CONFIG', os.path.expanduser('~/.docker'))
fails = 0
phase = None

def sh(cmd, timeout=1800, cwd=None):
    t = time.time(); p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, env=env, timeout=timeout, cwd=cwd)
    return p.returncode, (p.stdout + p.stderr).strip(), time.time() - t

def check(label, ok):
    global fails, phase
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1

sh('docker compose -p hopla down -v --remove-orphans 2>/dev/null')
c, out, _ = sh(f'HOPLA_DIR={HOPLA} sh {ROOT}/kit/catch-up.sh 05'); check('rattrapage 05', c == 0)
sh(f'cd {HOPLA} && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -qm "état 05"')
c, out, dt = sh('docker compose up -d --build --wait', cwd=HOPLA); check(f'application de l\'étape 05 lancée ({dt:.0f} s)', c == 0)

text = open(os.path.join(ROOT, 'hopla-microservices/.layers/06-savoir-qui-appelle-keycloak.md'), encoding='utf-8').read()
sections = re.split(r'^## ', text, flags=re.M)[1:]
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
try:
    for sec in sections:
        title = sec.splitlines()[0]; num = title.split(' ')[0]; print('==', title)
        execs = 0
        for m in FENCE.finditer(sec):
            kind, body = m[2], m[3]
            if kind == 'verify':
                c, out, dt = sh(body); check(f'verify {num} : {out.splitlines()[-1] if out else ""}', c == 0)
                if c: print('   ', out[-700:])
                continue
            execs += 1
            if num == '06.1' and 'up -d keycloak' in body:
                shutil.copy(os.path.join(SOL, 'compose.yaml'), os.path.join(HOPLA, 'compose.yaml')); print('   (apprenant) ajoute le service keycloak à compose.yaml')
            if num == '06.3' and 'restart kong' in body:
                shutil.copy(os.path.join(SOL, 'ops/kong/kong.yml'), os.path.join(HOPLA, 'ops/kong/kong.yml')); print('   (apprenant) ajoute le plugin jwt et le consumer, colle la clé publique')
            if num == '06.1' and 'git clone' in body:
                body = '\n'.join(l for l in body.splitlines() if not l.startswith('if [ -e'))  # le dépôt du cours est relié, pas cloné
                print('   (banc) clone du dépôt du cours sauté : il est relié à ~/byte-layers/microservices/course')
            if num == '06.4' and body.strip().endswith('--wait gateway') and phase is not None:
                ctl = os.path.join(HOPLA, 'apps/gateway/src/rides.controller.ts'); code = open(ctl).read()
                widen = "@Roles('driver')" in code
                code = code.replace("@Roles('driver')", "@Roles('passenger', 'driver')") if widen else code.replace("@Post(':id/complete')\n  @Roles('passenger', 'driver')", "@Post(':id/complete')\n  @Roles('driver')")
                open(ctl, 'w').write(code); print('   (apprenant)', 'élargit' if widen else 'remet', 'la règle de la route complete'); phase = 'widen' if widen else 'restore'
            c, out, dt = sh(body, cwd=HOPLA); print(f'   exec ({c}, {dt:.0f} s) :', out.splitlines()[-1][:160] if out else '')
            if c != 0: check(f'exec {num} n° {execs} réussit', False); print('   ', out[-900:])
            if num == '06.2' and 'username=alice' in body: check('jeton d\'alice décodé, rôle passenger', "'passenger'" in out and 'alice' in out)
            if num == '06.3' and 'public_key' in body and False:
                pub = out.strip(); kong = open(os.path.join(SOL, 'ops/kong/kong.yml')).read().replace('\n', '').replace(' ', '')
                check('la clé publique affichée est celle de kong.yml', len(pub) > 300 and pub in kong)
            if num == '06.3' and body.startswith('curl') and '28740/rides' in body: check(f'401 sans jeton ({out[-3:]})', out.endswith('401'))
            if num == '06.3' and 'complete-rides' in body: check('outil : course terminée, 201', 'terminée : 201' in out)
            if num == '06.4' and 'alice :' in body: phase = 'ab'
            if num == '06.4' and 'alice :' in body: check('alice 403, bob 201', re.search(r'alice :\n.*403', out) is not None and re.search(r'bob :\n.*201', out) is not None)
            if num == '06.4' and body.startswith('A=$(') and 'alice :' not in body:
                if phase == 'widen': check('règle élargie : alice termine (201)', '"status":"completed"' in out and out.endswith(' 201'))
                else: check('règle remise : alice refusée (403)', 'rôle requis : driver' in out and out.endswith(' 403'))
            if num == '06.5': check('jeton modifié : Invalid signature, 401', 'Invalid signature' in out and out.endswith('401'))
    c, out, _ = sh('git log --oneline -1', cwd=HOPLA); check(f'commit : {out}', 'Étape 06' in out)
    c, out, _ = sh(f'diff -r -x node_modules -x dist -x .git -x package-lock.json {SOL} {HOPLA}')
    check('le projet est identique à kit/solutions/06' + ('' if c == 0 else ' :\n' + out[:900]), c == 0)
finally:
    sh('docker compose -p hopla down -v --remove-orphans 2>/dev/null', cwd=HOPLA if os.path.isdir(HOPLA) else None)
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)')
sys.exit(1 if fails else 0)
