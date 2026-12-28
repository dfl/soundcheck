// soundcheck Compare panel. Two states: what you SEE (a file's spectrogram, or the diff of the
// compared file against the first) and what you HEAR (a file, or a residue). Picking a file sets
// both at the same moment; "diff" changes only the picture; a residue changes only the sound.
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
  const fileSrc = fi => S.findIndex(s => !s.residue && s.file === fi);
  const base = D.files[0].label;

  let hear = 0;                                          // index into S
  let view = 'diff';                                     // 'diff' or a file index
  let other = 1;                                         // the file compared with the first
  let loop = null, alt = false, playing = false, zoom = 1, wipeX = 50;
  const handle = document.createElement('div');
  handle.className = 'wipe-handle'; handle.title = `drag: ${base} on the left, the other file on the right`;
  handle.innerHTML = '<i></i><b></b><span class=la></span><span class=lb></span>';

  const tOf = i => S[i].el.currentTime - S[i].lag;      // position in the first file's time
  const fmt = t => t.toFixed(t < 10 ? 3 : 2);
  const hz = f => f >= 1000 ? (f / 1000).toFixed(2) + ' kHz' : Math.round(f) + ' Hz';

  function fade(el, to, done) {
    const from = el.volume, n = 6; let k = 0;
    const id = setInterval(() => {
      k++; el.volume = Math.max(0, Math.min(1, from + (to - from) * k / n));
      if (k >= n) { clearInterval(id); done && done(); }
    }, 3);
  }

  // --- one joined control: [a | b | b - a ( - +- + )]; the residue parts live inside the b - a tab
  const views = $('.views', root);
  views.classList.add('seg');
  const fileBtn = i => `<button class=file data-f=${i} title="see and hear ${D.files[i].label} (key ${i + 1})">${D.files[i].label}</button>`;
  views.innerHTML = fileBtn(0) + `<button class=wipebtn title="wipe: drag the divider, ${base} left, the other file right (key w)">\u25e7</button>`
    + D.files.slice(1).map((_, i) => fileBtn(i + 1)).join('')
    + '<span class=dg title="see the difference; the sound stays (key d)"><span class=dl></span><span class=parts></span></span>';
  const hears = $('.parts', views);

  // residue selector: [- b | both | + b], or one button for a sample residual
  function drawHears() {
    const f = D.files[other], idx = n => S.findIndex(s => s.residue && s.file === other && s.label.endsWith(' ' + n));
    const g = f.residue && f.residue.gain_db != null ? `, raised ${f.residue.gain_db >= 0 ? '+' : ''}${f.residue.gain_db} dB to be audible` : '';
    const opts = [['lacks', '\u2212', `hear the negative part of ${f.label} \u2212 ${base}: what ${f.label} lacks (key -)`],
                  ['both', '\u00b1', 'hear both parts (key 0)'],
                  ['adds', '+', `hear the positive part of ${f.label} \u2212 ${base}: what ${f.label} adds (key + or =)`],
                  ['residual', `${f.label} \u2212 ${base}`, `hear ${f.label} minus ${base}, sample by sample (key -)`]]
      .map(([n, lab, tip]) => [idx(n), lab, tip]).filter(([i]) => i >= 0);
    hears.innerHTML = opts.map(([i, lab, tip]) => `<button class=res data-i=${i} title="${tip}${g}">${lab}</button>`).join('');
  }

  // key: one bar, a's side to b's side, each segment as wide as its share; details on hover
  const MEANS = { lacks: o => `${base} has it, ${o} almost not`, quieter: o => `quieter in ${o}`, same: () => `same (within \u00b1${D.dead_db} dB)`,
                  louder: o => `louder in ${o}`, adds: o => `${o} has it, ${base} almost not` };
  function legend() {
    const f = D.files[other], el = $('.legend', root);
    if (view !== 'diff' || !f.change_shares) { el.innerHTML = ''; return; }
    const k = v => v >= 1000 ? (v / 1000).toFixed(1) + ' kHz' : Math.round(v) + ' Hz';
    const segs = ['lacks', 'quieter', 'same', 'louder', 'adds'].map(c => {
      const s = f.change_shares[c] || { share: 0, band_hz: null }, pct = Math.round(100 * s.share);
      const tip = `${MEANS[c](f.label)}: ${pct}% of the sound` + (s.band_hz ? `, mostly ${k(s.band_hz[0])} to ${k(s.band_hz[1])}` : '');
      return `<span style="background:${D.colors[c]};flex-grow:${Math.max(s.share, 0.015)}" data-tip="${tip}"></span>`;
    }).join('');
    el.innerHTML = `<b>${base}</b><span class=keybar>${segs}</span><b>${f.label}</b><span class=tip></span>`;
  }
  // instant tooltip for the key segments (native titles take a second and are easy to miss)
  const legendEl = $('.legend', root);
  legendEl.addEventListener('mouseover', e => {
    const seg = e.target.closest('[data-tip]'), tip = $('.tip', legendEl);
    if (!seg || !tip) return;
    tip.textContent = seg.dataset.tip;
    // centre on the segment, then clamp so the whole tip stays inside the window
    const host = legendEl.getBoundingClientRect(), r = seg.getBoundingClientRect(), w = tip.offsetWidth, pad = 8;
    const x = Math.min(Math.max(r.left + r.width / 2 - w / 2, pad), document.documentElement.clientWidth - w - pad);
    tip.style.left = (x - host.left) + 'px';
    tip.classList.add('show');
  });
  legendEl.addEventListener('mouseout', e => { if (e.target.closest('[data-tip]')) $('.tip', legendEl)?.classList.remove('show'); });

  function draw() {
    // hearing a residue: the diff with only what that residue contains kept bright
    const res = S[hear].residue && S[hear].file === other ? S[hear].label.split(' ').pop() : null;
    let show = view === 'diff' ? 'chg-' + other : 'lay-' + view;
    if (view === 'diff' && res && $(`img[data-k="chg-${other}-${res}"]`, stage)) show += '-' + res;
    $$('img', stage).forEach(im => { im.classList.toggle('on', im.dataset.k === show); im.classList.remove('wipe'); });
    // wipe view: a underneath, b on top clipped at the divider
    const wiping = view === 'wipe';
    if (wiping) {
      $(`img[data-k="lay-0"]`, stage).classList.add('on');
      const top = $(`img[data-k="lay-${other}"]`, stage);
      top.classList.add('wipe'); top.style.clipPath = `inset(0 0 0 ${wipeX}%)`;
    }
    handle.hidden = !wiping;
    handle.style.left = `clamp(0px, calc(${wipeX}% - 9px), calc(100% - 18px))`;
    const hf = S[hear].residue ? -1 : S[hear].file;
    $$('.file', views).forEach(b => {
      b.classList.toggle('on', +b.dataset.f === view);
      b.classList.toggle('hear', +b.dataset.f === hf);   // underline = what you hear, always shown
    });
    const d = $('.dg', views);
    d.classList.toggle('on', view === 'diff');
    $('.wipebtn', views).classList.toggle('on', view === 'wipe');
    $('.dl', d).textContent = `${D.files[other].label} \u2212 ${base}`;
    $('.la', handle).textContent = base; $('.lb', handle).textContent = D.files[other].label;
    const ab = $('.alt', root);
    ab.hidden = !loop;
    ab.classList.toggle('on', alt);
    ab.textContent = `${base} \u21c4 ${D.files[other].label} each pass`;
    drawHears();
    $$('.res', hears).forEach(b => b.classList.toggle('hear', +b.dataset.i === hear));
    legend();
  }

  let lastFile = 0;
  function setHear(i, tb) {
    if (i < 0 || i >= S.length) return;
    if (!S[i].residue) lastFile = S[i].file;
    const t = tb ?? tOf(hear), old = S[hear], n = S[i];
    hear = i;
    n.el.currentTime = Math.max(0, t + n.lag);
    if (playing && old !== n) {
      fade(old.el, 0, () => old.el.pause());
      n.el.volume = 0; n.el.play(); fade(n.el, n.vol);
    } else n.el.volume = n.vol;
  }
  function pickFile(fi, tb) {                  // see and hear this file
    if (fi < 0 || fi >= D.files.length) return;
    if (fi > 0) other = fi;
    view = fi; setHear(fileSrc(fi), tb); draw();
  }
  function pickDiff() {                       // the whole diff: a residue goes back to the file last heard
    if (S[hear].residue) setHear(fileSrc(lastFile));
    view = 'diff'; draw();
  }
  function pickWipe() { view = 'wipe'; wipeX = 50; draw(); }
  function pickRes(i) { setHear(i); view = 'diff'; draw(); }

  function play() { const s = S[hear]; s.el.volume = s.vol; s.el.play(); playing = true; $('.play', root).textContent = '\u275a\u275a'; }
  function pause() { S.forEach(s => s.el.pause()); playing = false; $('.play', root).textContent = '\u25b6'; }
  const seek = tb => { S[hear].el.currentTime = Math.max(0, tb + S[hear].lag); };
  S.forEach((s, i) => s.el.addEventListener('ended', () => { if (i === hear && !loop) pause(); }));

  // end of a loop: switch between the first file and the compared one. The picture follows only
  // when it shows a file, so a diff stays on screen while the sound alternates.
  function alternate(tb) {
    if (S[hear].residue) return seek(tb);
    const fi = S[hear].file === 0 ? other : 0;
    if (view === 'diff' || view === 'wipe') { setHear(fileSrc(fi), tb); draw(); } else pickFile(fi, tb);
  }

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
    const t = tOf(hear);
    if (loop && playing && (t >= loop.b || S[hear].el.ended)) {
      if (alt) alternate(loop.a); else seek(loop.a);
      if (S[hear].el.paused) S[hear].el.play();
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
      `<span style="left:${100 * i * st / T}%"${i === 0 ? ' class=first' : (T - i * st < st * 0.3 ? ' class=last' : '')}>${+(i * st).toFixed(2)}</span>`).join('');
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
  function clearLoop() { loop = null; region.style.display = 'none'; draw(); }
  stage.appendChild(handle);
  let wipeDrag = false;
  handle.addEventListener('mousedown', e => { wipeDrag = true; e.stopPropagation(); e.preventDefault(); });
  window.addEventListener('mousemove', e => {
    if (!wipeDrag) return;
    const r = box(); wipeX = Math.min(100, Math.max(0, (e.clientX - r.left) / r.width * 100)); draw();
  });
  window.addEventListener('mouseup', () => { wipeDrag = false; });
  let drag = null;
  stage.addEventListener('mousedown', e => { drag = { x: e.clientX, t: xToT(e.clientX) }; e.preventDefault(); });
  stage.addEventListener('mousemove', e => { readout.textContent = `${fmt(xToT(e.clientX))} s \u00b7 ${hz(yToF(e.clientY))}`; });
  window.addEventListener('mousemove', e => {
    if (!drag) return;
    if (Math.abs(e.clientX - drag.x) > 4) { drag.moved = true; const t = xToT(e.clientX); showRegion(Math.min(drag.t, t), Math.max(drag.t, t)); }
  });
  window.addEventListener('mouseup', e => {
    if (!drag) return;
    const d = drag; drag = null;
    if (d.moved) {
      const t = xToT(e.clientX); loop = { a: Math.min(d.t, t), b: Math.max(d.t, t) };
      seek(loop.a); if (!playing) play(); draw();
    } else { clearLoop(); seek(d.t); }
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
    const b = e.target.closest('button');
    if (!b) { if (e.target.closest('.dg')) pickDiff(); return; }
    b.blur();
    if (b.classList.contains('play')) playing ? pause() : play();
    else if (b.classList.contains('file')) pickFile(+b.dataset.f);
    else if (b.classList.contains('wipebtn')) pickWipe();
    else if (b.classList.contains('res')) pickRes(+b.dataset.i);
    else if (b.classList.contains('alt')) { alt = !alt; draw(); }
  });
  document.addEventListener('keydown', e => {
    if (e.target.matches?.('input[type=text], textarea, select') || e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key, res = $$('.res', hears);
    if (k >= '1' && k <= '9') pickFile(+k - 1);
    else if (k === 'd') pickDiff();
    else if (k === 'w') pickWipe();
    else if (k === '-' && res[0]) pickRes(+res[0].dataset.i);
    else if (k === '0' && res.length === 3) pickRes(+res[1].dataset.i);
    else if ((k === '=' || k === '+') && res.length) pickRes(+res[res.length - 1].dataset.i);
    else if (k === ' ') playing ? pause() : play();
    else if (k === 'a' && loop) { alt = !alt; draw(); }
    else if (k === 'Escape') clearLoop();
    else if (k === 'ArrowLeft') seek(Math.max(0, tOf(hear) - 0.25));
    else if (k === 'ArrowRight') seek(tOf(hear) + 0.25);
    else return;
    e.preventDefault();
  });

  window.soundcheck = { sources: S, time: () => tOf(hear), hearing: () => S[hear].label,
    seeing: () => view === 'diff' ? 'diff ' + D.files[other].label : view === 'wipe' ? 'wipe ' + wipeX.toFixed(0) : D.files[view].label, pickFile, pickDiff, pickRes, play, pause, seek };
  ticks(); draw(); requestAnimationFrame(tick);
});
