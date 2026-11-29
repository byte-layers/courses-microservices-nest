# -*- coding: utf-8 -*-
"""Rejoue l'étape 01 comme un apprenant, dans un HOME isolé : rattrapage de l'étape 00 par kit/catch-up.sh, puis chaque
exec et chaque verify du texte, dans l'ordre. Le code que l'apprenant écrit vient de kit/tools/replay-01-part-a (fin de
la partie « commande ») puis de kit/solutions/01. Les gestes décrits sans bloc (Ctrl+C, relancer) sont joués ici.
Usage : python3 kit/tools/replay-01.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import os, re, sys, shutil, subprocess, time, socket
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/01'); PART_A = os.path.join(ROOT, 'kit/tools/replay-01-part-a')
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

def start(key, cmd, wait=True):
    stop(key); open(log(key), 'w').close()
    procs[key] = subprocess.Popen(['bash', '-c', cmd], env=env, stdout=open(log(key), 'a'), stderr=subprocess.STDOUT, start_new_session=True)
    if not wait: return True
    for _ in range(120):
        if (key in PORTS and up(PORTS[key])) or 'successfully started' in logtext(key): time.sleep(1); return True
        time.sleep(0.5)
    print('   !! ne démarre pas :', key, logtext(key)[-400:]); return False

def wait_for(key, text, seconds=20):
    for _ in range(seconds * 4):
        if text in logtext(key): return True
        time.sleep(0.25)
    return False

def writes(src, *files, pause=8):
    for f in files:
        os.makedirs(os.path.dirname(os.path.join(HOPLA, f)), exist_ok=True)
        shutil.copy(os.path.join(src, f), os.path.join(HOPLA, f)); print('   (apprenant) écrit', f)
    time.sleep(pause)  # nest --watch recompile et redémarre

def check(label, ok):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1

CAPTURES = os.environ.get('HOPLA_CAPTURES')  # dossier : prend aussi les captures de l'interface web (kit/tools/captures-01.cjs)
def capture(*names, wait=0):
    if not CAPTURES: return
    time.sleep(wait)  # l'interface agrège ses compteurs toutes les 5 secondes
    for n in names:
        c, out, _ = sh(f'node {ROOT}/kit/tools/captures-01.cjs {n} {CAPTURES}'); check(f'capture {n}', c == 0)
        if c: print(out[-600:])

def queues():
    return sh('docker compose exec -T rabbitmq rabbitmqctl -q list_queues name messages_ready consumers', cwd=HOPLA)[1]

# Point de départ : le rattrapage de l'étape 00, et les trois services de l'étape 00 lancés.
sh('docker compose -p hopla down -v 2>/dev/null')
c, out, _ = sh(f'HOPLA_DIR={HOPLA} sh {ROOT}/kit/catch-up.sh 00'); check('rattrapage 00', c == 0)
for name in ('pricing', 'rides', 'gateway'):
    check(f'démarre {name}', start(name, f'cd {HOPLA} && npx nest start {name} --watch'))

text = open(os.path.join(ROOT, 'hopla-microservices/.layers/01-files-et-evenements-rabbitmq.md'), encoding='utf-8').read()
sections = re.split(r'^## ', text, flags=re.M)[1:]
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
INV, INV2, NOTIF = 'invoicing (laisser tourner)', 'invoicing, exemplaire 2 (laisser tourner)', 'notifications (laisser tourner)'
cmds = {}
try:
    for sec in sections:
        title = sec.splitlines()[0]; num = title.split(' ')[0]; print('==', title)
        if num == '01.5':
            stop(INV); stop(INV2); time.sleep(1)
        execs = 0
        for m in FENCE.finditer(sec):
            kind, body = m[2], m[3]
            label = re.match(r'label: "(.*)"\n---\n', body); body = body.split('\n---\n', 1)[-1] if label else body
            if kind == 'verify':
                if num == '01.6':
                    writes(SOL, *[f'apps/notifications/src/{f}' for f in ('main.ts', 'notifications.module.ts', 'notifications.controller.ts')], pause=0)
                c, out, dt = sh(body)
                for _ in range(15):  # « attendez quelques secondes » : RabbitMQ met un moment à démarrer
                    if c == 0 or 'attendez' not in out: break
                    time.sleep(2); c, out, dt = sh(body)
                if c: print(sh('docker compose ps -a; docker compose logs --tail 15 rabbitmq', cwd=HOPLA)[1][-1500:])
                check(f'verify {num} : {out.splitlines()[-1] if out else ""}', c == 0)
                if num == '01.1' and 'RabbitMQ' in out: capture('login', 'overview', 'queues-empty')
                if num == '01.6': capture('exchange', wait=6)
                continue
            execs += 1
            if label:
                key = label[1]; cmds[key] = body
                if key == INV:
                    writes(PART_A, 'libs/contracts/src/index.ts', 'apps/invoicing/src/main.ts', 'apps/invoicing/src/invoicing.controller.ts', pause=0)
                    writes(SOL, 'apps/invoicing/src/invoicing.service.ts', pause=0)
                check(f'démarre « {key} »', start(key, body))
                if key == INV and num == '01.2': capture('queue-commands', wait=6)
                if key == NOTIF and num == '01.7':
                    time.sleep(3); check('aucun SMS pour la course terminée avant lui', 'SMS' not in logtext(NOTIF))
                continue
            if num == '01.3' and execs == 1:
                writes(PART_A, 'apps/rides/src/rides.module.ts', 'apps/rides/src/rides.service.ts', pause=0)
                writes(SOL, 'apps/rides/src/rides.controller.ts', 'apps/gateway/src/rides.controller.ts')
            if num == '01.6' and execs == 1:
                writes(SOL, 'libs/contracts/src/index.ts', 'apps/rides/src/rides.module.ts', 'apps/rides/src/rides.service.ts',
                       'apps/invoicing/src/main.ts', 'apps/invoicing/src/invoicing.controller.ts', pause=10)
            c, out, dt = sh(body); print(f'   exec ({c}, {dt:.1f} s) :', out.splitlines()[-1][:150] if out else '')
            if 'list_queues' in body: print('   | ' + out.replace('\n', '\n   | '))
            if c != 0: check(f'exec {num} n° {execs} réussit', False)
            if num == '01.3' and 'complete-rides.sh' in body and 'cat >' not in body:
                time.sleep(3); check('facture prête 2 s après', 'prête' in logtext(INV))
            if num == '01.4':
                time.sleep(5)
                n1, n2 = logtext(INV).count('prête'), logtext(INV2).count('prête')
                check(f'les deux exemplaires se partagent (exemplaire 2 : {n2} factures)', n2 >= 1 and n1 >= 2)
                if CAPTURES:  # une rafale plus longue, le temps que l'interface montre la file au travail
                    sh('sh tools/complete-rides.sh 12', cwd=HOPLA); capture('work-queue', wait=6); time.sleep(12)
            if num == '01.5':
                check('3 messages prêts, 0 consommateur', re.search(r'invoicing\.commands\s+3\s+0\s+0', out) is not None)
                # « Relancez un exemplaire… dès que début s'affiche, arrêtez-le… relancez-le »
                start(INV2, cmds[INV2]); wait_for(INV2, 'début'); stop(INV2)
                start(INV2, cmds[INV2]); ok = wait_for(INV2, 'redistribué', 10); check('message redistribué après Ctrl+C', ok)
                wait_for(INV2, 'prête', 10); time.sleep(5); stop(INV2)
                start(INV, cmds[INV]); time.sleep(3)  # « Relancez invoicing avec son bloc »
            if num == '01.7' and execs == 1:
                time.sleep(3)
            if num == '01.7' and execs == 3:
                time.sleep(2); check('les deux services réagissent', logtext(NOTIF).count('SMS') == 1)
                stop(NOTIF); time.sleep(1)
            if num == '01.7' and execs == 4:
                check('2 événements attendent notifications', re.search(r'notifications\.ride-events\s+2\s+0', out) is not None)
                check('file d\'invoicing vide', re.search(r'invoicing\.ride-events\s+0\s+1', out) is not None)
                capture('late-subscriber', wait=6)
                start(NOTIF, cmds[NOTIF]); time.sleep(2); check('les deux SMS partent au redémarrage', logtext(NOTIF).count('SMS') == 2)
finally:
    for k in list(procs): stop(k)
    sh('docker compose -p hopla down -v 2>/dev/null', cwd=HOPLA if os.path.isdir(HOPLA) else None)
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)')
sys.exit(1 if fails else 0)
