# -*- coding: utf-8 -*-
"""Banc commun aux rejeux 04 à 07 : rattrapage de l'étape précédente dans un HOME isolé, conteneurs, topic, services lancés
comme des terminaux, puis chaque exec et chaque verify du texte, dans l'ordre. Un bloc `npx nest start …` (ou `node dist/…`) est un terminal :
le service déjà lancé sous ce nom reçoit Ctrl+C, puis la commande est relancée.
Chaque script replay-0N.py donne ses gestes d'apprenant (before) et ses contrôles (after)."""
import os, re, sys, shutil, subprocess, time, socket
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PORTS = {'pricing': 28712, 'pricing2': 28713, 'rides': 28711, 'gateway': 28700}
FENCE = re.compile(r'^(`{3,4})(exec|verify)\n(.*?)^\1\s*$', re.S | re.M)
TOPIC = 'docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9094 --create --if-not-exists --topic ride-events --partitions 3'


class Bench:
    def __init__(self, step, previous):
        self.step = step; self.sol = os.path.join(ROOT, 'kit/solutions', step); self.fails = 0; self.procs = {}
        self.home = os.path.abspath(sys.argv[1]); shutil.rmtree(self.home, ignore_errors=True)
        self.hopla = os.path.join(self.home, 'byte-layers/microservices/hopla'); os.makedirs(os.path.dirname(self.hopla))
        os.symlink(ROOT, os.path.join(self.home, 'byte-layers/microservices/course'))
        self.env = dict(os.environ, HOME=self.home, npm_config_cache=os.path.expanduser('~/.npm'))
        self.env.setdefault('DOCKER_CONFIG', os.path.expanduser('~/.docker'))
        self.env.setdefault('PLAYWRIGHT_BROWSERS_PATH', os.path.expanduser('~/Library/Caches/ms-playwright'))
        self.sh('docker compose -p hopla down -v --remove-orphans 2>/dev/null')
        c, out, _ = self.sh(f'HOPLA_DIR={self.hopla} sh {ROOT}/kit/catch-up.sh {previous}'); self.check(f'rattrapage {previous}', c == 0, out)
        self.sh(f'git add -A && git -c user.name=Lab -c user.email=lab@example.com commit -qm "état {previous}"', cwd=self.hopla)

    def sh(self, cmd, timeout=1800, cwd=None):
        t = time.time(); p = subprocess.run(['bash', '-c', cmd], capture_output=True, text=True, env=self.env, timeout=timeout, cwd=cwd)
        return p.returncode, (p.stdout + p.stderr).strip(), time.time() - t

    def check(self, label, ok, detail=''):
        print('   ', 'OK ' if ok else 'ÉCHEC', label); self.fails += 0 if ok else 1
        if not ok and detail: print('   ', detail[-900:])

    def infra(self):
        c, out, _ = self.sh('docker compose up -d', cwd=self.hopla); self.check('conteneurs lancés', c == 0, out); time.sleep(10)
        c, out, _ = self.sh(TOPIC, cwd=self.hopla); self.check('topic ride-events', c == 0, out)

    def up(self, port):
        try: socket.create_connection(('127.0.0.1', port), 0.3).close(); return True
        except OSError: return False

    def logfile(self, key): return os.path.join(self.home, key + '.log')

    def log(self, key):
        p = self.logfile(key); return open(p, encoding='utf-8', errors='replace').read() if os.path.exists(p) else ''

    def stop(self, key):
        p = self.procs.pop(key, None)
        if not p: return
        try: os.killpg(p.pid, 2)  # Ctrl+C
        except (ProcessLookupError, PermissionError): pass  # déjà mort (macOS répond EPERM pour un zombie)
        p.wait()

    def start(self, key, cmd):
        self.stop(key); open(self.logfile(key), 'w').close()
        for _ in range(20):  # le port de l'exemplaire précédent doit être libéré
            if key not in PORTS or not self.up(PORTS[key]): break
            time.sleep(0.5)
        self.procs[key] = subprocess.Popen(['bash', '-c', cmd], env=self.env, stdout=open(self.logfile(key), 'a'),
                                           stderr=subprocess.STDOUT, start_new_session=True, cwd=self.hopla)
        ok = False
        for _ in range(180):
            if 'successfully started' in self.log(key) and (key not in PORTS or self.up(PORTS[key])): ok = True; break
            time.sleep(0.5)
        time.sleep(2); self.check(f'terminal {key} : {cmd.split("&& ")[-1].strip()}', ok, self.log(key))

    def copy(self, path, why):
        dest = os.path.join(self.hopla, path); os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy(os.path.join(self.sol, path), dest); print('   (apprenant)', why)

    def run(self, filename, commit, before=None, after=None, expect_fail=lambda num, body: False, optional=()):
        text = open(os.path.join(ROOT, 'hopla-microservices/.layers', filename), encoding='utf-8').read()
        try:
            for sec in re.split(r'^## ', text, flags=re.M)[1:]:
                title = sec.splitlines()[0]; num = title.split(' ')[0]; n = 0
                if num in optional: self.final(commit); commit = None
                print('==', title)
                for m in FENCE.finditer(sec):
                    kind, body = m[2], re.sub(r'\Alabel:.*?\n---\n', '', m[3], flags=re.S)
                    if kind == 'verify':
                        c, out, _ = self.sh(body); self.check(f'verify {num} : {out.splitlines()[-1] if out else ""}', c == 0, out); continue
                    n += 1
                    if before and before(num, n, body) == 'skip': continue
                    if ('nest start' in body or 'dist/apps/pricing/main.js' in body) and '<<' not in body:
                        key = 'pricing2' if 'PRICING_PORT=28713' in body else body.split('nest start ')[1].split()[0]
                        self.start(key, body); c, out = 0, self.log(key)
                    else:
                        c, out, dt = self.sh(body, cwd=self.hopla); print(f'   exec ({c}, {dt:.0f} s) :', out.splitlines()[-1][:160] if out else '')
                        if (c != 0) != expect_fail(num, body): self.check(f'exec {num} n° {n} : code {c}', False, out)
                    if after: after(num, n, body, out)
            if commit: self.final(commit)
        finally:
            for k in list(self.procs): self.stop(k)
            self.sh('docker rm -f pricing-test 2>/dev/null')
            self.sh('docker compose -p hopla down -v --remove-orphans 2>/dev/null', cwd=self.hopla)
        print('\nRÉSULTAT :', 'tout passe' if self.fails == 0 else f'{self.fails} échec(s)'); sys.exit(1 if self.fails else 0)

    def final(self, commit):
        c, out, _ = self.sh('git log --oneline -1', cwd=self.hopla); self.check(f'commit : {out}', commit in out)
        pkg = os.path.join(self.hopla, 'package.json'); t = open(pkg).read()
        if not t.endswith('\n'): open(pkg, 'a').write('\n')  # la CLI Nest réécrit package.json sans saut de ligne final
        c, out, _ = self.sh(f'diff -r -x node_modules -x dist -x .git -x package-lock.json {self.sol} {self.hopla}')
        self.check(f'le projet est identique à kit/solutions/{self.step}', c == 0, out)
