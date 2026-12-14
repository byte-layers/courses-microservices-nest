# -*- coding: utf-8 -*-
"""Rejoue l'étape 05 comme un apprenant, dans un HOME isolé : rattrapage de l'étape 04 par kit/catch-up.sh, Kafka, Kong,
Consul et le topic, les trois services de l'étape 00 lancés sur la machine, puis chaque exec et chaque verify du texte,
dans l'ordre. Les gestes décrits sans bloc sont joués ici : Ctrl+C des services locaux (05.1), le Dockerfile à écrire
(05.3) et les trois services à écrire dans compose.yaml (05.4), copiés de kit/solutions/05.
Usage : python3 kit/tools/replay-05.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import os, re, sys, shutil, subprocess, time, socket
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/05')
HOME = os.path.abspath(sys.argv[1]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm'))
env.setdefault('DOCKER_CONFIG', os.path.expanduser('~/.docker'))
procs = {}; fails = 0
PORTS = {'pricing': 28712, 'rides': 28711, 'gateway': 28700}

def up(port):
    try: socket.create_connection(('127.0.0.1', port), 0.3).close(); return True
    except OSError: return False

def sh(cmd, timeout=1800, cwd=None):
    t = time.time(); p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, env=env, timeout=timeout, cwd=cwd)
    return p.returncode, (p.stdout + p.stderr).strip(), time.time() - t

def log(key): return os.path.join(HOME, key + '.log')
def logtext(key): return open(log(key), encoding='utf-8', errors='replace').read() if os.path.exists(log(key)) else ''

def stop(key):
    p = procs.pop(key, None)
    if p:
        try: os.killpg(p.pid, 2)
        except ProcessLookupError: pass
        p.wait()

def start(key, cmd):
    stop(key); open(log(key), 'w').close()
    procs[key] = subprocess.Popen(['bash', '-c', cmd], env=env, stdout=open(log(key), 'a'), stderr=subprocess.STDOUT, start_new_session=True, cwd=HOPLA)
    for _ in range(120):
        if up(PORTS[key]) and 'successfully started' in logtext(key): time.sleep(2); return True
        time.sleep(0.5)
    print('   !! ne démarre pas :', key, logtext(key)[-600:]); return False

def check(label, ok):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1

# Point de départ : le rattrapage de l'étape 04, ses conteneurs et le topic, les trois services sur la machine.
sh('docker compose -p hopla down -v --remove-orphans 2>/dev/null'); sh('docker rm -f pricing-test 2>/dev/null')
c, out, _ = sh(f'HOPLA_DIR={HOPLA} sh {ROOT}/kit/catch-up.sh 04'); check('rattrapage 04', c == 0)
sh('docker compose up -d', cwd=HOPLA); time.sleep(10)
c, out, _ = sh('docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --create --topic ride-events --partitions 3', cwd=HOPLA)
check('topic ride-events', c == 0)
sh(f'cd {HOPLA} && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -qm "état 04"')
for name in ('pricing', 'rides', 'gateway'):
    check(f'démarre {name}', start(name, f'npx nest start {name} --watch'))

text = open(os.path.join(ROOT, 'hopla-microservices/.layers/05-tout-en-conteneurs.md'), encoding='utf-8').read()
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
            if num == '05.1' and execs == 1:
                for k in list(procs): stop(k)
                print('   (apprenant) Ctrl+C dans les terminaux de pricing, rides et gateway')
            if num == '05.3' and execs == 1:
                shutil.copy(os.path.join(SOL, 'Dockerfile'), os.path.join(HOPLA, 'Dockerfile')); print('   (apprenant) écrit le Dockerfile avec ARG APP')
            if num == '05.4' and 'up -d --build' in body:
                shutil.copy(os.path.join(SOL, 'compose.yaml'), os.path.join(HOPLA, 'compose.yaml')); print('   (apprenant) écrit pricing, rides et gateway dans compose.yaml')
            c, out, dt = sh(body, cwd=HOPLA); print(f'   exec ({c}, {dt:.0f} s) :', out.splitlines()[-1][:160] if out else '')
            if c != 0: check(f'exec {num} n° {execs} réussit', False); print('   ', out[-900:])
            if num == '05.2' and 'tcp.mjs' in body: check('pricing répond depuis son conteneur', '"priceCents":730' in out)
            if num == '05.4' and '/complete' in body:
                check('course terminée et facturée', '"status":"completed"' in out and 'facture de la course' in out)
            if num == '05.5' and 'lookup' in body: check(f'trois adresses ({out.count("address")})', out.count('address') == 3)
            if num == '05.5' and 'for i in 1 2 3 4 5 6' in body and 'docker stop' not in body:
                who = set(re.findall(r'(pricing-\d)\s+\|.*estimation', out)); check(f'six estimations, un seul exemplaire ({who})', len(re.findall('estimation', out)) >= 6 and len(who) == 1)
            if num == '05.5' and 'docker stop' in body:
                codes = out.splitlines()[1].split() if out.count('\n') >= 1 else []
                who = set(re.findall(r'(pricing-\d)\s+\|.*estimation', out))
                check(f'six 201 après l\'arrêt ({codes}), servis par {who}', codes == ['201'] * 6 and len(who) == 1 and 'pricing-1' not in who)
    c, out, _ = sh('git log --oneline -1', cwd=HOPLA); check(f'commit : {out}', 'Étape 05' in out)
    c, out, _ = sh(f'diff -r -x node_modules -x dist -x .git -x package-lock.json {SOL} {HOPLA}')
    check('le projet est identique à kit/solutions/05' + ('' if c == 0 else ' :\n' + out[:900]), c == 0)
finally:
    for k in list(procs): stop(k)
    sh('docker rm -f pricing-test 2>/dev/null')
    sh('docker compose -p hopla down -v --remove-orphans 2>/dev/null', cwd=HOPLA if os.path.isdir(HOPLA) else None)
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)')
sys.exit(1 if fails else 0)
