# -*- coding: utf-8 -*-
"""Rejoue l'étape 03 comme un apprenant, dans un HOME isolé : rattrapage de l'étape 02 par kit/catch-up.sh, Kafka et
son topic, les trois services de l'étape 00, puis chaque exec et chaque verify du texte, dans l'ordre. Les gestes
décrits sans bloc sont joués ici : l'expérience « changer le quota » (5 → 2, puis retour à 5) et le bloc à compléter de
03.5 (kong.yml de kit/solutions/03). Avec HOPLA_CAPTURES=<dossier>, prend aussi les captures de Kong Manager
(kit/tools/captures-03.cjs, Playwright trouvé par NODE_PATH).
Usage : python3 kit/tools/replay-03.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import os, re, sys, shutil, subprocess, time, socket, datetime
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/03')
HOME = os.path.abspath(sys.argv[1]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
KONG = os.path.join(HOPLA, 'ops/kong/kong.yml')
CAPTURES = os.environ.get('HOPLA_CAPTURES')
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm'))
env.setdefault('DOCKER_CONFIG', os.path.expanduser('~/.docker'))  # Docker garde sa configuration hors du HOME isolé
env.setdefault('PLAYWRIGHT_BROWSERS_PATH', os.path.expanduser('~/Library/Caches/ms-playwright'))
procs = {}; fails = 0
PORTS = {'pricing': 28712, 'rides': 28711, 'gateway': 28700}

def up(port):
    try: socket.create_connection(('127.0.0.1', port), 0.3).close(); return True
    except OSError: return False

def sh(cmd, timeout=600, cwd=None):
    t = time.time(); p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, env=env, timeout=timeout, cwd=cwd)
    return p.returncode, (p.stdout + p.stderr).strip(), time.time() - t

def log(key): return os.path.join(HOME, re.sub(r'\W+', '-', key) + '.log')
def logtext(key): return open(log(key), encoding='utf-8', errors='replace').read() if os.path.exists(log(key)) else ''

def stop(key):
    p = procs.pop(key, None)
    if p: os.killpg(p.pid, 2); p.wait()  # Ctrl+C

def start(key, cmd):
    stop(key); open(log(key), 'w').close()
    procs[key] = subprocess.Popen(['bash', '-c', cmd], env=env, stdout=open(log(key), 'a'), stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(120):
        if (key in PORTS and up(PORTS[key])) or 'successfully started' in logtext(key): time.sleep(1); return True
        time.sleep(0.5)
    print('   !! ne démarre pas :', key, logtext(key)[-400:]); return False

def check(label, ok):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1

def capture(*names):
    if not CAPTURES: return
    for n in names:
        c, out, _ = sh(f'node {ROOT}/kit/tools/captures-03.cjs {n} {CAPTURES}'); check(f'capture {n}', c == 0)
        if c: print('   ', out[-400:])

def fresh_minute():
    """Une rafale de quota doit tenir dans une même minute : on attend le début de la suivante si elle est entamée."""
    s = datetime.datetime.now().second
    if s > 45: time.sleep(62 - s)

def wait_kong():
    for _ in range(60):
        if up(28740): time.sleep(2); return True
        time.sleep(1)
    return False

# Point de départ : le rattrapage de l'étape 02, Kafka et son topic, et les trois services de l'étape 00.
sh('docker compose -p hopla down -v 2>/dev/null')
c, out, _ = sh(f'HOPLA_DIR={HOPLA} sh {ROOT}/kit/catch-up.sh 02'); check('rattrapage 02', c == 0)
sh('docker compose up -d', cwd=HOPLA); time.sleep(8)
c, out, _ = sh('docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --create --topic ride-events --partitions 3', cwd=HOPLA)
check('topic ride-events', c == 0)
for name in ('pricing', 'rides', 'gateway'):
    check(f'démarre {name}', start(name, f'cd {HOPLA} && npx nest start {name} --watch'))

text = open(os.path.join(ROOT, 'hopla-microservices/.layers/03-une-porte-d-entree-kong.md'), encoding='utf-8').read()
sections = re.split(r'^## ', text, flags=re.M)[1:]
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
cmds = {}
try:
    for sec in sections:
        title = sec.splitlines()[0]; num = title.split(' ')[0]; print('==', title)
        execs = 0
        for m in FENCE.finditer(sec):
            kind, body = m[2], m[3]
            if kind == 'verify':
                c, out, dt = sh(body); check(f'verify {num} : {out.splitlines()[-1] if out else ""}', c == 0)
                continue
            execs += 1
            if num == '03.3' and execs == 2: fresh_minute()
            if num == '03.3' and body.strip().endswith('kong reload') and 'cat >' not in body:
                # 🧪 Changer le quota : l'apprenant passe minute: 5 à 2 pour Acme, recharge, attend la minute suivante.
                s = open(KONG).read(); open(KONG, 'w').write(s.replace('minute: 5', 'minute: 2'))
                print('   (apprenant) quota d\'Acme : 5 → 2')
            if num == '03.5' and 'config parse' in body:
                shutil.copy(os.path.join(SOL, 'ops/kong/kong.yml'), KONG); print('   (apprenant) complète kong.yml : driver-app')
            c, out, dt = sh(body, cwd=HOPLA); print(f'   exec ({c}, {dt:.1f} s) :', out.splitlines()[0][:150] if out else '')
            if 'kong reload' in body: time.sleep(2)  # Kong applique le fichier rechargé une seconde plus tard environ
            if c != 0: check(f'exec {num} n° {execs} réussit', False)
            if 'docker compose up -d' in body: check('Kong écoute sur 28740', wait_kong())
            if num == '03.1' and execs == 3:
                check('201 par Kong, avec Via kong', out.startswith('HTTP/1.1 201') and 'kong/3.9.5' in out)
            if num == '03.1' and execs == 4:
                check('201 direct, sans en-tête Kong', out.startswith('HTTP/1.1 201') and 'kong' not in out.lower())
            if num == '03.2' and execs == 2: check('401 sans clé', out.startswith('HTTP/1.1 401') and 'No API key' in out)
            if num == '03.2' and execs == 3: check('201 avec la clé passager', out.startswith('HTTP/1.1 201'))
            if num == '03.3' and execs == 2:
                cmds['burst'] = body; check(f'cinq 201 puis un 429 ({out})', out.split() == ['201'] * 5 + ['429'])
            if num == '03.3' and execs == 3: check('429 avec Retry-After', out.startswith('HTTP/1.1 429') and 'Retry-After' in out)
            if num == '03.3' and execs == 4: check('appli passager : 201', out.startswith('HTTP/1.1 201'))
            if num == '03.3' and execs == 5:
                time.sleep(62 - datetime.datetime.now().second)  # « attendez la minute suivante »
                c, out2, _ = sh(cmds['burst']); check(f'quota 2 : deux 201 puis quatre 429 ({out2})', out2.split() == ['201'] * 2 + ['429'] * 4)
                s = open(KONG).read(); open(KONG, 'w').write(s.replace('minute: 2', 'minute: 5'))
                c, _, _ = sh(body, cwd=HOPLA); time.sleep(2); print('   (apprenant) quota d\'Acme remis à 5, Kong rechargé'); check('rechargé', c == 0)
            if num == '03.4' and execs == 1:
                check('l\'Admin API liste les consumers', '"partner-acme"' in out)
        if num == '03.4':
            capture('overview', 'routes', 'consumers', 'plugins', 'new-consumer')
    c, out, _ = sh('git log --oneline -1', cwd=HOPLA); check(f'commit : {out}', 'Étape 03' in out)
finally:
    for k in list(procs): stop(k)
    sh('docker compose -p hopla down -v 2>/dev/null', cwd=HOPLA if os.path.isdir(HOPLA) else None)
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)')
sys.exit(1 if fails else 0)
