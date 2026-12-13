// Captures de Kong Manager pour l'étape 03, prises sur la vraie pile du lab.
// Appelé par replay-03.py quand HOPLA_CAPTURES=<dossier> est défini : une capture par appel, au bon moment du rejeu.
// Usage : node kit/tools/captures-03.cjs <nom> <dossier>   (Playwright 1.6x et son Chromium, trouvés par NODE_PATH)
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE = 'http://localhost:28742';
const SHOTS = {
  overview: { path: '/', text: 'Node Details' },
  routes: { path: '/routes', text: 'rides' },
  consumers: { path: '/consumers', text: 'partner-acme' },
  plugins: { path: '/plugins', text: 'Key Authentication' },
  'new-consumer': { path: '/consumers/create', text: 'New Consumer', create: 'driver-app' },
};

(async () => {
  const [name, outDir] = process.argv.slice(2);
  if (!SHOTS[name] || !outDir) { console.error(`usage : captures-03.cjs <${Object.keys(SHOTS).join('|')}> <dossier>`); process.exit(2); }
  fs.mkdirSync(outDir, { recursive: true });
  const shot = SHOTS[name];
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 600 }, deviceScaleFactor: 2, locale: 'en-US' });
  // Kong Manager répond quelques secondes après le proxy.
  for (let i = 0; ; i++) {
    try { await page.goto(BASE + shot.path); await page.getByText(shot.text).first().waitFor({ timeout: 5000 }); break; }
    catch (e) { if (i >= 15) throw e; await page.waitForTimeout(2000); }
  }
  await page.waitForLoadState('networkidle');
  if (shot.create) {  // le geste de l'apprenant : un nom, puis Save ; Kong refuse sans base de données
    await page.getByPlaceholder('Enter a unique username').fill(shot.create);
    await page.getByRole('button', { name: 'Save' }).click();
    await page.getByText('when not using a database').waitFor({ timeout: 10000 });
  }
  await page.waitForTimeout(800);
  const file = path.join(outDir, `03-kong-${name}.png`);
  await page.screenshot({ path: file });
  console.log('capture', file);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
