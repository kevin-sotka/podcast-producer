/* Podcast video stage.
   Everything on screen is a pure function of time: window.seek(t) draws the frame
   for second t, with no CSS transitions or timers, so renders are repeatable and
   can be split across workers. Scene types live in TYPES below; the episode's
   timeline.json (from build_timeline.py) says which scenes run when. */

const Q = new URLSearchParams(location.search);
const EP = '/ep/';                       // render.py serves the episode folder here
const asset = f => EP + 'assets/' + f;
const SHOW = f => '/show/' + f;          // ...and the show folder here (logo)
const SVGNS = 'http://www.w3.org/2000/svg';

let TL, FPS, DUR, AUDIO_DUR;
const IMGS = {};
const SCENES = [];

/* ---------- easing helpers ---------- */
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ss = x => { x = clamp(x); return x * x * (3 - 2 * x); };
const ramp = (t, a, d = 0.6) => ss((t - a) / d);
const lerp = (a, b, p) => a + (b - a) * p;
const eOut = x => 1 - Math.pow(1 - clamp(x), 3);
const el = html => { const d = document.createElement('div'); d.innerHTML = html.trim(); return d.firstElementChild; };
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const ROMAN = ['', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X'];
function rng(seed) { let s = seed >>> 0 || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
function svg(inner, cls = '') { return `<svg class="${cls}" viewBox="0 0 1920 1080" xmlns="${SVGNS}">${inner}</svg>`; }
const $ = (root, sel) => root.querySelector(sel);
const $$ = (root, sel) => [...root.querySelectorAll(sel)];

/* Words spoken inside [a, b), from the caption track (already in story spelling). */
function wordsBetween(a, b) {
  const out = [];
  for (const c of TL.captions) for (const w of c.words) if (w.s >= a - 0.05 && w.s < b) out.push(w);
  return out;
}

/* ---------- reusable visual pieces ---------- */
function backdrop(src) { return `<div class="backdrop" style="background-image:url('${asset(src)}')"></div>`; }

function cardBox(src, maxW = 1480, maxH = 740) {
  const im = IMGS[src];
  const ar = im.naturalWidth / im.naturalHeight;
  let w = Math.min(maxW, maxH * ar), h = w / ar;
  return { w, h, ar };
}

/* ======================================================================
   Scene types. build(s) returns the element; update(s, t, lt) draws it.
   lt = seconds since the scene began; s.until = when the next scene takes over.
   ====================================================================== */
const TYPES = {

  title: {
    nocap: true,
    build(s) {
      const e = TL.episode;
      return el(`<div class="scene title">
        <div class="cover" style="background-image:url('${asset(s.src)}')"></div>
        <div class="shade"></div>
        <div class="txt">
          <div class="eyebrow">${esc(TL.show)}${e.number != null ? ` &middot; ${esc(TL.brand.episode_label)} ${e.number}` : ''}</div>
          <div class="rule" style="margin-top:22px"></div>
          <h1>${esc(e.title)}</h1>
          <div class="sub">${esc(e.subtitle)}</div>
        </div></div>`);
    },
    update(s, t, lt, node) {
      $(node, '.cover').style.transform = `scale(${lerp(1.0, 1.08, lt / (s.until - s.at + 1))})`;
      $(node, '.cover').style.transformOrigin = '62% 70%';
      const eb = $(node, '.eyebrow'), r = $(node, '.rule'), h = $(node, 'h1'), sub = $(node, '.sub');
      eb.style.opacity = ramp(lt, 0.2, 0.8);
      r.style.transform = `scaleX(${ramp(lt, 0.4, 1.0)})`;
      const hp = ramp(lt, 0.5, 1.0); h.style.opacity = hp; h.style.transform = `translateY(${(1 - hp) * 30}px)`;
      const sp = ramp(lt, 2.0, 0.9); sub.style.opacity = sp; sub.style.transform = `translateY(${(1 - sp) * 20}px)`;
    },
    fadeIn: 0.5,
  },

  photo: {
    build(s) {
      const im = IMGS[s.src];
      const ar = im.naturalWidth / im.naturalHeight;
      const cover = s.frame === 'cover' || (s.frame !== 'card' && ar > 1.6 && im.naturalWidth >= 1600);
      s._cover = cover;
      let inner;
      if (cover) inner = `<div class="cover" style="background-image:url('${asset(s.src)}')"></div>`;
      else {
        const b = cardBox(s.src);
        inner = `<div class="card-wrap"><div class="card" style="width:${b.w}px;height:${b.h}px"><img src="${asset(s.src)}"></div></div>`;
      }
      return el(`<div class="scene photo">${backdrop(s.src)}${inner}
        ${s.credit ? `<div class="credit">${esc(s.credit)}</div>` : ''}</div>`);
    },
    update(s, t, lt, node) {
      const kb = s.kb || [[1, 50, 50], [1.08, 50, 50]];
      const p = clamp(lt / (s.until - s.at + 0.8));
      const sc = lerp(kb[0][0], kb[1][0], p), x = lerp(kb[0][1], kb[1][1], p), y = lerp(kb[0][2], kb[1][2], p);
      const target = $(node, s._cover ? '.cover' : '.card');
      target.style.transformOrigin = `${x}% ${y}%`;
      target.style.transform = `scale(${sc})` + (s._cover ? '' : ` rotate(${s.tilt || 0}deg)`);
      $(node, '.backdrop').style.transform = `scale(${1 + p * 0.05})`;
      const cr = $(node, '.credit'); if (cr) cr.style.opacity = ramp(lt, 0.8, 0.8) * 0.9;
    },
  },

  chapter: {
    nocap: true,
    build(s) {
      return el(`<div class="scene chapter"><div class="paper"></div>
        <div class="cover" style="background-image:url('${asset(s.src)}');opacity:.16;filter:grayscale(.4) blur(2px)"></div>
        <div class="inner"><div class="eyebrow">Chapter ${esc(s.num)}</div><div class="rule"></div><h2>${esc(s.title)}</h2></div></div>`);
    },
    update(s, t, lt, node) {
      $(node, '.cover').style.transform = `scale(${lerp(1.05, 1.14, lt / 5)})`;
      $(node, '.eyebrow').style.opacity = ramp(lt, 0.05, 0.5);
      $(node, '.rule').style.transform = `scaleX(${eOut((lt - 0.2) / 0.9)})`;
      const hp = ramp(lt, 0.4, 0.8); const h = $(node, 'h2');
      h.style.opacity = hp; h.style.transform = `translateY(${(1 - hp) * 26}px)`;
    },
    fadeIn: 0.35,
  },

  quote: {
    nocap: true,
    build(s) {
      const words = s.text.split(/\s+/);
      s._times = wordsBetween(s.at, s.until).map(w => w.s);
      return el(`<div class="scene quote">${backdrop(s.src)}<div class="inner"><div class="mark">&ldquo;</div>
        <p>${words.map(w => `<span>${esc(w)}</span>`).join(' ')}</p></div></div>`);
    },
    update(s, t, lt, node) {
      const spans = $$(node, 'p span');
      spans.forEach((sp, i) => {
        const ws = s._times[i] ?? (s.at + i * 0.3);
        sp.style.opacity = lerp(0.2, 1, ramp(t, ws - 0.05, 0.2));
        sp.style.color = (t >= ws && t < (s._times[i + 1] ?? ws + 0.4)) ? 'var(--accent-hi)' : '';
      });
      $(node, '.mark').style.opacity = ramp(lt, 0, 0.6);
    },
  },

  stat: {
    build(s) {
      const pos = s.pos === 'right-low' ? 'right:110px;top:150px' : 'right:110px;top:210px';
      return el(`<div class="scene stat"><div class="box" style="${pos}"><div class="big">${esc(s.big)}</div><div class="small">${esc(s.small)}</div></div></div>`);
    },
    update(s, t, lt, node) {
      const p = eOut(lt / 0.6); $(node, '.box').style.transform = `translateX(${(1 - p) * 80}px)`;
    },
  },

  lower: {
    build(s) { return el(`<div class="scene lower"><div class="box"><div class="name">${esc(s.name)}</div><div class="role">${esc(s.role)}</div></div></div>`); },
    update(s, t, lt, node) {
      const p = eOut(lt / 0.6); const b = $(node, '.box');
      b.style.transform = `translateX(${(1 - p) * -60}px)`;
      b.style.clipPath = `inset(0 ${(1 - p) * 100}% 0 0)`;
    },
  },

  stamp: {
    build(s) { return el(`<div class="scene stamp"><div class="s" style="left:${s.pos[0]}%;top:${s.pos[1]}%">${esc(s.text)}</div></div>`); },
    update(s, t, lt, node) {
      const p = clamp(lt / 0.16);
      const st = $(node, '.s');
      st.style.transform = `translate(-50%,-50%) rotate(${s.rot || 0}deg) scale(${lerp(1.9, 1, eOut(p))})`;
      st.style.opacity = p * 0.92;
    },
    fadeIn: 0.01,
  },

  slogan: {
    build(s) {
      const m = [null, s.kicker || '', s.text];
      return el(`<div class="scene slogan"><div class="dim"></div><div class="inner">
        <div class="route">${esc(m[1])}</div><div class="big">${esc(m[2])}</div><div class="small">${esc(s.small)}</div></div></div>`);
    },
    update(s, t, lt, node) {
      $(node, '.route').style.opacity = ramp(lt, 0, 0.5);
      const b = $(node, '.big'); const p = ramp(lt, 0.4, 0.8);
      b.style.opacity = p; b.style.transform = `scale(${lerp(0.94, 1, p)})`;
      b.style.letterSpacing = `${lerp(0.06, 0, eOut(lt / 2))}em`;
      $(node, '.small').style.opacity = ramp(lt, 1.6, 0.8);
    },
  },

  /* A list that builds item by item as each is named. */
  list: {
    build(s) {
      const b = cardBox(s.src, 820, 480);
      return el(`<div class="scene list">${backdrop(s.src)}
        <div class="card" style="position:absolute;left:110px;top:${450 - b.h / 2}px;width:${b.w}px;height:${b.h}px"><img src="${asset(s.src)}"></div>
        <div class="head eyebrow">${esc(s.heading || '')}</div>
        <div class="items">${s.items.map(i => `<div class="it">${esc(i.t)}</div>`).join('')}</div></div>`);
    },
    update(s, t, lt, node) {
      $(node, '.card').style.transform = `rotate(-2deg) scale(${lerp(1, 1.05, lt / 15)})`;
      $$(node, '.it').forEach((d, i) => {
        const p = ramp(t, s.items[i].at - 0.1, 0.35);
        d.style.opacity = p; d.style.transform = `translateX(${(1 - p) * 40}px)`;
      });
    },
  },

  finale: {
    build(s) {
      const r = rng(11);
      s._wisps = [...Array(9)].map(() => ({ x: 860 + r() * 200, d: r() * 4, w: 40 + r() * 60, sp: 0.18 + r() * 0.1 }));
      return el(`<div class="scene finale"><div class="cover" style="background-image:url('${asset(s.src)}')"></div>
        <div class="fill" style="background:linear-gradient(180deg, rgba(5,4,3,.82) 0%, rgba(5,4,3,.2) 55%, rgba(5,4,3,.5) 100%)"></div>
        ${svg(`<defs><filter id="blurw"><feGaussianBlur stdDeviation="18"/></filter></defs><g class="wisps" filter="url(#blurw)"></g>
          <text class="ln" x="960" y="330" fill="#f4f1ea" font-size="88" text-anchor="middle" font-style="italic" opacity="0">${esc(s.line.t)}</text>`)}</div>`);
    },
    update(s, t, lt, node) {
      const c = $(node, '.cover'); c.style.transformOrigin = '58% 78%'; c.style.transform = `scale(${lerp(1.0, 1.16, lt / 18)})`;
      $(node, '.wisps').innerHTML = s._wisps.map(w => {
        const ph = ((lt * w.sp + w.d / 4) % 1);
        return `<ellipse cx="${w.x + Math.sin(lt * 0.8 + w.d) * 40}" cy="${lerp(820, 360, ph)}" rx="${w.w}" ry="${w.w * 1.6}" fill="#fffaf0" opacity="${0.22 * Math.sin(ph * Math.PI)}"/>`;
      }).join('');
      const ln = $(node, '.ln'); const p = ramp(t, s.line.at, 1.0);
      ln.setAttribute('opacity', p);
    },
  },

  /* The show's own opening: logo, name, tagline. Plays under the theme and the narrator intro. */
  showopen: {
    build(s) {
      return el(`<div class="scene showopen"><div class="cover" style="background-image:url('${asset(s.src)}')"></div>
        <div class="fill"></div>
        <div class="inner"><div class="lamp"><div class="halo"></div><img src="${SHOW(TL.brand.logo)}" alt=""></div>
          <div class="name">${esc(TL.show)}</div><div class="rule"></div>
          <div class="tag">${esc(s.tagline || TL.brand.tagline || '')}</div></div></div>`);
    },
    update(s, t, lt, node) {
      const c = $(node, '.cover'); c.style.transformOrigin = '60% 65%'; c.style.transform = `scale(${lerp(1.02, 1.14, lt / 32)})`;
      const lp = eOut(lt / 2.2), lamp = $(node, '.lamp');
      lamp.style.opacity = lp; lamp.style.transform = `translateY(${(1 - lp) * 30}px) scale(${lerp(0.9, 1, lp)})`;
      const f = Math.round(t * FPS), L = TL.loudness;
      const lv = (L[f] ?? 0) * 0.5 + (L[f - 2] ?? 0) * 0.3 + (L[f - 4] ?? 0) * 0.2;
      const h = $(node, '.halo'); h.style.opacity = (0.25 + 0.75 * lv) * lp; h.style.transform = `scale(${0.85 + 0.35 * lv})`;
      const np = ramp(lt, 1.2, 1.6), nm = $(node, '.name');
      nm.style.opacity = np; nm.style.letterSpacing = `${lerp(0.55, 0.3, eOut((lt - 1.2) / 3))}em`;
      $(node, '.rule').style.transform = `scaleX(${eOut((lt - 2.2) / 1.2)})`;
      const tp = ramp(lt, 3.4, 1.0), tg = $(node, '.tag'); tg.style.opacity = tp; tg.style.transform = `translateY(${(1 - tp) * 16}px)`;
    },
    fadeIn: 1.2,
  },

  /* Sources read-out: each source card appears as the narrator names it. */
  sources: {
    build(s) {
      return el(`<div class="scene sources"><div class="paper"></div>
        <div class="cover" style="background-image:url('${asset(s.src)}');opacity:.12;filter:grayscale(.5) blur(3px)"></div>
        <div class="inner"><div class="eyebrow">Today&rsquo;s sources</div><div class="rule"></div>
          ${s.items.map(i => `<div class="src"><div class="t">${esc(i.t)}</div><div class="by">${esc(i.by)}</div></div>`).join('')}
          ${s.more ? `<div class="more">${esc(s.more)}</div>` : ''}</div></div>`);
    },
    update(s, t, lt, node) {
      $(node, '.cover').style.transform = `scale(${lerp(1.04, 1.12, lt / 20)})`;
      $(node, '.eyebrow').style.opacity = ramp(lt, 0.1, 0.6);
      $(node, '.rule').style.transform = `scaleX(${eOut((lt - 0.3) / 1.0)})`;
      $$(node, '.src').forEach((d, i) => {
        const p = ramp(t, s.items[i].at - 0.15, 0.5);
        d.style.opacity = p; d.style.transform = `translateX(${(1 - p) * 50}px)`;
      });
      const m = $(node, '.more'); if (m) m.style.opacity = ramp(t, s.items[s.items.length - 1].at + 2.5, 0.8) * 0.85;
    },
  },

  endcard: {
    nocap: true,
    build(s) {
      const e = TL.episode;
      return el(`<div class="scene endcard"><div class="cover" style="background-image:url('${asset(s.src)}')"></div>
        <div class="fill" style="background:linear-gradient(90deg, rgba(5,4,3,.96) 0%, rgba(5,4,3,.9) 50%, rgba(5,4,3,.35) 100%)"></div>
        <div class="left"><div class="eyebrow">${esc(TL.show)}${e.number != null ? ` &middot; ${esc(TL.brand.episode_label)} ${e.number}` : ''}</div><div class="rule" style="width:320px;margin-top:22px"></div>
          <h3>${esc(TL.brand.endcard_headline)}</h3><div class="next">${esc(e.next || '')}</div>
          <div class="listen">${TL.brand.endcard_lines.map(esc).map(l => l.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')).join('<br>')}</div></div>
        <div class="credits">${TL.credits.map(c => `<div>${esc(c)}</div>`).join('')}</div></div>`);
    },
    update(s, t, lt, node) {
      $(node, '.cover').style.transform = `scale(${lerp(1.04, 1.1, lt / 12)})`;
      $$(node, '.left > *').forEach((d, i) => d.style.opacity = ramp(lt, 0.2 + i * 0.25, 0.6));
      $(node, '.credits').style.opacity = ramp(lt, 1.6, 0.8);
    },
    fadeIn: 1.0,
  },
};

/* ======================================================================
   Frame composition
   ====================================================================== */
const XF = 0.7;  // background crossfade, seconds
let chrome = {};

function setup() {
  const bg = document.getElementById('bg'), over = document.getElementById('over');
  TL.scenes.forEach((s, i) => {
    const T = TYPES[s.type];
    if (!T) throw new Error('Unknown scene type ' + s.type);
    const node = T.build(s);
    node.style.zIndex = i;
    (s.layer === 'over' ? over : bg).appendChild(node);
    SCENES.push({ s, T, node, bg: s.layer !== 'over' });
  });
  document.querySelector('#bug .tale').textContent = TL.episode.number != null ? `${TL.brand.episode_label} ${TL.episode.number}` : '';
  document.querySelector('#bug .show').textContent = TL.show;
  document.querySelector('#bug img').src = SHOW(TL.brand.logo);
  for (const [k, v] of Object.entries(TL.brand.palette || {})) document.documentElement.style.setProperty('--' + k.replace(/_/g, '-'), v);
  if (TL.brand.font) document.documentElement.style.setProperty('--serif', TL.brand.font);
  const stations = document.querySelector('#rail .stations');
  TL.chapters.forEach((c, i) => {
    if (i === 0) return;
    const d = document.createElement('i');
    d.style.left = `${clamp(c.at / AUDIO_DUR) * 100}%`;
    stations.appendChild(d);
  });
  chrome = {
    glow: document.querySelector('#bug .glow'), bug: document.getElementById('bug'),
    cue: document.querySelector('#captions .cue'), tag: document.getElementById('chapterTag'),
    done: document.querySelector('#rail .done'), engine: document.querySelector('#rail .engine'),
    stations: [...stations.children], rail: document.getElementById('rail'),
    grain: document.getElementById('grain').getContext('2d'),
  };
  chrome.grainImg = chrome.grain.createImageData(480, 270);
  const firstShow = TL.scenes.find(s => s.type !== 'showopen' && s.layer !== 'over');
  if (TL.scenes[0].type === 'showopen' && firstShow) CHROME_IN = firstShow.at + 0.8;
}

let lastCue = -1;
let CHROME_IN = 0.8;
function seek(t) {
  const frame = Math.round(t * FPS);
  let topBg = null;
  for (const sc of SCENES) {
    const { s, T, node } = sc;
    let op = 0;
    if (sc.bg) {
      const fi = T.fadeIn ?? XF;
      if (t >= s.at && t < s.until + XF) op = ramp(t, s.at, fi);
      if (op > 0 && (!topBg || s.at >= topBg.s.at)) topBg = sc;
    } else if (t >= s.at && t < s.until) {
      const fi = T.fadeIn ?? 0.35;
      op = ramp(t, s.at, fi) * (1 - ramp(t, s.until - 0.35, 0.35));
    }
    if (op > 0) {
      node.classList.add('on');
      node.style.opacity = op;
      T.update(s, t, t - s.at, node);
    } else node.classList.remove('on');
  }

  // captions: the scene on top decides whether captions belong on screen
  const nocap = topBg && topBg.T.nocap || (topBg && topBg.s.type === 'finale' && t >= topBg.s.line.at);
  let ci = -1;
  if (!nocap) { const cs = TL.captions; let lo = 0, hi = cs.length - 1;
    while (lo <= hi) { const m = (lo + hi) >> 1; if (cs[m].s <= t) { ci = m; lo = m + 1; } else hi = m - 1; }
    if (ci >= 0 && t >= cs[ci].e) ci = -1; }
  if (ci !== lastCue) {
    chrome.cue.innerHTML = ci < 0 ? '' : TL.captions[ci].words.map((w, k) => `<span class="w" data-k="${k}">${esc(w.w)}</span>`).join(' ');
    lastCue = ci;
  }
  if (ci >= 0) {
    const ws = TL.captions[ci].words;
    chrome.cue.querySelectorAll('.w').forEach((sp, k) => sp.classList.toggle('now', t >= ws[k].s && t < (ws[k + 1]?.s ?? ws[k].e + 0.3)));
  }

  // chapter tag, rail, logo glow
  const ch = TL.chapters;
  let k = 0; for (let i = 0; i < ch.length; i++) if (t >= ch[i].at) k = i;
  const showTag = !!ch[k].num && t > ch[k].at + 4;
  chrome.tag.innerHTML = showTag ? `<b>${ROMAN[ch[k].num]}</b>${esc(ch[k].title)}` : '';
  chrome.tag.style.opacity = showTag ? ramp(t, ch[k].at + 4, 0.6) : 0;
  const prog = clamp(t / AUDIO_DUR);
  chrome.done.style.width = `${prog * 100}%`;
  chrome.engine.style.left = `${prog * 100}%`;
  chrome.stations.forEach((d, i) => d.classList.toggle('passed', t >= ch[i + 1].at));
  const end = TL.scenes[TL.scenes.length - 1];
  const chromeOp = Math.min(ramp(t, CHROME_IN, 0.8), 1 - ramp(t, end.at, 0.8));
  chrome.bug.style.opacity = chromeOp; chrome.rail.style.opacity = Math.max(chromeOp, t > 1 ? 0.6 : 0);
  const L = TL.loudness;
  const lv = (L[frame] ?? 0) * 0.6 + (L[frame - 1] ?? 0) * 0.25 + (L[frame - 2] ?? 0) * 0.15;
  chrome.glow.style.opacity = 0.12 + 0.88 * lv;
  chrome.glow.style.transform = `scale(${0.75 + 0.45 * lv})`;

  // film grain, seeded by frame so every render matches
  const r = rng(frame * 9301 + 49297), d = chrome.grainImg.data;
  for (let i = 0; i < d.length; i += 4) { const v = r() * 255; d[i] = d[i + 1] = d[i + 2] = v; d[i + 3] = 255; }
  chrome.grain.putImageData(chrome.grainImg, 0, 0);
}

async function boot() {
  TL = await (await fetch(EP + 'build/timeline.json')).json();
  FPS = TL.fps; DUR = TL.duration; AUDIO_DUR = TL.audio_duration;
  const srcs = new Set();
  const walk = o => { if (Array.isArray(o)) o.forEach(walk); else if (o && typeof o === 'object') for (const [k, v] of Object.entries(o)) k === 'src' ? srcs.add(v) : walk(v); };
  walk(TL.scenes);
  const load = async f => { const im = new Image(); im.src = asset(f); await im.decode(); return im; };
  const missing = [];
  await Promise.all([...srcs].map(async f => { try { IMGS[f] = await load(f); } catch (e) { missing.push(f); } }));
  // a scene whose image is missing uses its "fallback" image instead of failing the render
  for (const s of TL.scenes) if (missing.includes(s.src)) {
    if (!s.fallback) throw new Error('Missing image ' + s.src);
    console.warn(`missing ${s.src}, using ${s.fallback}`); s.credit = s.fallback_credit || ''; s.src = s.fallback;
    if (!IMGS[s.src]) IMGS[s.src] = await load(s.src);
  }
  window.MISSING = missing;
  setup();
  await document.fonts.ready;
  window.seek = seek;
  window.TIMELINE = { fps: FPS, duration: DUR, frames: Math.ceil(DUR * FPS) };
  seek(+(Q.get('t') || 0));
  if (Q.get('play')) {
    const a = new Audio(TL.audio_url); a.currentTime = +(Q.get('t') || 0); a.play();
    const loop = () => { seek(a.currentTime); requestAnimationFrame(loop); }; loop();
  }
}
window.__ready = boot();
