# -*- coding: utf-8 -*-
"""Rejoue l'étape 04 comme un apprenant, dans un HOME isolé : rattrapage de l'étape 03 par kit/catch-up.sh, Kafka, Kong et
le topic, les trois services de l'étape 00, puis chaque exec et chaque verify du texte, dans l'ordre. Les blocs
`npx nest start …` sont lancés comme des terminaux (Ctrl+C puis relance). Les gestes décrits sans bloc sont joués ici :
Ctrl+C du second pricing et sa relance (04.5), le fichier à compléter de 04.6 (main.ts de rides de kit/solutions/04).
Avec HOPLA_CAPTURES=<dossier>, prend aussi les captures de Consul (kit/tools/captures-04.cjs, Playwright par NODE_PATH).
Usage : python3 kit/tools/replay-04.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import os, re, sys, shutil, subprocess, time, socket, json, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/04')
HOME = os.path.abspath(sys.argv[1]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
CAPTURES = os.environ.get('HOPLA_CAPTURES')
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm'))
env.setdefault('DOCKER_CONFIG', os.path.expanduser('~/.docker'))
env.setdefault('PLAYWRIGHT_BROWSERS_PATH', os.path.expanduser('~/Library/Caches/ms-playwright'))
procs = {}; fails = 0
PORTS = {'pricing': 28712, 'pricing2': 28713, 'rides': 28711, 'gateway': 28700}

def up(port):
    try: socket.create_connection(('127.0.0.1', port), 0.3).close(); return True
    except OSError: return False

def sh(cmd, timeout=600, cwd=None):
    t = time.time(); p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, env=env, timeout=timeout, cwd=cwd)
    return p.returncode, (p.stdout + p.stderr).strip(), time.time() - t

def log(key): return os.path.join(HOME, key + '.log')
def logtext(key): return open(log(key), encoding='utf-8', errors='replace').read() if os.path.exists(log(key)) else ''

def stop(key):
    p = procs.pop(key, None)
    if p:
        try: os.killpg(p.pid, 2)  # Ctrl+C
        except ProcessLookupError: pass
        p.wait()

def start(key, cmd):
    stop(key); open(log(key), 'w').close()
    for _ in range(20):  # le port de l'exemplaire précédent doit être libéré
        if not up(PORTS[key]): break
        time.sleep(0.5)
    procs[key] = subprocess.Popen(['bash', '-c', cmd], env=env, stdout=open(log(key), 'a'), stderr=subprocess.STDOUT, start_new_session=True, cwd=HOPLA)
    for _ in range(120):
        if up(PORTS[key]) and 'successfully started' in logtext(key): time.sleep(2); return True
        time.sleep(0.5)
    print('   !! ne démarre pas :', key, logtext(key)[-600:]); return False

def check(label, ok):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1

def capture(*names):
    if not CAPTURES: return
    for n in names:
        c, out, _ = sh(f'node {ROOT}/kit/tools/captures-04.cjs {n} {CAPTURES}'); check(f'capture {n}', c == 0)
        if c: print('   ', out[-400:])

def consul(path):
    return json.load(urllib.request.urlopen('http://127.0.0.1:28750' + path))

def passing(name): return sorted(e['Service']['ID'] for e in consul(f'/v1/health/service/{name}?passing'))

def wait_passing(name, ids, secs=30):
    for _ in range(secs):
        if passing(name) == sorted(ids): return True
        time.sleep(1)
    return False

def estimations(key): return re.findall(r'estimation de 4 km sur le port (\d+)', logtext(key))

# Point de départ : le rattrapage de l'étape 03, Kafka, Kong et le topic, et les trois services de l'étape 00.
sh('docker compose -p hopla down -v 2>/dev/null')
c, out, _ = sh(f'HOPLA_DIR={HOPLA} sh {ROOT}/kit/catch-up.sh 03'); check('rattrapage 03', c == 0)
sh('docker compose up -d', cwd=HOPLA); time.sleep(10)
c, out, _ = sh('docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --create --topic ride-events --partitions 3', cwd=HOPLA)
check('topic ride-events', c == 0)
sh(f'cd {HOPLA} && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -qm "état 03"')
for name in ('pricing', 'rides', 'gateway'):
    check(f'démarre {name}', start(name, f'npx nest start {name} --watch'))

text = open(os.path.join(ROOT, 'hopla-microservices/.layers/04-trouver-les-services-consul.md'), encoding='utf-8').read()
sections = re.split(r'^## ', text, flags=re.M)[1:]
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
loop4 = None
try:
    for sec in sections:
        title = sec.splitlines()[0]; num = title.split(' ')[0]; print('==', title)
        execs = 0
        if num == '04.6':
            # 🚧 l'apprenant remplit les ____ de main.ts, puis relance rides
            shutil.copy(os.path.join(SOL, 'apps/rides/src/main.ts'), os.path.join(HOPLA, 'apps/rides/src/main.ts'))
            print('   (apprenant) complète apps/rides/src/main.ts, relance rides')
            check('relance rides', start('rides', 'npx nest start rides --watch'))
        for m in FENCE.finditer(sec):
            kind, body = m[2], m[3]
            if kind == 'verify':
                c, out, dt = sh(body); check(f'verify {num} : {out.splitlines()[-1] if out else ""}', c == 0)
                if c: print('   ', out[-500:])
                continue
            execs += 1
            if 'nest start' in body:  # un terminal : Ctrl+C puis relance
                key = 'pricing2' if 'PRICING_PORT=28713' in body else body.split('nest start ')[1].split()[0]
                ok = start(key, body.replace(f'cd ~/byte-layers/microservices/hopla && ', ''))
                check(f'terminal {key} lancé', ok)
                if key == 'pricing2':
                    check('Consul : deux pricing en bonne santé', wait_passing('pricing', ['pricing-28712', 'pricing-28713']))
                    capture('services', 'pricing')
                continue
            if num == '04.5' and execs == 1:
                # 🧪 Un arrêt propre : Ctrl+C du second pricing, avant la boucle de quatre courses
                stop('pricing2'); time.sleep(1)
                check('Ctrl+C : pricing-28713 désinscrit aussitôt', passing('pricing') == ['pricing-28712'] and
                      [e['ServiceID'] for e in consul('/v1/health/checks/pricing') if e['ServiceID'] == 'pricing-28713'] == [])
                before = len(estimations('pricing'))
            if num == '04.5' and execs == 2:  # relance du second exemplaire, avant le kill -9
                check('relance du second pricing', start('pricing2', 'PRICING_PORT=28713 npx nest start pricing --watch'))
                check('de nouveau deux pricing', wait_passing('pricing', ['pricing-28712', 'pricing-28713']))
            c, out, dt = sh(body, cwd=HOPLA); print(f'   exec ({c}, {dt:.1f} s) :', out.splitlines()[0][:150] if out else '')
            if c != 0: check(f'exec {num} n° {execs} réussit', False); print('   ', out[-600:])
            if 'docker compose up -d' in body:
                ok = False
                for _ in range(30):
                    try: consul('/v1/status/leader'); ok = True; break
                    except Exception: time.sleep(1)
                check('Consul répond sur 28750', ok)
            if num == '04.4' and 'for i in 1 2 3 4' in body:
                loop4 = body
                check('quatre courses créées', out.count('"status":"requested"') == 4)
                a, b = estimations('pricing'), estimations('pricing2')
                check(f'réparties : {len(a)} sur 28712, {len(b)} sur 28713', len(a) >= 2 and len(b) >= 2)
            if num == '04.5' and execs == 1:
                check('quatre courses, toutes sur 28712', out.count('"status":"requested"') == 4 and len(estimations('pricing')) - before == 4)
            if num == '04.5' and 'kill -9' in body:
                stop('pricing2')  # l'apprenant ferme aussi la CLI de Nest de ce terminal
            if num == '04.5' and 'seq 1 15' in body:
                codes = out.split()
                check(f'des 503 d\'abord, puis que des 201 ({out})', '503' in codes[:10] and codes[-4:] == ['201'] * 4)
                st = [c['Status'] for c in consul('/v1/health/checks/pricing') if c['ServiceID'] == 'pricing-28713']
                check(f'pricing-28713 critique ({st})', st == ['critical'])
                capture('critical')
    c, out, _ = sh('git log --oneline -1', cwd=HOPLA); check(f'commit : {out}', 'Étape 04' in out)
    c, out, _ = sh(f'diff -r -x node_modules -x dist -x .git -x package-lock.json -x package.json {SOL} {HOPLA}')
    check('le projet est identique à kit/solutions/04' + ('' if c == 0 else ' :\n' + out[:800]), c == 0)
finally:
    for k in list(procs): stop(k)
    sh('docker compose -p hopla down -v 2>/dev/null', cwd=HOPLA if os.path.isdir(HOPLA) else None)
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)')
sys.exit(1 if fails else 0)
