# -*- coding: utf-8 -*-
"""Rejoue l'étape 00 comme un apprenant, dans un HOME isolé : chaque exec et chaque verify du texte, dans l'ordre.
Les blocs « (laisser tourner) » partent en arrière-plan ; le code de l'apprenant est pris dans kit/solutions/00 au moment
où le texte le fait écrire. Usage : python3 kit/tools/replay-00.py <HOME de test>   (Node 24 dans le PATH)"""
import os, re, sys, shutil, subprocess, time, socket, json
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOME = os.path.abspath(sys.argv[1]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
COURSE = os.path.join(HOME, 'byte-layers/microservices/course'); HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
shutil.copytree(ROOT, COURSE, ignore=shutil.ignore_patterns('node_modules', 'dist', '.turbo', '.git'))  # copie du dépôt de travail au lieu du clone : on teste l'état non poussé
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm')); procs = {}; fails = 0; last_id = ''
PORTS = {'pricing': 28712, 'rides': 28711, 'gateway': 28700}
def up(port):
    try: socket.create_connection(('127.0.0.1', port), 0.3).close(); return True
    except OSError: return False
def sh(cmd, timeout=300):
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
    for _ in range(120):
        if up(PORTS[name]): time.sleep(1); return True
        time.sleep(0.5)
    print('   !! le service ne démarre pas :', name); return False
def learner_writes(*files):
    for f in files:
        shutil.copy(os.path.join(COURSE, 'kit/solutions/00', f), os.path.join(HOPLA, f)); print('   (apprenant) écrit', f)
    time.sleep(8)  # nest --watch recompile et redémarre
def check(label, ok):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1
text = open(os.path.join(ROOT, 'hopla-microservices/.layers/00-trois-services-en-tcp.md'), encoding='utf-8').read()
sections = re.split(r'^## ', text, flags=re.M)[1:]
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
try:
    for sec in sections:
        title = sec.splitlines()[0]; num = title.split(' ')[0]; print('==', title)
        if num == '00.10': stop('pricing')
        execs = 0
        for m in FENCE.finditer(sec):
            kind, body = m[2], m[3]
            label = re.match(r'label: "(.*)"\n---\n', body); body = body.split('\n---\n', 1)[-1] if label else body
            if kind == 'exec':
                execs += 1
                if num == '00.8' and execs == 2: learner_writes('apps/pricing/src/pricing.controller.ts')
                if num == '00.9' and execs == 1: learner_writes('apps/rides/src/rides.module.ts', 'apps/rides/src/rides.service.ts')
                if label and 'laisser tourner' in label[1]:
                    name = label[1].split(' ')[0]; ok = start(name, body); check(f'démarre {label[1]}', ok); continue
                body = body.replace('<id>', last_id) if '<id>' in body else body
                c, out, dt = sh(body); print(f'   exec ({c}, {dt:.1f} s) :', out.splitlines()[-1][:160] if out else '')
                m2 = re.search(r'"id":"([^"]+)"', out)
                if m2: last_id = m2[1]
                if num == '00.11' and 'curl' in body: check('504 au bout de 2 s', ' 504 en ' in out and 1.8 < dt < 2.8)
                if num == '00.10' and 'POST' in body: check('503 quand pricing est arrêté', out.endswith('503') and 'ECONNREFUSED' in out)
                if num == '00.10' and 'POST' not in body: check('la course de 00.9 répond 200', out.endswith('200'))
            else:
                if num == '00.11':
                    start('pricing', 'cd ~/byte-layers/microservices/hopla && npx nest start pricing --watch')
                c, out, _ = sh(body); check('verify : ' + out.splitlines()[-1][:120], c == 0)
        if num == '00.10': start('pricing', 'cd ~/byte-layers/microservices/hopla && npx nest start pricing --watch')
finally:
    for n in list(procs): stop(n)
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)'); sys.exit(1 if fails else 0)
