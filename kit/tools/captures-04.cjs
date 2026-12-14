// Captures de l'interface de Consul pour l'étape 04, prises sur la vraie pile du lab.
// Appelé par replay-04.py quand HOPLA_CAPTURES=<dossier> est défini : une capture par appel, au bon moment du rejeu.
// Usage : node kit/tools/captures-04.cjs <nom> <dossier>   (Playwright 1.6x et son Chromium, trouvés par NODE_PATH)
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE = 'http://localhost:28750';
const SHOTS = {
  services: { path: '/ui/dc1/services', text: 'pricing' },
  pricing: { path: '/ui/dc1/services/pricing/instances', text: 'pricing-28713' },
  critical: { path: '/ui/dc1/services/pricing/instances', text: 'pricing-28713' },
};

(async () => {
  const [name, outDir] = process.argv.slice(2);
  if (!SHOTS[name] || !outDir) { console.error(`usage : captures-04.cjs <${Object.keys(SHOTS).join('|')}> <dossier>`); process.exit(2); }
  fs.mkdirSync(outDir, { recursive: true });
  const shot = SHOTS[name];
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 600 }, deviceScaleFactor: 2, locale: 'en-US' });
  for (let i = 0; ; i++) {
    try { await page.goto(BASE + shot.path); await page.getByText(shot.text).first().waitFor({ timeout: 5000 }); break; }
    catch (e) { if (i >= 10) throw e; await page.waitForTimeout(2000); }
  }
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(800);
  const file = path.join(outDir, `04-consul-${name}.png`);
  await page.screenshot({ path: file });
  console.log('capture', file);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
