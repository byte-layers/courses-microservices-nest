# -*- coding: utf-8 -*-
"""Rejoue l'étape 02 comme un apprenant, dans un HOME isolé : rattrapage de l'étape 01 par kit/catch-up.sh, puis chaque
exec et chaque verify du texte, dans l'ordre. Le code que l'apprenant écrit vient de kit/tools/replay-02-part-a (contrat
du milieu d'étape) puis de kit/solutions/02. Les gestes décrits sans bloc (Ctrl+C, relancer) sont joués ici.
Usage : python3 kit/tools/replay-02.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import os, re, sys, shutil, subprocess, time, socket
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/02'); PART_A = os.path.join(ROOT, 'kit/tools/replay-02-part-a')
HOME = os.path.abspath(sys.argv[1]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm'))
env.setdefault('DOCKER_CONFIG', os.path.expanduser('~/.docker'))  # Docker garde sa configuration hors du HOME isolé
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
    if key in PORTS:
        for _ in range(50):
            if not up(PORTS[key]): return
            time.sleep(0.1)

def start(key, cmd):
    stop(key); open(log(key), 'w').close()
    procs[key] = subprocess.Popen(['bash', '-c', cmd], env=env, stdout=open(log(key), 'a'), stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(120):
        if (key in PORTS and up(PORTS[key])) or 'successfully started' in logtext(key): time.sleep(1); return True
        time.sleep(0.5)
    print('   !! ne démarre pas :', key, logtext(key)[-400:]); return False

def writes(src, *files, pause=8):
    for f in files:
        os.makedirs(os.path.dirname(os.path.join(HOPLA, f)), exist_ok=True)
        shutil.copy(os.path.join(src, f), os.path.join(HOPLA, f)); print('   (apprenant) écrit', f)
    time.sleep(pause)  # nest --watch recompile et redémarre

def check(label, ok):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1

def total_events():
    out = sh('docker compose exec -T kafka /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server kafka:9094 --topic ride-events', cwd=HOPLA)[1]
    return sum(int(l.rsplit(':', 1)[1]) for l in out.splitlines() if l.startswith('ride-events:'))

def last_count(key):
    m = re.findall(r'(\d+) course\(s\)', logtext(key)); return int(m[-1]) if m else 0

def members(out):
    return {l.split()[6] for l in out.splitlines() if l.split()[1:2] == ['ride-events'] and l.split()[6] != '-'}

# Point de départ : le rattrapage de l'étape 01, RabbitMQ lancé, et les trois services de l'étape 00.
sh('docker compose -p hopla down -v 2>/dev/null')
c, out, _ = sh(f'HOPLA_DIR={HOPLA} sh {ROOT}/kit/catch-up.sh 01'); check('rattrapage 01', c == 0)
sh('docker compose up -d', cwd=HOPLA)
for name in ('pricing', 'rides', 'gateway'):
    check(f'démarre {name}', start(name, f'cd {HOPLA} && npx nest start {name} --watch'))

text = open(os.path.join(ROOT, 'hopla-microservices/.layers/02-journal-d-evenements-kafka.md'), encoding='utf-8').read()
sections = re.split(r'^## ', text, flags=re.M)[1:]
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
INV, INV2, NOTIF, AN = 'invoicing (laisser tourner)', 'invoicing, exemplaire 2 (laisser tourner)', 'notifications (laisser tourner)', 'analytics (laisser tourner)'
cmds = {}
try:
    for sec in sections:
        title = sec.splitlines()[0]; num = title.split(' ')[0]; print('==', title)
        execs = 0
        for m in FENCE.finditer(sec):
            kind, body = m[2], m[3]
            label = re.match(r'label: "(.*)"\n---\n', body); body = body.split('\n---\n', 1)[-1] if label else body
            if kind == 'verify':
                if num == '02.5': stop(INV2); time.sleep(2)  # « Arrêtez l'exemplaire 2 »
                c, out, dt = sh(body); check(f'verify {num} : {out.splitlines()[-1] if out else ""}', c == 0)
                continue
            execs += 1
            if label:
                key = label[1]; cmds[key] = body
                if key == INV:
                    writes(SOL, *[f'apps/invoicing/src/{f}' for f in ('main.ts', 'invoicing.service.ts', 'invoicing.controller.ts')],
                           *[f'apps/notifications/src/{f}' for f in ('main.ts', 'notifications.controller.ts')], pause=0)
                if key == AN:
                    writes(SOL, *[f'apps/analytics/src/{f}' for f in ('main.ts', 'analytics.module.ts', 'analytics.controller.ts')], pause=0)
                check(f'démarre « {key} »', start(key, body))
                if key == NOTIF:
                    time.sleep(3); check('pas de facture ni de SMS pour les courses de 02.3', 'prête' not in logtext(INV) and 'SMS' not in logtext(NOTIF))
                if key == AN:
                    time.sleep(5); n = total_events(); check(f'analytics relit tout ({last_count(AN)} sur {n})', last_count(AN) == n)
                continue
            if num == '02.3' and execs == 1:
                writes(PART_A, 'libs/contracts/src/index.ts', pause=0)
                writes(SOL, 'apps/rides/src/rides.module.ts', 'apps/rides/src/rides.service.ts', pause=10)
            if num == '02.6' and 'reset-offsets' in body:
                stop(AN); time.sleep(1)
            if num == '02.7' and 'npm uninstall' in body:
                writes(SOL, 'compose.yaml', 'libs/contracts/src/index.ts', pause=0)
            c, out, dt = sh(body); print(f'   exec ({c}, {dt:.1f} s) :', out.splitlines()[-1][:150] if out else '')
            if c != 0: check(f'exec {num} n° {execs} réussit', False)
            if num == '02.3' and 'console-consumer' in body:
                check('trois événements lus', out.count('Partition:') == 3)
                c, out2, _ = sh(body); check('relus à l\'identique', out2.count('Partition:') == 3)
            if num == '02.4' and 'complete-rides' in body:
                time.sleep(3); check('une facture et un SMS', logtext(INV).count('prête') == 1 and logtext(NOTIF).count('SMS') == 1)
            if num == '02.5' and execs == 1:
                print('   | ' + out.replace('\n', '\n   | '))
                rows = [l.split() for l in out.splitlines() if l.split()[1:2] == ['ride-events']]
                behind = [r for r in rows if r[5] == '-' or int(r[5]) > 0]
                check(f'invoicing est en retard ou sans position ({len(behind)} partition(s))', len(behind) >= 1); time.sleep(12)
                c, out2, _ = sh(body.split(' && ', 1)[0] + ' && ' + body.split(' && ', 2)[2])  # « relancez la commande seule »
                rows = [l.split() for l in out2.splitlines() if l.split()[1:2] == ['ride-events']]
                check('10 s plus tard, retard 0 partout où le groupe a une position', all(r[5] in ('0', '-') for r in rows) and any(r[5] == '0' for r in rows))
            if num == '02.5' and execs == 3:
                check('deux membres se partagent les partitions', len(members(out)) == 2)
            if num == '02.5' and execs == 4:
                time.sleep(8); check(f'l\'exemplaire 2 fait des factures ({logtext(INV2).count("prête")})', logtext(INV2).count('prête') >= 1)
            if num == '02.6' and 'reset-offsets' in body:
                check('position ramenée à 0', 'NEW-OFFSET' in out)
                start(AN, cmds[AN]); time.sleep(5); n = total_events()
                check(f'analytics recompte tout ({last_count(AN)} sur {n})', last_count(AN) == n)
finally:
    for k in list(procs): stop(k)
    sh('docker compose -p hopla down -v 2>/dev/null', cwd=HOPLA if os.path.isdir(HOPLA) else None)
    sh('docker volume rm hopla_rabbitmq-data 2>/dev/null')
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)')
sys.exit(1 if fails else 0)
