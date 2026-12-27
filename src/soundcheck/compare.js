// soundcheck Compare panel: one transport for all files, picture and sound switch together.
// Data: #cmp-data (layers.json from dipstik + sources + plot axes), built by index.py.
document.addEventListener('DOMContentLoaded', () => {   // the plots come after this script
  const D = JSON.parse(document.getElementById('cmp-data').textContent);
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const root = $('#compare'), stage = $('.stage', root), wrap = $('.stage-wrap', root);
  const head = $('.playhead', stage), region = $('.region', stage), readout = $('.readout', root);
  const T = D.n_frames * D.hop_s;                       // seconds across the layer images
  const lagOf = Object.fromEntries(D.files.map(f => [f.label, f.lag_s]));
  const gains = D.sources.filter(s => s.gain_db != null).map(s => s.gain_db);
  const gmax = gains.length ? Math.max(...gains) : 0;
  const S = D.sources.map(s => {
    const el = new Audio(s.src); el.preload = 'auto';
    return { ...s, el, vol: s.gain_db == null ? 1 : Math.pow(10, (s.gain_db - gmax) / 20) };
  });
  let cur = 0, lastOther = Math.min(1, D.files.length - 1), mode = 'spec', loop = null, playing = false, zoom = 1;

  const tOf = i => S[i].el.currentTime - S[i].lag;    // position in the first file's time
  const fmt = t => t.toFixed(t < 10 ? 3 : 2);
  const hz = f => f >= 1000 ? (f / 1000).toFixed(2) + ' kHz' : Math.round(f) + ' Hz';

  function fade(el, to, done) {
    const from = el.volume, n = 6; let k = 0;
    const id = setInterval(() => {
      k++; el.volume = Math.max(0, Math.min(1, from + (to - from) * k / n));
      if (k >= n) { clearInterval(id); done && done(); }
    }, 3);
  }

  function legend(fi) {
    const f = D.files[fi], el = $('.legend', root);
    if (!f || !f.change_shares || (mode !== 'changes' && !S[cur].residue)) { el.innerHTML = ''; return; }
    const k = v => v >= 1000 ? (v / 1000).toFixed(1) + 'k' : Math.round(v);
    el.innerHTML = ['adds', 'louder', 'same', 'quieter', 'lacks'].map(c => {
      const s = f.change_shares[c] || { share: 0, band_hz: null };
      const band = s.band_hz ? ` <small>${k(s.band_hz[0])}-${k(s.band_hz[1])} Hz</small>` : '';
      return `<span><i style="background:${D.colors[c]}"></i>${f.label} ${c} ${Math.round(100 * s.share)}%${band}</span>`;
    }).join('') + `<span class=meta>vs ${D.base}; same = within &plusmn;${D.dead_db} dB</span>`;
  }

  function picture() {
    const s = S[cur], fi = s.file;
    if (fi > 0) lastOther = fi;
    const show = (mode === 'changes' || s.residue) ? 'chg-' + (fi > 0 ? fi : lastOther) : 'lay-' + fi;
    $$('img', stage).forEach(im => im.classList.toggle('on', im.dataset.k === show));
    $$('.src', root).forEach(b => b.classList.toggle('on', +b.dataset.i === cur));
    $$('.mode', root).forEach(b => b.classList.toggle('on', b.dataset.m === mode));
    legend(fi > 0 ? fi : lastOther);
  }

  function select(i, tb) {
    if (i < 0 || i >= S.length) return;
    const t = tb ?? tOf(cur), old = S[cur], n = S[i];
    cur = i;
    n.el.currentTime = Math.max(0, t + n.lag);
    if (playing && old !== n) {
      fade(old.el, 0, () => old.el.pause());
      n.el.volume = 0; n.el.play(); fade(n.el, n.vol);
    } else n.el.volume = n.vol;
    picture();
  }
  function play() { const s = S[cur]; s.el.volume = s.vol; s.el.play(); playing = true; $('.play', root).textContent = '\u275a\u275a'; }
  function pause() { S.forEach(s => s.el.pause()); playing = false; $('.play', root).textContent = '\u25b6'; }
  const seek = tb => { S[cur].el.currentTime = Math.max(0, tb + S[cur].lag); };
  S.forEach((s, i) => s.el.addEventListener('ended', () => { if (i === cur && !loop) pause(); }));

  // loop alternation: the first file <-> the last other file picked
  const partner = () => S.findIndex(s => !s.residue && s.file === (S[cur].file === 0 ? lastOther : 0));

  // playheads on the dipstik PNGs (axes from --axes-dir)
  const plotLines = $$('.plot[data-png]').map(p => {
    const ax = D.axes[p.dataset.png]; if (!ax) return null;
    const a = $('a', p), img = $('img', p);
    const lines = ax.axes.map(() => { const d = document.createElement('div'); d.className = 'ph'; a.appendChild(d); return d; });
    a.addEventListener('click', e => {                 // click inside a time axis seeks; elsewhere opens the PNG
      const r = img.getBoundingClientRect(), sc = r.width / ax.width;
      const px = (e.clientX - r.left) / sc, py = (e.clientY - r.top) / sc;
      const hit = ax.axes.find(q => px >= q.x && px <= q.x + q.w && py >= q.y && py <= q.y + q.h);
      if (!hit) return;
      e.preventDefault();
      seek(hit.t0 + (px - hit.x) / hit.w * (hit.t1 - hit.t0) - (lagOf[hit.file] || 0));
    });
    return { ax, img, lines };
  }).filter(Boolean);

  function plotHeads(t) {
    for (const { ax, img, lines } of plotLines) {
      const sc = img.clientWidth / ax.width;
      ax.axes.forEach((q, k) => {
        const tf = t + (lagOf[q.file] || 0), l = lines[k];
        if (!sc || tf < q.t0 || tf > q.t1) { l.style.display = 'none'; return; }
        l.style.display = 'block';
        l.style.left = (q.x + (tf - q.t0) / (q.t1 - q.t0) * q.w) * sc + 'px';
        l.style.top = q.y * sc + 'px'; l.style.height = q.h * sc + 'px';
      });
    }
  }

  function tick() {
    const t = tOf(cur);
    if (loop && playing && (t >= loop.b || S[cur].el.ended)) {
      if ($('#cmp-alt').checked && !S[cur].residue) select(partner(), loop.a); else seek(loop.a);
      if (S[cur].el.paused) S[cur].el.play();
    }
    head.style.left = (100 * t / T) + '%';
    plotHeads(t);
    requestAnimationFrame(tick);
  }

  // time ticks (re-drawn on zoom) and frequency labels
  function ticks() {
    const vis = T / zoom, steps = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 30, 60, 120];
    const st = steps.find(s => vis / s <= 12) || 300;
    const n = Math.floor(T / st);
    $('.ticks', stage).innerHTML = Array.from({ length: n + 1 }, (_, i) =>
      `<span style="left:${100 * i * st / T}%">${+(i * st).toFixed(2)}</span>`).join('');
  }
  const lo = Math.log10(D.f_min), hi = Math.log10(D.f_max);
  $('.fax', root).innerHTML = [50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
    .filter(f => f >= D.f_min && f <= D.f_max)
    .map(f => `<span style="top:${100 * (1 - (Math.log10(f) - lo) / (hi - lo))}%">${f >= 1000 ? f / 1000 + 'k' : f}</span>`).join('');

  // stage: click seeks, drag loops, hover reads out time and frequency, ctrl/alt + wheel (or pinch) zooms
  const box = () => $('img.on', stage)?.getBoundingClientRect() || stage.getBoundingClientRect();
  const xToT = cx => { const r = box(); return Math.min(T, Math.max(0, (cx - r.left) / r.width * T)); };
  const yToF = cy => { const r = box(); const u = 1 - (cy - r.top) / r.height; return Math.pow(10, lo + u * (hi - lo)); };
  function showRegion(a, b) { region.style.display = 'block'; region.style.left = 100 * a / T + '%'; region.style.width = 100 * (b - a) / T + '%'; }
  function clearLoop() { loop = null; region.style.display = 'none'; }
  let drag = null;
  stage.addEventListener('mousedown', e => { drag = { x: e.clientX, t: xToT(e.clientX) }; e.preventDefault(); });
  stage.addEventListener('mousemove', e => {
    const t = xToT(e.clientX), f = yToF(e.clientY);
    readout.textContent = `${fmt(t)} s \u00b7 ${hz(f)}`;
  });
  window.addEventListener('mousemove', e => {
    if (!drag) return;
    if (Math.abs(e.clientX - drag.x) > 4) { drag.moved = true; const t = xToT(e.clientX); showRegion(Math.min(drag.t, t), Math.max(drag.t, t)); }
  });
  window.addEventListener('mouseup', e => {
    if (!drag) return;
    const d = drag; drag = null;
    if (d.moved) {
      const t = xToT(e.clientX); loop = { a: Math.min(d.t, t), b: Math.max(d.t, t) };
      select(cur, loop.a); if (!playing) play();
    } else seek(d.t);
  });
  wrap.addEventListener('wheel', e => {
    if (!(e.ctrlKey || e.altKey)) return;
    e.preventDefault();
    const r = wrap.getBoundingClientRect(), fx = (e.clientX - r.left + wrap.scrollLeft) / stage.offsetWidth;
    zoom = Math.min(64, Math.max(1, zoom * Math.exp(-e.deltaY * 0.01)));
    stage.style.width = (zoom * 100) + '%';
    wrap.scrollLeft = fx * stage.offsetWidth - (e.clientX - r.left);
    ticks();
  }, { passive: false });

  // buttons and keys
  root.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    b.blur();
    if (b.classList.contains('play')) playing ? pause() : play();
    else if (b.classList.contains('src')) select(+b.dataset.i);
    else if (b.classList.contains('mode')) { mode = b.dataset.m; picture(); }
    else if (b.classList.contains('unloop')) clearLoop();
  });
  document.addEventListener('keydown', e => {
    if (e.target.matches?.('input[type=text], textarea, select') || e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key;
    if (k >= '1' && k <= '9') select(+k - 1);
    else if (k === ' ') playing ? pause() : play();
    else if (k === 'c') { mode = 'changes'; picture(); }
    else if (k === 's') { mode = 'spec'; picture(); }
    else if (k === 'a') $('#cmp-alt').checked = !$('#cmp-alt').checked;
    else if (k === 'Escape') clearLoop();
    else if (k === 'ArrowLeft') seek(Math.max(0, tOf(cur) - 0.25));
    else if (k === 'ArrowRight') seek(tOf(cur) + 0.25);
    else return;
    e.preventDefault();
  });

  window.soundcheck = { sources: S, time: () => tOf(cur), current: () => S[cur].label, select, play, pause, seek };
  ticks(); picture(); requestAnimationFrame(tick);
});
