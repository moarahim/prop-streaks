// Reversal Signal test: node tools/test-reversals.js <page.html> [more pages]
// Checks the page's cards, counts, filters and dashboard against its own PAGE.signals; an NFL page must show none of it.
const {chromium} = require('playwright'), path = require('path'), assert = require('assert');
const look = () => ({
  vis: [...document.querySelectorAll('.card')].filter(c => !c.hidden).map(c => c.dataset.key).sort(), level: state.level, count: document.getElementById('count').textContent,
  btn: Object.fromEntries([...document.querySelectorAll('#f-sig button')].map(b => [b.dataset.v, [+/\((\d+)\)/.exec(b.textContent)[1], b.getAttribute('aria-pressed') === 'true']])),
  dash: Object.fromEntries([...document.querySelectorAll('#rev button')].map(b => [b.dataset.sig, [+b.querySelector('.v').textContent, b.getAttribute('aria-pressed') === 'true']]))});
async function nfl(p) {
  assert.deepEqual(await p.evaluate(() => [document.getElementById('rev').hidden, document.getElementById('f-sig').hidden, document.querySelectorAll('.rev1,.rev2,.revb,.revs,.g-flip').length]), [true, true, 0]);
}
async function nba(p) {
  const all = await p.evaluate(() => props.map(x => ({key: KEY(x), k: x.k, g: x.g, dir: x.dir, name: x.name, verdict: x.verdict, s: (PAGE.signals || {})[KEY(x)]})));
  const q = all.filter(x => x.s && x.s.q), is = {strong: x => q.includes(x) && x.s.t === 1, t2: x => q.includes(x) && x.s.t === 2, rev: x => q.includes(x), none: x => !q.includes(x), all: () => true};
  const keys = f => all.filter(f).map(x => x.key).sort(), click = s => p.evaluate(s => document.querySelector(s).click(), s), has = n => p.evaluate(n => !!document.querySelector(`#f-view button[data-v="${n}"]`), n);
  const sig = v => click(`#f-sig button[data-v="${v}"]`), level = n => click(`#f-view button[data-v="${n}"]`);
  // Cards: style, badge, details and rings match the signal; the purple line-move bar never sits on a reversal card.
  const cards = await p.evaluate(() => Object.fromEntries([...document.querySelectorAll('.card')].map(c => [c.dataset.key, [c.classList.contains('rev1') ? 1 : c.classList.contains('rev2') ? 2 : 0, (c.querySelector('.revb') || {}).textContent || '', c.querySelectorAll('.revs div').length, c.classList.contains('moved')]])));
  all.forEach(x => { const t = q.includes(x) ? x.s.t : 0, c = cards[x.key]; assert.deepEqual(c.slice(0, 3), [t, ['', 'Strong Reversal', 'Reversal'][t], t ? 6 : 0], x.key); if (t) assert(!c[3], x.key); });
  await level(2); await p.waitForTimeout(300);
  assert.deepEqual(await p.evaluate(() => Object.fromEntries(charts.filter(c => c.p.sig).map(c => [KEY(c.p), c.box.querySelectorAll('.g-flip').length]))),
    Object.fromEntries(q.map(x => [x.key, x.s.fl.filter(i => i < 10).length])));
  // Every filter from every streak length: reversals are never left out, and the switch goes back afterwards.
  for (const n of [2, 3, 4, 5, 6, 7]) {
    if (!await has(n)) continue;
    await level(n);
    for (const v of ['strong', 'rev', 'none', 'rev', 'all']) {
      await sig(v); const r = await p.evaluate(look), whole = v === 'strong' || v === 'rev';
      assert.deepEqual(r.vis, keys(x => is[v](x) && (whole || x.k >= n)), `${v} at ${n}+`);
      assert.equal(r.btn[v][0], r.vis.length); assert(r.btn[v][1]); assert.equal(r.level, whole ? Math.min(n, v === 'strong' ? 4 : 3) : n);
    }
  }
  // Dashboard counts filter the cards, and a second tap clears the filter.
  await level(3);
  for (const v of ['strong', 't2']) {
    if (!keys(is[v]).length) continue;
    await click(`#rev button[data-sig="${v}"]`); let r = await p.evaluate(look);
    assert.deepEqual(r.vis, keys(is[v])); assert.equal(r.dash[v][0], r.vis.length); assert(r.dash[v][1]);
    await click(`#rev button[data-sig="${v}"]`); r = await p.evaluate(look); assert.deepEqual(r.vis, keys(x => x.k >= 3)); assert(!r.dash[v][1]);
  }
  // Together with each other filter.
  await sig('rev');
  for (const d of ['O', 'U', 'all']) { await click(`#f-type button[data-v="${d}"]`); assert.deepEqual((await p.evaluate(look)).vis, keys(x => is.rev(x) && (d === 'all' || x.dir === d))); }
  for (const g of [...new Set(all.map(x => x.g))]) { await p.selectOption('#f-game', g); assert.deepEqual((await p.evaluate(look)).vis, keys(x => is.rev(x) && x.g === g)); }
  await p.selectOption('#f-game', 'all');
  if (q.length) {
    await p.fill('#f-q', q[0].name); assert.deepEqual((await p.evaluate(look)).vis, keys(x => is.rev(x) && x.name === q[0].name)); await p.fill('#f-q', '');
    const other = all.find(x => !q.includes(x));
    await p.evaluate(ks => ks.forEach(toggleFav), [q[0].key, other.key]); await click('#f-fav button[data-v="fav"]');
    assert.deepEqual((await p.evaluate(look)).vis, [q[0].key]); await sig('none'); assert.deepEqual((await p.evaluate(look)).vis, [other.key]);
    // A click on a favorite clears the reversal filter when that hides its card.
    await sig('rev'); await click('#f-fav button[data-v="all"]');
    await p.evaluate(k => jump(byKey[k]), other.key); const r = await p.evaluate(look); assert(r.vis.includes(other.key) && r.btn.all[1]);
    await sig('rev');
  }
  if (await p.evaluate(() => GR)) for (const v of ['hit', 'held', 'void']) { await click(`#f-res button[data-v="${v}"]`); assert.deepEqual((await p.evaluate(look)).vis, keys(x => is.rev(x) && x.verdict === v)); }
  return `${keys(is.strong).length} strong, ${keys(is.t2).length} tier 2`;
}
(async () => {
  const b = await chromium.launch();
  await Promise.all(process.argv.slice(2).map(async f => {
    const p = await (await b.newContext({viewport: {width: 1280, height: 1000}})).newPage(), err = [];
    p.on('pageerror', e => err.push(e.message));
    await p.goto('file://' + path.resolve(f)); await p.waitForTimeout(400);
    const r = await p.evaluate(() => PAGE.league) === 'nba' ? await nba(p) : (await nfl(p), 'no signal shown');
    assert.deepEqual(err, []); console.log(`ok ${path.basename(f)}: ${r}`);
  }));
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
