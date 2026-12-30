// Comment layer injected by review_server.py into every served HTML page.
// Every item (heading, paragraph, list item, table row, figure, image...) gets a 💬 button.
// A page can steer it: data-cid="stable-id" / data-clabel="label" on an element, data-rv-skip to exclude a subtree.
// Grids (spreadsheets): inside [data-rv-click] every [data-cid] is an item without a button of its own. Double-click comments on it;
// a single click does when the panel is open or the item has comments. A button with data-rv-for="<cid>" comments on that item.
// Before an item is scrolled to, it gets an "rv-show" event, so a page with tabs can bring it up. <html data-rv-live> reloads on rebuild.
(() => {
  if (window.__rvLoaded) return; window.__rvLoaded = true;
  const API = '/_review/api/comments';
  const PAGE = location.pathname.replace(/\/index\.html?$/, '/');
  const JA = (document.documentElement.lang || navigator.language || '').toLowerCase().startsWith('ja');
  const T = JA ? {
    fab: 'コメント', title: 'コメント', export: 'Markdown で書き出す', close: '閉じる', here: 'この箇所', open: '未解決', all: 'すべて',
    hint: '項目の 💬 を押すか、ページ全体へのコメントを書く', ph: 'コメント（Ctrl+Enter で送信、Esc で閉じる）', name: '名前（任意）', send: '送信', stale: 'このページは更新された。', reload: '再読み込み',
    resolve: '解決', reopen: '未解決に戻す', reply: '返事', replyTo: '↳ 返事: ', cancel: '取り消す', anon: '名前なし', none: 'コメントはまだ無い。', page: 'ページ全体', item: 'この項目にコメント',
    grip: 'コメント欄の幅を変える（ドラッグ、または左右キー。ダブルクリックで戻す）',
    guess: '書いた後に内容が変わった。位置は推定', gone: '書いた項目は今のページに無い', was: '元の箇所: ',
    offline: 'コメント用のサーバーにつながっていない。コメントはこのブラウザの中だけに保存される。「Markdown で書き出す」で渡してほしい。',
    h: { add: '記入', resolve: '解決', reopen: '未解決に戻す' }, mdTitle: 'へのコメント', res: '[解決] '
  } : {
    fab: 'Comments', title: 'Comments', export: 'Export Markdown', close: 'Close', here: 'Here', open: 'Open', all: 'All',
    hint: 'Press 💬 on an item, or write about the whole page', ph: 'Comment (Ctrl+Enter to send, Esc to close)', name: 'Name (optional)', send: 'Send', stale: 'This page was rebuilt.', reload: 'Reload',
    resolve: 'Resolve', reopen: 'Reopen', reply: 'Reply', replyTo: '↳ Reply to: ', cancel: 'Cancel', anon: 'anonymous', none: 'No comments yet.', page: 'Whole page', item: 'Comment on this item',
    grip: 'Resize the comment panel (drag or arrow keys; double-click to reset)',
    guess: 'Rewritten since; the position is a guess', gone: 'The item is no longer on this page', was: 'Was: ',
    offline: 'Not connected to the comment server. Comments stay in this browser only; use Export to hand them over.',
    h: { add: 'added', resolve: 'resolved', reopen: 'reopened' }, mdTitle: ' — comments', res: '[resolved] '
  };
  const ITEM = 'h1,h2,h3,h4,h5,h6,p,li,dt,dd,blockquote,pre,figcaption,caption,tbody tr,img,svg';
  const SKIP = '#rv-panel,#rv-fab,.rv-i,[data-rv-skip],script,style,noscript,template';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const txt = el => { if (el.getAttribute('aria-label') || el.getAttribute('alt')) return (el.getAttribute('aria-label') || el.getAttribute('alt')).trim();
    const c = el.cloneNode(true); c.querySelectorAll('.rv-i').forEach(x => x.remove()); return (c.textContent || '').trim().replace(/\s+/g, ' '); };
  const lt = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19); };
  let CM = [], online = true, cur = null, tab = 'here', replyTo = null;
  const byId = {}, GLOBAL = { dataset: { cid: '_page', clabel: T.page } };

  // ---- give every item a stable id and a button
  const anchorOf = el => { let a = el.parentElement; while (a && a !== document.body) { if (a.id && !a.closest(SKIP)) return a; a = a.parentElement; } return null; };
  const counters = {}, counted = new Set();
  // a paragraph inside a list item, a table row or a quote belongs to that outer item; icons inside links and buttons are not items
  const OUTER = 'li,dt,dd,blockquote,caption,tbody tr';
  const items = [...document.body.querySelectorAll(ITEM)].filter(el => !el.closest(SKIP) && !el.closest('[data-rv-click]') &&
    !(el.matches('p,pre,blockquote,figcaption,h1,h2,h3,h4,h5,h6') && el.parentElement && el.parentElement.closest(OUTER)) &&
    !(el.matches('img,svg') && el.parentElement && el.parentElement.closest('button,a,svg,' + OUTER)) &&
    (el.matches('img,svg') || txt(el).length > 0));
  items.forEach(el => {
    const a = anchorOf(el);
    let cid = el.dataset.cid || el.id;
    if (!cid) {
      // a heading that opens an anchored block speaks for that block
      if (/^H[1-6]$/.test(el.tagName) && a && !byId[a.id] && a.querySelector('h1,h2,h3,h4,h5,h6') === el) cid = a.id;
      else { const base = a ? a.id : 'body', k = base + '/' + el.tagName.toLowerCase(); counters[k] = (counters[k] || 0) + 1; cid = k + counters[k]; counted.add(cid); }
    }
    el.dataset.cid = cid;
    const head = a && a.querySelector('h1,h2,h3,h4,h5,h6');
    const ctx = head && head !== el ? txt(head).slice(0, 40) + ' ／ ' : '';
    const t = txt(el); el.dataset.clabel = el.dataset.clabel || (ctx + (t ? (t.length > 60 ? t.slice(0, 60) + '…' : t) : el.tagName.toLowerCase()));
    byId[cid] = el;
    const b = document.createElement('button'); b.type = 'button'; b.className = 'rv-i'; b.title = T.item; b.innerHTML = '💬<span></span>';
    let q = ''; b.addEventListener('pointerdown', () => { const s = getSelection(); q = (s && s.rangeCount && el.contains(s.anchorNode)) ? s.toString().trim() : ''; });
    b.onclick = e => { e.preventDefault(); e.stopPropagation(); select(el, q); };
    if (el.matches('img,svg')) el.insertAdjacentElement('afterend', b);
    else if (el.tagName === 'TR') (el.lastElementChild || el).appendChild(b);
    else el.appendChild(b);
    b._for = el;
  });

  document.querySelectorAll('[data-rv-click]').forEach(g => {
    g.querySelectorAll('[data-cid]').forEach(el => { byId[el.dataset.cid] = el; });
    const hit = e => { const el = e.target.closest('[data-cid]'); return el && g.contains(el) ? el : null; };
    g.addEventListener('click', e => { const el = hit(e); if (el && ($('#rv-panel').classList.contains('rv-open') || el.classList.contains('rv-mark'))) select(el, ''); });
    g.addEventListener('dblclick', e => { const el = hit(e); if (el) { getSelection().removeAllRanges(); select(el, ''); } });
  });
  document.querySelectorAll('[data-rv-for]').forEach(b => { b.hidden = false; b.addEventListener('click', () => { const el = byId[b.dataset.rvFor]; if (el) select(el, ''); }); });
  // a cell's label is taken when it is used: thousands of them are not worth preparing
  const labelOf = el => { const d = el.dataset; if (d.clabel) return d.clabel; const t = txt(el); return d.cid.replace('/', '!') + (t ? ': ' + (t.length > 60 ? t.slice(0, 60) + '…' : t) : ''); };
  // ---- find a comment's item again after the page was edited (review_anchor.js)
  const say = el => txt(el) || (el.tagName === 'IMG' && !/^data:/.test(el.src) ? el.src.split('/').pop() : '');
  // slide ids (s9, p9) are page numbers: they move like any counted id
  const PLACES = items.map(el => ({ cid: el.dataset.cid, text: say(el), nav: !!el.closest('nav,[role=navigation],[role=doc-toc]'), fixed: !counted.has(el.dataset.cid) && !/^[sp]\d+$/.test(el.dataset.cid) }));
  // a server started before review_anchor.js existed serves this file alone: comments then stay on their ids
  const FINDER = typeof RVAnchor === 'undefined' ? null : RVAnchor;
  // in a spreadsheet the cell address is the identity: another cell that says the same is not the same cell
  const GRID = !!document.querySelector('[data-rv-click]');
  const found = new WeakMap();
  // a mark in the text (comment_marks.py) is certain: it sits in the item, or right before one that cannot hold it
  function marked(c) {
    if (!c.id) return null;
    const m = [...document.querySelectorAll('[id="rv-' + CSS.escape(c.id) + '"]')].find(x => !x.closest('nav,[role=navigation],[role=doc-toc]')); if (!m) return null;
    let el = m; while (el && el !== document.body && byId[el.dataset.cid] !== el) el = el.parentElement;
    if (!el || el === document.body) el = items.find(x => m.compareDocumentPosition(x) & Node.DOCUMENT_POSITION_FOLLOWING);
    return el ? { cid: el.dataset.cid, how: el.dataset.cid === c.target ? 'same' : 'moved' } : null;
  }
  const loc = c => { const n = (c.replies || []).length, f = found.get(c); if (f && f.n === n) return f; const r = { ...(marked(c) || (FINDER && !GRID ? FINDER.locate(c, PLACES) : { cid: c.target, how: c.target === '_page' || byId[c.target] ? 'same' : 'gone' })), n }; found.set(c, r); return r; };
  const anchorFor = el => { const i = items.indexOf(el); if (i < 0) return undefined; const t = (j, n) => PLACES[j] ? PLACES[j].text.slice(0, n) : ''; return { text: t(i, 400), prev: t(i - 1, 200), next: t(i + 1, 200) }; };

  // ---- panel
  const wrap = document.createElement('div');
  wrap.innerHTML = `<button id="rv-fab" type="button">💬 ${T.fab} <span id="rv-n">0</span></button>
<aside id="rv-panel" aria-label="${T.title}"><div id="rv-grip" role="separator" aria-orientation="vertical" tabindex="0" title="${T.grip}" aria-label="${T.grip}"></div><div class="rv-h"><b>${T.title}</b><button class="rv-btn rv-2" id="rv-exp" type="button">${T.export}</button><button class="rv-x" id="rv-close" type="button" aria-label="${T.close}">×</button></div>
<div class="rv-b"><div id="rv-warn"></div><div id="rv-stale" class="rv-warn" hidden>${T.stale} <a>${T.reload}</a></div><div class="rv-tabs"><button data-t="here" class="rv-sel" type="button">${T.here}</button><button data-t="open" type="button">${T.open}</button><button data-t="all" type="button">${T.all}</button></div>
<div class="rv-form"><div class="rv-lab"><span id="rv-lab">${T.hint}</span> <a id="rv-cancel" hidden>${T.cancel}</a></div><div class="rv-q" id="rv-q" hidden></div>
<textarea id="rv-text" placeholder="${T.ph}"></textarea><div class="rv-row"><input id="rv-author" placeholder="${T.name}"><span class="rv-sp"></span><button class="rv-btn" id="rv-send" type="button">${T.send}</button></div></div>
<div id="rv-list"></div></div></aside>`;
  document.body.append(...wrap.children);
  const $ = s => document.querySelector(s);

  // ---- layout: on wide screens the open panel pushes the page (CSS); here we keep the reader's place while it reflows
  const root = document.documentElement;
  const topInset = () => { const h = $('#quarto-header'); return h && getComputedStyle(h).position === 'fixed' ? Math.max(0, h.getBoundingClientRect().bottom) : 0; };
  const onScreen = el => { const r = el.getBoundingClientRect(); return r.bottom > topInset() && r.top < innerHeight; };
  // bring an item up: in the middle, or from its beginning when it is too tall for that (the middle would hide where it starts)
  function show(el) {
    if (el.getBoundingClientRect().height <= innerHeight * .7) return el.scrollIntoView({ block: 'center', behavior: 'instant' });
    const was = el.style.scrollMarginTop; el.style.scrollMarginTop = Math.round(Math.max(topInset() + 12, innerHeight * .15)) + 'px';
    el.scrollIntoView({ block: 'start', behavior: 'instant' }); el.style.scrollMarginTop = was;
  }
  let hold = null;
  const fit = () => { // the panel's width is known at once, the page's padding only after its transition
    const open = $('#rv-panel').classList.contains('rv-open');
    root.classList.toggle('rv-tight', open && innerWidth >= 900 && root.clientWidth - $('#rv-panel').offsetWidth < 700);
  };
  addEventListener('resize', fit);
  // what the reader is looking at: a character of the text a third of the way down (inside "keep" when that is on screen).
  // Not the first item in view: that is often a line of a side bar, which does not scroll and may be hidden by the change.
  const pinned = el => { for (let e = el; e && e !== document.body; e = e.parentElement) { if (/^(fixed|sticky)$/.test(getComputedStyle(e).position)) return true; } return false; };
  function charAt(el, x, y) {
    let n, o;
    if (document.caretPositionFromPoint) { const p = document.caretPositionFromPoint(x, y); if (p) { n = p.offsetNode; o = p.offset; } }
    else if (document.caretRangeFromPoint) { const p = document.caretRangeFromPoint(x, y); if (p) { n = p.startContainer; o = p.startOffset; } }
    if (!n || n.nodeType !== 3 || !n.length || !el.contains(n)) return null;
    const r = document.createRange(); o = Math.min(o, n.length - 1); r.setStart(n, o); r.setEnd(n, o + 1);
    const b = r.getBoundingClientRect(); return b.height && Math.abs(b.top - y) < 80 ? r : null;
  }
  function gaze(keep) {
    const lo = topInset(), line = lo + (innerHeight - lo) / 3;
    const pool = (keep && onScreen(keep) ? [keep] : items.filter(x => onScreen(x) && x.getClientRects().length && !x.closest('nav,[role=navigation],[role=doc-toc]') && !pinned(x)))
      .map(el => { const r = el.getBoundingClientRect(); return { el, r, off: r.top > line ? r.top - line : r.bottom < line ? line - r.bottom : 0 }; })
      .sort((a, b) => a.off - b.off || a.r.height - b.r.height);
    if (!pool.length) return null;
    const { el, r } = pool[0], y = Math.max(r.top + 8, Math.min(line, r.bottom - 8));
    // a long item may show a figure or a gap here: take text a little further off, else the piece at this spot, never its far-off top
    for (const dy of [0, 30, -30, 60, -60, 120, -120, 200, -200]) {
      const yy = y + dy; if (yy < Math.max(lo, r.top) || yy > Math.min(innerHeight, r.bottom)) continue;
      for (const f of [.3, .1, .6]) { const c = charAt(el, r.left + r.width * f, yy); if (c) return c; }
    }
    const e = document.elementFromPoint(r.left + r.width * .3, y); return e && el.contains(e) ? e : el;
  }
  // apply a change that reflows the page, holding what is being read where it is on screen
  function reflow(change, keep, jump) { // jump: just scrolled to "keep", so its beginning is what stays
    // a change on top of one still settling (dragging, a quick open and close) goes on holding the same spot
    const at = hold && hold.keep === keep ? hold.at : jump && keep ? keep : gaze(keep), y = hold && hold.keep === keep ? hold.y : at ? at.getBoundingClientRect().top : 0;
    const me = hold = { at, y, keep }, t0 = performance.now(); let told = false, tall = 0, still = 0;
    change(); fit();
    const step = now => {
      if (hold !== me) return;
      if (at) { const d = at.getBoundingClientRect().top - y; if (Math.abs(d) >= 1) { scrollBy({ top: d, behavior: 'instant' }); still = -1; } }
      if (root.scrollHeight !== tall || (root.getAnimations && root.getAnimations().length)) { tall = root.scrollHeight; still = -1; }
      still++;
      if (now - t0 >= 320 && !told) { told = true; dispatchEvent(new Event('resize')); } // the page's own scripts lay out for the new width
      // a long page on a busy machine takes longer than the transition's nominal time: go on until the layout has come to rest
      if (now - t0 < 450 || (still < 6 && now - t0 < 4000)) { requestAnimationFrame(step); return; }
      hold = null;
      if (keep && $('#rv-panel').classList.contains('rv-open') && !onScreen(keep)) show(keep);
    };
    requestAnimationFrame(step);
  }
  ['wheel', 'touchmove'].forEach(t => addEventListener(t, e => { if (!e.target.closest || !e.target.closest('#rv-panel')) hold = null; }, { passive: true })); // the reader scrolls: let go
  function setOpen(on, keep, jump) {
    const p = $('#rv-panel');
    const change = () => { p.classList.toggle('rv-open', on); root.classList.toggle('rv-push', on); };
    if (p.classList.contains('rv-open') !== on) reflow(change, keep, jump);
    else if (on && keep && !onScreen(keep)) show(keep);
  }
  const panelWidth = () => $('#rv-panel').getBoundingClientRect().width;
  const setWidth = w => { w = Math.round(Math.max(280, Math.min(w, innerWidth * 0.6))); root.style.setProperty('--rv-w', w + 'px'); return w; };
  const saveWidth = w => localStorage.setItem('rv-width', w);
  function initGrip() {
    const g = $('#rv-grip'), saved = parseInt(localStorage.getItem('rv-width'), 10);
    if (saved) root.style.setProperty('--rv-w', saved + 'px'); // CSS clamps it to this window
    root.classList.add('rv-host');
    g.addEventListener('pointerdown', e => {
      if (e.button) return; e.preventDefault(); g.setPointerCapture(e.pointerId); root.classList.add('rv-drag');
      const off = root.clientWidth - e.clientX - panelWidth(); let w = 0;
      const move = ev => reflow(() => { w = setWidth(root.clientWidth - ev.clientX - off); }, cur);
      const up = () => { root.classList.remove('rv-drag'); g.removeEventListener('pointermove', move); g.removeEventListener('lostpointercapture', up); if (w) saveWidth(w); };
      g.addEventListener('pointermove', move); g.addEventListener('lostpointercapture', up);
    });
    g.addEventListener('keydown', e => {
      const d = e.key === 'ArrowLeft' ? 20 : e.key === 'ArrowRight' ? -20 : 0; if (!d) return;
      e.preventDefault(); reflow(() => saveWidth(setWidth(panelWidth() + d)), cur);
    });
    g.addEventListener('dblclick', () => reflow(() => { root.style.removeProperty('--rv-w'); localStorage.removeItem('rv-width'); }, cur));
  }
  initGrip();

  async function load() {
    try { const r = await fetch(API + '?page=' + encodeURIComponent(PAGE), { cache: 'no-store' }); if (!r.ok) throw 0; CM = await r.json(); online = true; }
    catch (e) { online = false; CM = JSON.parse(localStorage.getItem('rv-local:' + PAGE) || '[]'); }
    $('#rv-warn').innerHTML = online ? '' : `<div class="rv-warn">${T.offline}</div>`; render();
  }
  const under = (c, id) => { const t = loc(c).cid; return t === id || t.startsWith(id + '/'); };
  function render() {
    const open = CM.filter(c => !c.resolved); $('#rv-n').textContent = open.length;
    document.querySelectorAll('.rv-i').forEach(b => {
      if (!b._for) return; // a copy made by the page itself (e.g. a cloned heading) has no item behind it
      const id = b._for.dataset.cid, n = open.filter(c => under(c, id)).length;
      b.querySelector('span').textContent = n || ''; b.classList.toggle('rv-has', n > 0); b.classList.toggle('rv-cur', !!cur && cur.dataset.cid === id);
    });
    document.querySelectorAll('.rv-mark').forEach(x => x.classList.remove('rv-mark'));
    open.forEach(c => { const el = byId[loc(c).cid]; if (el && el.closest('[data-rv-click]')) el.classList.add('rv-mark'); });
    const hid = (cur || GLOBAL).dataset.cid;
    let L = tab === 'here' ? CM.filter(c => hid === '_page' ? c.target === '_page' : under(c, hid)) : tab === 'open' ? open : CM;
    L = [...L].reverse();
    const meta = (c, top) => `<div class="rv-m"><b>${esc(c.author || T.anon)}</b><span>${esc((c.ts || '').replace('T', ' '))}</span>${top && (tab !== 'here' || loc(c).cid !== hid) ? `<a data-go="${esc(loc(c).cid)}" data-gid="${esc(c.id)}">${esc(c.label || c.target)}</a>` : ''}<span class="rv-sp"></span>${top ? `<a data-rep="${esc(c.id)}">${T.reply}</a><a data-res="${esc(c.id)}" data-v="${c.resolved ? 0 : 1}">${c.resolved ? T.reopen : T.resolve}</a>` : ''}</div>`;
    $('#rv-list').innerHTML = L.length ? L.map(c => `<div class="rv-c${c.resolved ? ' rv-res' : ''}${replyTo && replyTo.id === c.id ? ' rv-replying' : ''}" data-id="${esc(c.id)}">${meta(c, true)}${T[loc(c).how] ? `<div class="rv-moved">${T[loc(c).how]}${tab === 'here' ? '<br>' + T.was + esc(c.label || c.target) : ''}</div>` : ''}${c.quote ? `<div class="rv-q">${esc(c.quote)}</div>` : ''}<div class="rv-t">${esc(c.text)}</div>${(c.history || []).length > 1 ? `<div class="rv-hist">${c.history.map(h => esc((T.h[h.op] || h.op) + ' ' + (h.ts || '').replace('T', ' ') + (h.by ? ' ' + h.by : ''))).join(' → ')}</div>` : ''}${(c.replies || []).map(r => `<div class="rv-r" data-id="${esc(r.id)}">${meta(r, false)}<div class="rv-t">${esc(r.text)}</div></div>`).join('')}</div>`).join('') : `<p class="rv-empty">${T.none}</p>`;
    $('#rv-list').querySelectorAll('[data-go]').forEach(a => a.onclick = () => go(a.dataset.go, a.dataset.gid));
    $('#rv-list').querySelectorAll('[data-res]').forEach(a => a.onclick = () => resolve(a.dataset.res, a.dataset.v === '1'));
    $('#rv-list').querySelectorAll('[data-rep]').forEach(a => a.onclick = () => startReply(a.dataset.rep));
  }
  function go(id, gid) {
    const el = byId[id];
    if (el) { let d = el.closest('details'); while (d) { d.open = true; d = d.parentElement && d.parentElement.closest('details'); } el.dispatchEvent(new CustomEvent('rv-show', { bubbles: true })); hold = null; show(el); }
    select(el || null, '', '', true);
    // the comment that was clicked: bring it into view in the list and mark it, so it is found among the others on that item
    const c = gid && $('#rv-list').querySelector('.rv-c[data-id="' + CSS.escape(gid) + '"]');
    if (c) { c.classList.add('rv-hit'); c.scrollIntoView({ block: 'nearest' }); setTimeout(() => c.classList.remove('rv-hit'), 2500); }
  }
  function select(el, q, t, jump) {
    document.querySelectorAll('.rv-on').forEach(x => x.classList.remove('rv-on'));
    cur = el; replyTo = null; $('#rv-cancel').hidden = true; if (el && el.classList) el.classList.add('rv-on');
    $('#rv-lab').textContent = '→ ' + labelOf(el || GLOBAL); $('#rv-q').hidden = !q; $('#rv-q').textContent = q || '';
    tab = t || 'here'; document.querySelectorAll('#rv-panel .rv-tabs button').forEach(b => b.classList.toggle('rv-sel', b.dataset.t === tab));
    setOpen(true, el, jump); render(); setTimeout(() => $('#rv-text').focus({ preventScroll: true }), 50);
  }
  // reply mode: the form writes into that comment's thread until it is sent or cancelled
  function startReply(id) {
    const c = CM.find(x => x.id === id); if (!c) return;
    replyTo = c; $('#rv-lab').textContent = T.replyTo + (c.text.length > 50 ? c.text.slice(0, 50) + '…' : c.text);
    $('#rv-cancel').hidden = false; $('#rv-q').hidden = true; render(); $('#rv-text').focus();
  }
  function cancelReply() { replyTo = null; $('#rv-cancel').hidden = true; $('#rv-lab').textContent = '→ ' + labelOf(cur || GLOBAL); render(); }
  function close() { replyTo = null; $('#rv-cancel').hidden = true; setOpen(false, cur); document.querySelectorAll('.rv-on').forEach(x => x.classList.remove('rv-on')); cur = null; render(); }
  const saveLocal = () => localStorage.setItem('rv-local:' + PAGE, JSON.stringify(CM));
  async function send() {
    const text = $('#rv-text').value.trim(); if (!text) return; const t = cur || GLOBAL; const author = $('#rv-author').value.trim();
    localStorage.setItem('rv-author', author);
    if (replyTo) {
      const p = replyTo, rb = { parent: p.id, text, author }; let r = null;
      if (online) { try { const res = await fetch(API, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(rb) }); if (!res.ok) throw 0; r = await res.json(); } catch (e) { online = false; } }
      if (!r) { r = { id: Math.random().toString(36).slice(2, 12), ts: lt(), parent: p.id, page: p.page, target: p.target, label: p.label, text, author }; }
      (p.replies = p.replies || []).push(r); if (!online) saveLocal();
      $('#rv-text').value = ''; cancelReply(); return;
    }
    const body = { page: PAGE, target: t.dataset.cid, label: labelOf(t), quote: $('#rv-q').hidden ? '' : $('#rv-q').textContent, text, author, anchor: anchorFor(cur) };
    if (online) { try { const r = await fetch(API, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); if (!r.ok) throw 0; CM.push(await r.json()); } catch (e) { online = false; } }
    if (!online) { const ts = lt(); CM.push({ ...body, id: Math.random().toString(36).slice(2, 12), ts, resolved: false, history: [{ op: 'add', ts, by: author }] }); saveLocal(); }
    $('#rv-text').value = ''; $('#rv-q').hidden = true; render();
  }
  async function resolve(id, v) {
    const c = CM.find(x => x.id === id); if (!c) return; const by = $('#rv-author').value.trim(), ts = lt();
    c.resolved = v; (c.history = c.history || []).push({ op: v ? 'resolve' : 'reopen', ts, by });
    if (online) { try { await fetch(API + '/resolve', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id, resolved: v, author: by }) }); } catch (e) { } } else saveLocal();
    render();
  }
  function exportMd() {
    const g = {}; CM.forEach(c => (g[c.label || c.target] = g[c.label || c.target] || []).push(c));
    const md = '# ' + (document.title || PAGE) + T.mdTitle + '\n\n' + PAGE + '\n\n' + Object.entries(g).map(([k, v]) => '## ' + k + '\n\n' + v.map(c =>
      `- ${c.resolved ? T.res : ''}${c.author || T.anon} (${(c.ts || '').replace('T', ' ')})${c.quote ? '\n  > ' + c.quote.replace(/\n/g, ' ') : ''}\n  ${c.text.replace(/\n/g, '\n  ')}` + (c.replies || []).map(r => `\n  - ${r.author || T.anon} (${(r.ts || '').replace('T', ' ')})\n    ${r.text.replace(/\n/g, '\n    ')}`).join('')).join('\n')).join('\n\n') + '\n';
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown' }));
    a.download = ((document.title || 'page').replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 60)) + '-comments.md'; a.click();
  }
  $('#rv-author').value = localStorage.getItem('rv-author') || '';
  // the floating button opens on the open comments: the page-level tab is usually empty and reads as 'no comments'
  $('#rv-fab').onclick = () => $('#rv-panel').classList.contains('rv-open') ? close() : select(cur, '', cur ? 'here' : 'open');
  $('#rv-cancel').onclick = cancelReply;
  $('#rv-close').onclick = close;
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && $('#rv-panel').classList.contains('rv-open')) { e.preventDefault(); if (replyTo) { cancelReply(); return; } close(); if (document.activeElement) document.activeElement.blur(); } });
  $('#rv-send').onclick = send; $('#rv-text').addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send(); });
  $('#rv-exp').onclick = exportMd;
  document.querySelectorAll('#rv-panel .rv-tabs button').forEach(b => b.onclick = () => { tab = b.dataset.t; document.querySelectorAll('#rv-panel .rv-tabs button').forEach(x => x.classList.toggle('rv-sel', x === b)); render(); });
  function fromHash() { // #rvc=<comment id> follows the comment; #rv=<item id> is only as stable as the id
    const h = location.hash.match(/^#rvc?=(.+)$/); if (!h) return; const id = decodeURIComponent(h[1]);
    if (!location.hash.startsWith('#rvc=')) return go(id);
    const c = CM.find(x => x.id === id || (x.replies || []).some(r => r.id === id)); if (c) go(loc(c).cid, c.id);
  }
  // ---- a rebuilt page: reload where nothing is lost by it, else offer it. The open panel and its item come back.
  const KEEP = 'rv-keep:' + PAGE, live = root.hasAttribute('data-rv-live');
  let kept = null, tag = null;
  try { kept = JSON.parse(sessionStorage.getItem(KEEP)); sessionStorage.removeItem(KEEP); } catch (e) { }
  function reload() {
    sessionStorage.setItem(KEEP, JSON.stringify({ open: $('#rv-panel').classList.contains('rv-open'), at: cur && { target: cur.dataset.cid, label: labelOf(cur), anchor: anchorFor(cur) }, tab, text: $('#rv-text').value, reply: replyTo && replyTo.id }));
    location.reload();
  }
  $('#rv-stale a').onclick = reload;
  async function fresh() {
    if (!online || document.hidden) return;
    try {
      const r = await fetch(location.pathname, { method: 'HEAD', cache: 'no-store' }), t = r.ok && r.headers.get('ETag');
      if (!t) return;
      if (!tag) tag = t;
      if (t === tag) return;
      if (live && !$('#rv-text').value.trim()) reload();
      else { $('#rv-stale').hidden = false; $('#rv-fab').classList.add('rv-new'); }
    } catch (e) { }
  }
  setInterval(fresh, live ? 2000 : 15000); document.addEventListener('visibilitychange', fresh); fresh();
  load().then(() => {
    if (kept && kept.open) { select(kept.at && byId[loc(kept.at).cid] || null, '', kept.tab); if (kept.reply) startReply(kept.reply); $('#rv-text').value = kept.text || ''; }
    else fromHash();
  });
  addEventListener('hashchange', fromHash);
  setInterval(() => {
    if (!online || document.hidden) return;
    fetch(API + '?page=' + encodeURIComponent(PAGE), { cache: 'no-store' }).then(r => r.json()).then(d => {
      if (JSON.stringify(d.map(c => [c.id, c.resolved, (c.replies || []).length])) !== JSON.stringify(CM.map(c => [c.id, c.resolved, (c.replies || []).length]))) { CM = d; render(); }
    }).catch(() => { });
  }, 15000);
})();
