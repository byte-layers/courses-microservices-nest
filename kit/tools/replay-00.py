# -*- coding: utf-8 -*-
"""Rejoue l'étape 00 (création depuis zéro) comme un apprenant, dans un HOME isolé : chaque exec et chaque verify du texte,
dans l'ordre. Les blocs « (laisser tourner) » partent en arrière-plan ; le code que l'apprenant écrit (« À écrire ») est pris
dans kit/solutions/00 au moment où le texte le fait écrire. À la fin, le projet de l'apprenant doit être identique à
kit/solutions/00 (hors node_modules, .git, package-lock.json). Écrit le registre des blocs joués pour `layers-check --ledger`.
Usage : python3 kit/tools/replay-00.py <HOME de test> [--ledger <out.json>]   (Node 24.15+ dans le PATH)"""
import os, re, sys, shutil, subprocess, time, socket, json, filecmp
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/00')
args = sys.argv[1:]
LEDGER = None
if '--ledger' in args:
    i = args.index('--ledger'); LEDGER = os.path.abspath(args[i + 1]); del args[i:i + 2]
HOME = os.path.abspath(args[0]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm'))
procs = {}; fails = 0; last_id = ''; played = []; failed = []
STEP = '00-trois-services-en-tcp'
PORTS = {'pricing': 28712, 'rides': 28711, 'gateway': 28700}

def up(port):
    try: socket.create_connection(('127.0.0.1', port), 0.3).close(); return True
    except OSError: return False

def sh(cmd, timeout=600):
    t = time.time(); p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, env=env, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).strip(), time.time() - t

def stop(name):
    p = procs.pop(name, None)
    if p: os.killpg(p.pid, 15); p.wait()
    for _ in range(50):
        if not up(PORTS[name]): return
        time.sleep(0.1)

def start(name, cmd):
    stop(name); log = open(os.path.join(HOME, f'{name}.log'), 'a')
    procs[name] = subprocess.Popen(['bash', '-c', cmd], env=env, stdout=log, stderr=log, start_new_session=True)
    for _ in range(160):
        if up(PORTS[name]): time.sleep(1); return True
        time.sleep(0.5)
    print('   !! le service ne démarre pas :', name, open(os.path.join(HOME, f'{name}.log')).read()[-600:]); return False

def learner_writes(*files, pause=0):
    for f in files:
        shutil.copy(os.path.join(SOL, f), os.path.join(HOPLA, f)); print('   (apprenant) écrit', f)
    time.sleep(pause)  # nest --watch recompile et redémarre

def check(label, ok, block=None):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1
    if block and not ok and block not in failed: failed.append(block)

text = open(os.path.join(ROOT, f'hopla-microservices/.layers/{STEP}.md'), encoding='utf-8').read()
sections = re.split(r'^## ', text, flags=re.M)[1:]
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
n = 0
try:
    for sec in sections:
        title = sec.splitlines()[0]; num = title.split(' ')[0]; print('==', title)
        if num == '00.10': stop('pricing')  # « arrêtez pricing avec Ctrl+C »
        execs = 0; verifies = 0
        for m in FENCE.finditer(sec):
            kind, body = m[2], m[3]; n += 1; block = f'{STEP}#{n}'; played.append(block)
            label = re.match(r'label: "(.*)"\n---\n', body); body = body.split('\n---\n', 1)[-1] if label else body
            if kind == 'verify':
                verifies += 1
                if num == '00.5': learner_writes('libs/contracts/src/index.ts')  # « À écrire » : les noms des messages
                if num == '00.11' and verifies == 2: start('pricing', 'cd ~/byte-layers/microservices/hopla && npx nest start pricing --watch')
                c, out, _ = sh(body); check('verify : ' + (out.splitlines()[-1][:120] if out else ''), c == 0, block)
                continue
            execs += 1
            # les gestes « À écrire » qui précèdent cet exec dans le texte
            if num == '00.6' and execs == 2: learner_writes('apps/pricing/src/main.ts', 'apps/pricing/src/pricing.controller.ts')
            if num == '00.7' and execs == 1: learner_writes('apps/rides/src/main.ts', 'apps/rides/src/rides.controller.ts', 'apps/rides/src/rides.module.ts')
            if num == '00.7' and execs == 2: learner_writes('apps/rides/src/rides.service.ts')
            if label and 'laisser tourner' in label[1]:
                name = label[1].split(' ')[0]; check(f'démarre {label[1]}', start(name, body), block); continue
            body = body.replace('<id>', last_id) if '<id>' in body else body
            c, out, dt = sh(body); print(f'   exec ({c}, {dt:.1f} s) :', out.splitlines()[-1][:160] if out else '')
            if c != 0 and not (num == '00.10'): check(f'exec {num} n° {execs} réussit', False, block)
            m2 = re.search(r'"id":"([0-9a-f-]{36})"', out)
            if m2 and num == '00.9': last_id = m2[1]
            if num == '00.6' and 'pricing.estimat ' in body: check('erreur 400 puis aucun gestionnaire', '"status":400' in out and 'no matching message handler' in out, block)
            elif num == '00.6' and 'tcp.mjs 28712' in body: check('1210 centimes', '"priceCents":1210' in out, block)
            if num == '00.7' and 'tcp.mjs 28711' in body: check('rides renvoie la course avec son prix', '"priceCents":1210' in out, block)
            if num == '00.8' and execs == 1: check('le contrôleur généré est déclaré dans le module', 'RidesController' in open(os.path.join(HOPLA, 'apps/gateway/src/app.module.ts')).read(), block)
            if num == '00.8' and execs == 2: learner_writes('apps/gateway/src/app.module.ts', 'apps/gateway/src/to-http-error.ts', 'apps/gateway/src/rides.controller.ts', 'apps/gateway/src/main.ts')
            if num == '00.9' and 'POST' in body and 'distanceKm":8' in body: check('201 avec le prix', out.endswith('201') and '"priceCents":1210' in out, block)
            if num == '00.9' and '/rides/abc' in body:
                check('404 pour une course inconnue', out.endswith('404'), block)
                # le bloc à taper (```bash, avec l'identifiant de l'apprenant)
                check('la course créée répond 200', sh(f"curl -s -w ' %{{http_code}}' http://127.0.0.1:28700/rides/{last_id}")[1].endswith('200'))
            if num == '00.9' and 'POST' in body and 'distanceKm' not in body.split("-d '")[1]: check('400 venu de pricing', out.endswith('400'), block)
            if num == '00.10' and 'POST' in body: check('503 quand pricing est arrêté', out.endswith('503') and 'ECONNREFUSED' in out, block)
            if num == '00.11' and 'curl' in body: check('504 au bout de 2 s', ' 504 en ' in out and 1.8 < dt < 2.8, block)
            if num == '00.12': check('le commit est fait', sh('cd ~/byte-layers/microservices/hopla && git log --oneline | grep -q .')[0] == 0, block)
        if num == '00.10': check('la course de 00.9 répond 200 sans pricing', sh(f"curl -s -w ' %{{http_code}}' http://127.0.0.1:28700/rides/{last_id}")[1].endswith('200'))
        if num == '00.10': start('pricing', 'cd ~/byte-layers/microservices/hopla && npx nest start pricing --watch')  # « relancez pricing »
finally:
    for name in list(procs): stop(name)

# L'état de fin de l'apprenant doit être celui que le rattrapage de l'étape 01 suppose.
SKIP = {'node_modules', '.git', 'dist', 'package-lock.json'}
def files(base):
    out = set()
    for d, dirs, fs in os.walk(base):
        dirs[:] = [x for x in dirs if x not in SKIP]
        out |= {os.path.relpath(os.path.join(d, f), base) for f in fs if f not in SKIP}
    return out
mine, ref = files(HOPLA), files(SOL)
check(f'mêmes fichiers que kit/solutions/00 (en trop : {sorted(mine - ref)}, manquants : {sorted(ref - mine)})', mine == ref)
diff = [f for f in sorted(mine & ref) if not filecmp.cmp(os.path.join(HOPLA, f), os.path.join(SOL, f), shallow=False)]
check(f'contenus identiques à kit/solutions/00 (différents : {diff})', not diff)
if LEDGER:
    json.dump({'content': os.path.join(ROOT, 'hopla-microservices'), 'played': played, 'failed': failed}, open(LEDGER, 'w'), indent=1)
    print('registre :', LEDGER)
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)'); sys.exit(1 if fails else 0)
