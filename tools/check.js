// Render check (adapted from reference/check.js): node tools/check.js <page.html> [outdir]
// Screenshots at 1280 and 390 px in light and dark mode; fails on JS errors or horizontal scroll.
const {chromium} = require('playwright'), path = require('path');
(async () => {
  const f = path.resolve(process.argv[2]), out = process.argv[3] || '.';
  let b;
  try { b = await chromium.launch(); } catch (e) { b = await chromium.launch({channel: 'msedge'}); }
  let bad = 0;
  for (const scheme of ['light', 'dark']) for (const [w, h] of [[1280, 1000], [390, 860]]) {
    const p = await b.newPage({viewport: {width: w, height: h}, colorScheme: scheme}), e = [];
    p.on('pageerror', x => e.push(x.message)); p.on('console', m => { if (m.type() === 'error') e.push(m.text()); });
    await p.goto('file://' + f); await p.waitForTimeout(600);
    const r = await p.evaluate(() => ({
      cards: document.querySelectorAll('.card').length, moved: document.querySelectorAll('.card.moved').length, stats: document.querySelectorAll('.card .sx').length, fd: document.querySelectorAll('.fdp').length,
      bold: document.querySelectorAll('.fdp b').length, tiles: document.querySelectorAll('#summary .tile').length,
      sections: document.querySelectorAll('section.game').length, hscroll: document.documentElement.scrollWidth > innerWidth}));
    await p.screenshot({path: path.join(out, `check-${scheme}-${w}.png`)});
    console.log(scheme, w, JSON.stringify(r), 'errors:', e.length ? e : 'none');
    if (e.length || r.hscroll || !r.cards) bad++;
    await p.close();
  }
  await b.close();
  process.exit(bad ? 1 : 0);
})();
