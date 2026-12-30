// Where is the item a comment was written on, now that the page has been edited?
// Positional ids (li7) move to a neighbour when an item is added above, so the id is only a hint:
// the item is found again by what it said, then by what stood around it.
// Pure functions: review_server.py prepends this file to review_layer.js; tests run it in node.
const RVAnchor = (() => {
  const norm = s => String(s || '').normalize('NFKC').replace(/^\s*(p\.?|slide )\d+(?=\s|$)/i, '').replace(/…$/, '').replace(/\s+/g, '').toLowerCase();
  // two characters say enough in Japanese; in Latin script any two long texts share most pairs, so take four
  const width = s => s.length >= 12 && (s.match(/[\x20-\x7e]/g) || []).length > s.length * .6 ? 4 : 2;
  const grams = (s, w) => { const m = new Map(); for (let i = 0; i <= s.length - w; i++) { const g = s.slice(i, i + w); m.set(g, (m.get(g) || 0) + 1); } return m; };
  function sim(a, b) { // 0..1, order-insensitive share of short pieces
    if (!a || !b) return 0; if (a === b) return 1; const w = width(a); if (a.length < w || b.length < w) return 0;
    const A = grams(a, w); let n = 0; for (const [g, k] of grams(b, w)) n += Math.min(k, A.get(g) || 0);
    return 2 * n / (a.length + b.length - 2 * w + 2);
  }
  // what the comment remembers: the anchor saved with it, else the label (section ／ first 60 characters)
  function memory(c) {
    if (c.anchor && c.anchor.text) return { text: norm(c.anchor.text), cut: c.anchor.text.length >= 400 };
    const l = c.label || '', i = l.indexOf(' ／ '), t = i >= 0 ? l.slice(i + 3) : l;
    return { text: norm(t), cut: t.endsWith('…') };
  }
  const base = id => id.includes('/') ? id.slice(0, id.lastIndexOf('/')) : id;
  const tag = id => (id.match(/\/([a-z]+\d?)\d+$/) || [])[1];
  // items: [{cid, text, fixed, nav}] in page order; fixed = the id was given by the page, not counted;
  // nav = a table of contents or menu, which repeats headings and is never where a comment moved to.
  // Returns {cid, how}: same | moved | edited (found) / guess (rewritten, position only) / gone.
  // A comment whose mark was in the page and is not any more: what is only a guess then means the item was removed.
  function locate(c, items) {
    const r = find(c, items);
    return r.how === 'guess' && (c.replies || []).some(x => x.mark) ? { cid: r.cid, how: 'gone' } : r;
  }
  function find(c, items) {
    if (c.target === '_page') return { cid: '_page', how: 'same' };
    const said = [...(c.replies || [])].reverse().find(r => r.at); // whoever fixed it said where it is now
    if (said) {
      const q = norm(said.at), hit = q && items.filter(x => !x.nav && norm(x.text).includes(q)).sort((a, b) => a.text.length - b.text.length)[0];
      if (hit) return { cid: hit.cid, how: hit.cid === c.target ? 'same' : 'moved' };
    }
    const at = items.findIndex(x => x.cid === c.target);
    if (at >= 0 && items[at].fixed) return { cid: c.target, how: 'same' };
    const m = memory(c), an = c.anchor || {};
    const beside = (t, i) => t && items[i] && sim(norm(t), norm(items[i].text.slice(0, 200))) > .8 ? 1 : 0;
    let best = -1, top = 0, bs = 0;
    if (m.text) items.forEach((x, i) => {
      const t = norm(x.text), s = sim(m.text, m.cut ? t.slice(0, m.text.length) : t); if (s < .3 || (x.nav && i !== at)) return;
      if (s < .8 && i !== at && tag(x.cid) !== tag(c.target)) return; // another kind of item: only if it says the same
      const score = s + (i === at ? .06 : 0) + (base(x.cid) === base(c.target) ? .05 : 0) + (tag(x.cid) === tag(c.target) ? .03 : 0)
        + (beside(an.prev, i - 1) + beside(an.next, i + 1)) * .05
        - (at >= 0 ? Math.min(Math.abs(i - at), 100) / 5000 : 0);
      if (score > top) { best = i; top = score; bs = s; }
    });
    const found = i => ({ cid: items[i].cid, how: i === at ? (bs > .95 ? 'same' : 'edited') : 'moved' });
    if (best >= 0 && bs >= .55) return found(best);
    // rewritten: take what now stands between the old neighbours
    const near = t => { const n = norm(t); if (n.length < 2) return -1; let b = -1, v = .8; items.forEach((x, i) => { const s = sim(n, norm(String(x.text).slice(0, 200))) - (at >= 0 ? Math.min(Math.abs(i - at), 100) / 5000 : 0); if (s > v) { v = s; b = i; } }); return b; };
    const p = near(an.prev), n = near(an.next);
    if (p >= 0 && n === p + 2) return { cid: items[p + 1].cid, how: 'edited' };
    if (p >= 0 && n === p + 1) return { cid: items[p].cid, how: 'gone' };
    if (p >= 0 && n > p) return { cid: items[best > p && best < n ? best : p + 1].cid, how: 'guess' };
    if (best >= 0 && best === at) return found(best);
    if (at >= 0) return { cid: c.target, how: m.text ? 'guess' : 'same' };
    if (p >= 0 || n > 0) return { cid: items[p >= 0 ? Math.min(p + 1, items.length - 1) : n - 1].cid, how: 'guess' };
    const sec = items.find(x => x.cid === base(c.target));
    return { cid: sec ? sec.cid : c.target, how: 'gone' };
  }
  return { locate, sim, norm };
})();
if (typeof module !== 'undefined') module.exports = RVAnchor;
