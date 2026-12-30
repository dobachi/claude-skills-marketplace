// Click an image to see it over the whole window. preview_hub.py inlines this file into the pages it
// makes; review_server.py injects it into every page it serves. No dependency, no request.
// Left alone: images inside links and buttons, icons, anything the page already handles itself
// (its own dialog, preventDefault, a pointer cursor), and any subtree marked data-zoom-skip.
(() => {
  if (window.__pzLoaded) return; window.__pzLoaded = true;
  const JA = (document.documentElement.lang || navigator.language || '').toLowerCase().startsWith('ja');
  const T = JA ? { title: '画像の全体表示', close: '閉じる（Esc）' } : { title: 'Image, full window', close: 'Close (Esc)' };
  const SKIP = 'a,button,label,summary,dialog,[role=button],[onclick],[data-zoom-skip],.mxgraph,.js-plotly-plot,#rv-panel';
  const MIN = 64; // smaller than this on screen is an icon
  const css = document.createElement('style');
  css.textContent = `.pz-on{cursor:zoom-in}
#pz{position:fixed;inset:0;box-sizing:border-box;width:100vw;height:100vh;height:100dvh;max-width:none;max-height:none;margin:0;padding:0;border:0;background:rgba(10,12,16,.94);overflow:hidden;outline:0}
#pz::backdrop{background:none}
#pz-v{position:absolute;inset:0;overflow:auto;display:flex;overscroll-behavior:contain}
#pz-v>*{display:block!important;flex:none!important;margin:auto!important;padding:0!important;border:0!important;max-width:none!important;max-height:none!important;min-width:0!important;min-height:0!important;outline:0!important;transform:none!important;position:static!important;background:#fff;cursor:zoom-in}
#pz.pz-big #pz-v>*{cursor:zoom-out}
#pz-x{position:absolute;top:max(10px,env(safe-area-inset-top,0px));right:max(18px,env(safe-area-inset-right,0px));width:40px;height:40px;border:1px solid #4a5462;border-radius:20px;background:#1a212b;color:#e6eaf0;font:22px/1 system-ui,sans-serif;cursor:pointer;padding:0}
@media print{#pz{display:none}}`;
  document.head.appendChild(css);

  // the image or drawing under the pointer, if a click on it is ours to take
  function pick(t) {
    if (!t || !t.closest) return null;
    let el = t.closest('img,svg'); if (!el) return null;
    while (el.ownerSVGElement) el = el.ownerSVGElement;
    if (el.closest(SKIP) || (el.tagName !== 'IMG' && t.closest('a'))) return null;
    const r = el.getBoundingClientRect();
    if (r.width < MIN || r.height < MIN || (el.tagName === 'IMG' && !el.naturalWidth)) return null;
    return getComputedStyle(t).cursor === 'pointer' ? null : el;
  }

  let d, view, pic, w, h, fit, big, from;
  function build() {
    d = document.createElement('dialog'); d.id = 'pz'; d.tabIndex = -1; d.setAttribute('aria-label', T.title);
    d.setAttribute('data-rv-skip', '');
    d.innerHTML = `<div id="pz-v"></div><button id="pz-x" type="button" title="${T.close}" aria-label="${T.close}">×</button>`;
    document.body.appendChild(d); view = d.firstChild;
    d.addEventListener('click', e => { if (pic && pic.contains(e.target)) size(!big, e); else d.close(); });
    d.addEventListener('close', () => { view.textContent = ''; pic = null; if (from) from.focus({ preventScroll: true }); });
  }
  function size(on, e) { // on: enlarged and scrollable, keeping the clicked point under the pointer
    const r = pic.getBoundingClientRect(), fx = e ? (e.clientX - r.left) / r.width : .5, fy = e ? (e.clientY - r.top) / r.height : .5;
    big = on; d.classList.toggle('pz-big', on);
    const s = on ? Math.max(1, fit * 2) : fit;
    pic.style.setProperty('width', w * s + 'px', 'important'); pic.style.setProperty('height', h * s + 'px', 'important');
    if (on && e) { view.scrollLeft = w * s * fx - e.clientX; view.scrollTop = h * s * fy - e.clientY; }
  }
  function measure() {
    fit = Math.min(d.clientWidth / w, d.clientHeight / h);
    if (pic.dataset.pzRaster) fit = Math.min(fit, 2); // a small bitmap blown up further is only blur
  }
  function show(el) {
    if (!d) build();
    const r = el.getBoundingClientRect(), img = el.tagName === 'IMG';
    if (img) { pic = new Image(); pic.src = el.currentSrc || el.src; pic.alt = el.alt; }
    else { pic = el.cloneNode(true); pic.classList.remove('rv-on', 'pz-on'); }
    const vector = !img || /^data:image\/svg|\.svg([?#]|$)/i.test(pic.src);
    // a drawing may have no size of its own: use the one it has on the page
    w = vector ? r.width : el.naturalWidth; h = vector ? r.height : el.naturalHeight;
    if (!vector) pic.dataset.pzRaster = '1';
    if (!img && !pic.getAttribute('viewBox')) pic.setAttribute('viewBox', `0 0 ${w} ${h}`);
    from = document.activeElement; view.replaceChildren(pic); d.showModal(); d.focus(); measure(); size(false);
  }

  // on window, so that the page's own click handlers have run and can be respected
  addEventListener('click', e => {
    if (e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || document.querySelector('dialog[open]')) return;
    const el = pick(e.target); if (el) show(el);
  });
  addEventListener('mouseover', e => { const el = pick(e.target); if (el) el.classList.add('pz-on'); });
  // while open, keys belong to the image: Esc must not also close the comment panel behind it
  addEventListener('keydown', e => {
    if (!d || !d.open) return;
    e.stopPropagation(); if (e.key === 'Escape') { e.preventDefault(); d.close(); }
  }, true);
  addEventListener('resize', () => { if (d && d.open) { measure(); size(big); } });
})();
