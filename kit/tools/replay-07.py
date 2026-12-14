# -*- coding: utf-8 -*-
"""Rejoue l'étape 07 comme un apprenant, dans un HOME isolé : rattrapage de l'étape 06 par kit/catch-up.sh, toute
l'application lancée par Compose, puis chaque exec et chaque verify du texte, dans l'ordre. Tous les gestes de l'étape
sont des blocs ; rien n'est joué à la main.
Usage : python3 kit/tools/replay-07.py <HOME de test>   (Node 24 et Docker ; le projet Compose « hopla » est recréé)"""
import os, re, sys, shutil, subprocess, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOL = os.path.join(ROOT, 'kit/solutions/07')
HOME = os.path.abspath(sys.argv[1]); shutil.rmtree(HOME, ignore_errors=True); os.makedirs(HOME)
HOPLA = os.path.join(HOME, 'byte-layers/microservices/hopla')
env = dict(os.environ, HOME=HOME, npm_config_cache=os.path.expanduser('~/.npm'))
env.setdefault('DOCKER_CONFIG', os.path.expanduser('~/.docker'))
fails = 0
replays = []

def sh(cmd, timeout=1800, cwd=None):
    t = time.time(); p = subprocess.run(['bash', '-c', cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, timeout=timeout, cwd=cwd)
    return p.returncode, p.stdout.strip(), time.time() - t

LAST = ''
def check(label, ok):
    global fails
    print('   ', 'OK ' if ok else 'ÉCHEC', label); fails += 0 if ok else 1
    if not ok and LAST: print('      | ' + '\n      | '.join(LAST.splitlines()[-15:]))

sh('docker compose -p hopla down -v --remove-orphans 2>/dev/null')
c, out, _ = sh(f'HOPLA_DIR={HOPLA} sh {ROOT}/kit/catch-up.sh 06'); check('rattrapage 06', c == 0)
sh(f'cd {HOPLA} && git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -qm "état 06"')
c, out, dt = sh('docker compose up -d --build --wait', cwd=HOPLA); check(f'application de l\'étape 06 lancée ({dt:.0f} s)', c == 0)
# Un historique, comme chez l'apprenant : deux courses terminées avec l'état 06 (le topic les garde, les groupes ont une position).
c, out, _ = sh('sh tools/complete-rides.sh 2 && sleep 8', cwd=HOPLA); check('historique : 2 courses terminées avec l\'état 06', out.count(' 201 ') == 2)

text = open(os.path.join(ROOT, 'hopla-microservices/.layers/07-une-base-par-service.md'), encoding='utf-8').read()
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
                if c: print('   ', out[-700:]); print(sh("docker compose exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9094 --topic ride-events --from-beginning --timeout-ms 8000 --property print.key=true --property print.value=true 2>/dev/null | cut -c1-160; docker compose exec -T mongo mongosh --quiet analytics --eval 'db.completed_rides.find({},{_id:1}).toArray()'", cwd=HOPLA)[1][-4000:])
                continue
            execs += 1
            c, out, dt = sh(body, cwd=HOPLA); LAST = out; print(f'   exec ({c}, {dt:.0f} s) :', out.splitlines()[-1][:160] if out else '')
            denied = (num == '07.2' and '-d invoicing' in body) or (num == '07.6' and 'insert into invoices' in body)
            if (c != 0) != denied: check(f'exec {num} n° {execs} : code {c}', False); print('   ', out[-900:])
            if num == '07.1': check('course perdue au redémarrage (404)', 'inconnue' in out and out.rstrip().endswith('404'))
            if denied and num == '07.2': check('rides ne peut pas ouvrir la base invoicing', 'permission denied for database "invoicing"' in out)
            if num == '07.6' and 'restart rides' in body: check('course conservée au redémarrage (200)', out.rstrip().endswith('200'))
            if num == '07.2' and '-d invoicing' in body:
                c2, o2, _ = sh(body.replace('-d invoicing', '-d rides'), cwd=HOPLA); print('   (apprenant) même commande avec -d rides :', o2.splitlines()[-1] if o2 else ''); check('rides se connecte à sa base', c2 == 0)
            if num == '07.6' and 'insert into invoices' in body:
                c2, o2, _ = sh(body.rstrip().rstrip("'") + " on conflict (ride_id) do nothing'", cwd=HOPLA); print('   (apprenant) ajoute on conflict :', o2.splitlines()[-1] if o2 else '')
                check('facture en double refusée, puis ignorée (INSERT 0 0)', 'invoices_pkey' in out and 'INSERT 0 0' in o2)
            if num == '07.6' and 'reset-offsets' in body:
                totals = re.findall(r"(\d+) course\(s\), chiffre d'affaires ([\d.]+) €", out); replays.append(totals)
                if len(replays) == 1: check(f'premier rejeu : l\'historique s\'ajoute {totals}', len(totals) == 2 and int(totals[1][0]) > int(totals[0][0]))
                else: check(f'second rejeu : totaux inchangés {totals}', len(totals) == 2 and totals[0] == totals[1])
    c, out, _ = sh('git log --oneline -1', cwd=HOPLA); check(f'commit : {out}', 'Étape 07' in out)
    c, out, _ = sh(f'diff -r -x node_modules -x dist -x .git -x package-lock.json {SOL} {HOPLA}')
    check('le projet est identique à kit/solutions/07' + ('' if c == 0 else ' :\n' + out[:900]), c == 0)
finally:
    sh('docker compose -p hopla down -v --remove-orphans 2>/dev/null', cwd=HOPLA if os.path.isdir(HOPLA) else None)
print('\nRÉSULTAT :', 'tout passe' if fails == 0 else f'{fails} échec(s)')
sys.exit(1 if fails else 0)
