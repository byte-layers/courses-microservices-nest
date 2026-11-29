// Captures de l'interface web de RabbitMQ pour l'étape 01, prises sur la vraie pile du lab.
// Appelé par replay-01.py quand HOPLA_CAPTURES=<dossier> est défini : une capture par appel, au bon moment du rejeu.
// Usage : node kit/tools/captures-01.cjs <nom> <dossier>   (Playwright 1.63 et son Chromium, trouvés par NODE_PATH)
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE = 'http://127.0.0.1:28721';
const SHOTS = {
  login: { hash: null, clip: 320 },
  overview: { hash: '#/' },
  'queues-empty': { hash: '#/queues' },
  'queue-commands': { hash: '#/queues/%2F/invoicing.commands' },
  'work-queue': { hash: '#/queues/%2F/invoicing.commands' },
  exchange: { hash: '#/exchanges/%2F/hopla.ride-events', open: 'Bindings' },
  'late-subscriber': { hash: '#/queues' },
};

(async () => {
  const [name, outDir] = process.argv.slice(2);
  if (!SHOTS[name] || !outDir) { console.error(`usage : captures-01.cjs <${Object.keys(SHOTS).join('|')}> <dossier>`); process.exit(2); }
  fs.mkdirSync(outDir, { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 640 }, deviceScaleFactor: 2, locale: 'en-US' });
  // L'interface web répond quelques secondes après le moteur (le ping du contrôle passe avant elle).
  for (let i = 0; ; i++) {
    try { await page.goto(BASE + '/'); await page.waitForSelector('input[name=username]', { timeout: 5000 }); break; }
    catch (e) { if (i >= 15) throw e; await page.waitForTimeout(2000); }
  }
  if (name !== 'login') {
    // Identifiants du lab, ceux du compose.yaml de l'étape.
    await page.fill('input[name=username]', 'hopla');
    await page.fill('input[name=password]', 'hopla');
    await page.press('input[name=password]', 'Enter');
    await page.waitForSelector('#logout', { timeout: 15000 });
    await page.goto(BASE + '/' + SHOTS[name].hash);
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(1500);
    // Juste après le démarrage, le serveur n'a pas encore ses statistiques : on recharge jusqu'à les avoir.
    for (let i = 0; i < 20 && await page.isVisible('text=Node statistics not available'); i++) {
      await page.waitForTimeout(3000); await page.reload(); await page.waitForLoadState('networkidle'); await page.waitForTimeout(1500);
    }
    const open = SHOTS[name].open;
    if (open) {  // une section repliée par défaut : on l'ouvre, comme l'apprenant
      await page.click(`h2:text-is("${open}")`);
      await page.waitForTimeout(1000);
    }
  }
  const file = path.join(outDir, `01-rabbitmq-${name}.png`);
  const clip = SHOTS[name].clip;  // l'écran de connexion : le formulaire seul, sans la page blanche dessous
  await page.screenshot(clip ? { path: file, clip: { x: 0, y: 0, width: 1280, height: clip } } : { path: file, fullPage: true });
  console.log('capture', file);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
