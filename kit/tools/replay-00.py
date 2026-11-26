# -*- coding: utf-8 -*-
"""Rejoue l'étape 00 comme un apprenant, dans un HOME isolé : chaque exec et chaque verify du texte, dans l'ordre.
Les blocs « laisser tourner » partent en arrière-plan ; le code que l'apprenant écrit est pris dans kit/solutions/00
au moment où le texte le demande. Usage : python3 kit/tools/replay-00.py <HOME de test>   (Node 24 dans le PATH)"""
import os, re, sys, shutil, subprocess, time, socket
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/00')
HOME = os.path.abspath(sys.argv[1]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
# le cache npm réel évite de tout retélécharger ; le reste vit dans le HOME isolé
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm'))
procs = {}; fails = 0; last_id = ''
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
    for _ in range(120):
        if up(PORTS[name]): time.sleep(1); return True
        time.sleep(0.5)
    print('   !! le service ne démarre pas :', name); return False

def learner_writes(*files):
    for f in files:
        os.makedirs(os.path.dirname(os.path.join(HOPLA, f)), exist_ok=True)
        shutil.copy(os.path.join(SOL, f), os.path.join(HOPLA, f)); print('   (apprenant) écrit', f)

def check(label, ok):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1

text = open(os.path.join(ROOT, 'hopla-microservices/.layers/00-trois-services-en-tcp.md'), encoding='utf-8').read()
sections = re.split(r'^## ', text, flags=re.M)[1:]
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
PRICING_CMD = None
try:
    for sec in sections:
        title = sec.splitlines()[0]; num = title.split(' ')[0]; print('==', title)
        if num == '00.6': stop('pricing')
        execs = verifies = 0
        for m in FENCE.finditer(sec):
            kind, body = m[2], m[3]
            label = re.match(r'label: "(.*)"\n---\n', body); body = body.split('\n---\n', 1)[-1] if label else body
            if kind == 'verify':
                verifies += 1
                if num == '00.2': learner_writes('libs/contracts/src/index.ts')
                if num == '00.7':  # le texte fait relancer pricing sans retard, sans bloc exec
                    start('pricing', PRICING_CMD); time.sleep(2)
                c, out, dt = sh(body); check(f'verify {num} : {out.splitlines()[-1] if out else ""}', c == 0)
                continue
            execs += 1
            if label and 'laisser tourner' in label[1]:
                name = label[1].split(' ')[0]
                if num == '00.3': learner_writes(*[f'apps/pricing/src/{f}' for f in ('main.ts', 'pricing.service.ts', 'pricing.controller.ts')]); PRICING_CMD = body
                if num == '00.4': learner_writes(*[f'apps/rides/src/{f}' for f in ('main.ts', 'rides.module.ts', 'rides.service.ts', 'rides.controller.ts')])
                ok = start(name, body); check(f'démarre « {label[1]} »', ok); continue
            if '<id>' in body: body = body.replace('<id>', last_id)
            c, out, dt = sh(body); print(f'   exec ({c}, {dt:.1f} s) :', out.splitlines()[-1][:170] if out else '')
            if c != 0 and 'curl' not in body: check(f'exec {num} n° {execs} réussit', False)
            m2 = re.search(r'"id":"([0-9a-f-]{36})"', out)
            if m2: last_id = m2[1]
            if num == '00.5' and execs == 1:
                learner_writes(*[f'apps/gateway/src/{f}' for f in ('app.module.ts', 'to-http-error.ts', 'rides.controller.ts', 'main.ts')])
            if num == '00.3' and 'pricing.estimat ' in body: check('400 puis « no matching message handler »', '"status":400' in out and 'no matching message handler' in out)
            if num == '00.5' and '/rides/' in body: check('200 puis 404', ' 200' in out and out.endswith(' 404'))
            if num == '00.5' and 'distanceKm' not in body and 'POST' in body: check('400 remonté de pricing', out.endswith(' 400'))
            if num == '00.6': check('503 quand pricing est arrêté', out.endswith(' 503') and 'ECONNREFUSED' in out)
            if num == '00.6' and execs == 1: start('pricing', PRICING_CMD)  # « Relancez pricing »
            if num == '00.7' and 'curl' in body: check('504 au bout de 2 s', ' 504 en ' in out and 1.8 < dt < 2.8)
finally:
    for n in list(procs): stop(n)
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)')
sys.exit(1 if fails else 0)
