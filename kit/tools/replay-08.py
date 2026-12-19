# -*- coding: utf-8 -*-
"""Rejoue l'étape 08 (facultative, Swarm) comme un apprenant, dans un HOME isolé : rattrapage de l'étape 07, application
Compose lancée, puis chaque exec et chaque verify du texte. Le geste à la main (08.3, les six services de l'application)
est joué en copiant le fichier de la solution. Si Docker est déjà en mode Swarm, le banc ne le quitte pas (08.6 non plus).
Usage : python3 kit/tools/replay-08.py <HOME de test>   (Node 24 et Docker)"""
import os, re, sys, shutil, subprocess, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/08')
HOME = os.path.abspath(sys.argv[1]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm'))
env.setdefault('DOCKER_CONFIG', os.path.expanduser('~/.docker'))
fails = 0
LAST = ''

def sh(cmd, timeout=1800, cwd=None):
    t = time.time(); p = subprocess.run(['bash', '-c', cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, timeout=timeout, cwd=cwd)
    return p.returncode, p.stdout.strip(), time.time() - t

def check(label, ok):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1
    if not ok and LAST: print('      | ' + '\n      | '.join(LAST.splitlines()[-15:]))

def teardown():
    sh('docker stack rm hopla-swarm >/dev/null 2>&1; until [ -z "$(docker ps -aq -f label=com.docker.stack.namespace=hopla-swarm)" ]; do sleep 2; done; '
       'for v in $(docker volume ls -q -f name=hopla-swarm_); do docker volume rm $v >/dev/null 2>&1; done', timeout=300)
    sh('docker compose -p hopla down -v --remove-orphans 2>/dev/null')

swarm_before = sh("docker info --format '{{.Swarm.LocalNodeState}}'")[1]
print('Swarm avant le banc :', swarm_before)
teardown()
c, out, _ = sh(f'HOPLA_DIR={HOPLA} sh {ROOT}/kit/catch-up.sh 07'); check('rattrapage 07', c == 0)
sh(f'cd {HOPLA} && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -qm "état 07"')
c, out, dt = sh('docker compose up -d --build --wait', cwd=HOPLA); check(f'application de l\'étape 07 lancée ({dt:.0f} s)', c == 0)

text = open(os.path.join(ROOT, 'hopla-microservices/.layers/08-facultatif-swarm.md'), encoding='utf-8').read()
sections = re.split(r'^## ', text, flags=re.M)[1:]
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
try:
    for sec in sections:
        title = sec.splitlines()[0]; num = title.split(' ')[0]; print('==', title)
        for m in FENCE.finditer(sec):
            kind, body = m[2], m[3]
            if kind == 'verify':
                if num == '08.3':
                    shutil.copy(os.path.join(SOL, 'compose.swarm.yaml'), os.path.join(HOPLA, 'compose.swarm.yaml'))
                    print('   (apprenant) écrit les six services de l\'application dans compose.swarm.yaml')
                c, out, dt = sh(body); check(f'verify {num} : {out.splitlines()[-1] if out else ""}', c == 0)
                if c: print('   ', out[-700:])
                continue
            c, out, dt = sh(body, cwd=HOPLA); LAST = out; print(f'   exec ({c}, {dt:.0f} s) :', out.splitlines()[-1][:160] if out else '')
            if c != 0: check(f'exec {num} : code {c}', False)
            if num == '08.4' and 'complete-rides' in body: check('3 courses par la pile Swarm', out.count(' 201 ') == 3)
            if num == '08.4' and 'service ps' in body: print('   ', out.replace('\n', '\n    ')[:600])
            if num == '08.5' and body.startswith('docker service logs'): first = re.findall(r'hopla-swarm_pricing\.\d$', out, re.M); check('un seul exemplaire de pricing fait les estimations (une connexion TCP)', len(re.findall(r'hopla-swarm_pricing\.\d$', out, re.M)) == 1)
            if num == '08.5' and 'docker rm -f' in body: check('exemplaire tué ; 3 courses à 201, estimations chez l\'autre exemplaire', out.count(' 201 ') == 3 and len(re.findall(r'hopla-swarm_pricing\.\d$', out, re.M)) == 1 and re.findall(r'hopla-swarm_pricing\.\d$', out, re.M) != first)
            if num == '08.5' and body.startswith('until'): check('exemplaire tué remplacé', '(137)' in out and 'Running' in out)
            if num == '08.6' and 'service update' in body: codes = dict((k, int(v)) for v, k in re.findall(r'(\d+) terminée : (\d+)', out)); check(f'courses pendant toute la mise à jour : {codes}, puis converged', set(codes) == {'201'} and codes['201'] >= 5 and 'converged' in out)
    c, out, _ = sh('git log --oneline -1', cwd=HOPLA); check(f'commit : {out}', 'Étape 08' in out)
    c, out, _ = sh(f'diff -r -x node_modules -x dist -x .git -x package-lock.json -x password.txt -x .swarm-created {SOL} {HOPLA}')
    check('le projet est identique à kit/solutions/08' + ('' if c == 0 else ' :\n' + out[:900]), c == 0)
    check('Swarm dans son état d\'avant le banc', sh("docker info --format '{{.Swarm.LocalNodeState}}'")[1] == swarm_before)
finally:
    teardown()
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)')
sys.exit(1 if fails else 0)
