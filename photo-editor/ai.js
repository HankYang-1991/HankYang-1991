/* 暗房 Darkroom — background removal, on-device.
   1. find the subject: U²-Net-p (Apache-2.0) in two passes, whole photo then a close-up of the subject
      — or a colour key for plain backgrounds, which needs no model
   2. refine: user keep/remove strokes, guided filter so the edge follows the photo, fringe colour removal
   3. compose over a new background, shown live through the shared preview bar
   Runtime: onnxruntime-web (WASM), inside a worker when the host allows it so the page never freezes. */
(() => {
'use strict';
const D = window.Darkroom;
const { $, $$, clamp } = D;

const ORT_CDN = 'https://cdn.jsdelivr.net/npm/onnxruntime-web@1.17.3/dist/';
const MODEL_URL = 'models/u2netp.onnx';
const MODEL_B64_URL = 'models/u2netp.onnx.b64.txt'; // same bytes as base64 text, for hosts that only serve text
const SIZE = 320;
const WORK_AI = 1024, WORK_KEY = 2048; // longest side masks are computed at

/* ================= settings (single source for UI and commands) ================= */
const DEFAULTS = {
  background: 'transparent', color: '#ffffff', shadow: 0,
  edge: 60, hardness: 35, defringe: 70, feather: 1, clean: true, tolerance: 22, everywhere: false,
};
const BACKGROUNDS = { transparent: '透明', white: '白色', color: '自選顏色', blur: '模糊原背景', mono: '黑白背景', image: '自選圖片' };
let opt = { ...DEFAULTS };
let bgImage = null; // canvas or bitmap for background 'image'

/* ================= model ================= */
let session = null, loading = null;
function setProgress(pct, text) {
  $('#aiProgress').hidden = pct == null;
  if (pct != null) { $('#aiBar').style.width = Math.round(pct) + '%'; $('#aiStatus').textContent = text; }
}
function loadScript(src) {
  return new Promise((res, rej) => {
    const s = document.createElement('script');
    s.src = src; s.onload = res; s.onerror = () => rej(new Error('無法載入 AI 執行環境'));
    document.head.appendChild(s);
  });
}
async function exists(url) {
  try {
    const ctl = new AbortController();
    const r = await fetch(url, { signal: ctl.signal, cache: 'force-cache' });
    ctl.abort();
    return r.ok;
  } catch (_) { return false; }
}
async function fetchWithProgress(url, onPct) {
  const r = await fetch(url);
  if (!r.ok) throw new Error('模型下載失敗（' + r.status + '）');
  const total = +r.headers.get('content-length') || 0, chunks = [];
  if (!r.body) return new Uint8Array(await r.arrayBuffer());
  const reader = r.body.getReader();
  let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value); got += value.length;
    if (total) onPct(Math.min(1, got / total)); // the size may be the compressed one, so only a guide
  }
  return new Uint8Array(await new Blob(chunks).arrayBuffer());
}
async function fetchModel() {
  const onPct = p => setProgress(8 + p * 60, `下載 AI 模型 ${Math.round(p * 100)}%`);
  try { return await fetchWithProgress(MODEL_URL, onPct); }
  catch (_) {
    const bin = atob(new TextDecoder().decode(await fetchWithProgress(MODEL_B64_URL, onPct)).replace(/\s+/g, ''));
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes;
  }
}
async function startRuntime(bytes, wasmPaths, inWorker) {
  if (!window.ort) await loadScript(ORT_CDN + 'ort.wasm.min.js');
  const env = window.ort.env.wasm;
  env.numThreads = 1; env.wasmPaths = wasmPaths; env.proxy = inWorker;
  const make = window.ort.InferenceSession.create(bytes.slice(), { executionProviders: ['wasm'], graphOptimizationLevel: 'all' });
  if (!inWorker) return make;
  let timer;
  const late = new Promise((_, rej) => { timer = setTimeout(() => rej(new Error('worker timeout')), 45000); });
  try { return await Promise.race([make, late]); } finally { clearTimeout(timer); }
}
async function getSession() {
  if (session) return session;
  if (loading) return loading;
  loading = (async () => {
    setProgress(3, '載入 AI 執行環境…');
    // use a copy shipped next to the page when there is one (offline / locked-down hosts), else the CDN
    const local = new URL('vendor/', document.baseURI).href;
    const paths = (await exists(local + 'ort-wasm-simd.wasm')) ? local : ORT_CDN;
    const bytes = await fetchModel();
    setProgress(72, '啟動模型…');
    try { session = await startRuntime(bytes, paths, true); }
    catch (err) {
      // the runtime cannot be re-initialised after a failure, so load a fresh copy without the worker
      console.warn('AI worker unavailable, running on the page instead:', err);
      window.ort = undefined;
      session = await startRuntime(bytes, paths, false);
    }
    return session;
  })();
  try { return await loading; } finally { loading = null; }
}

/* one model run on a region of the canvas → Float32Array 320×320 in 0..1 */
async function infer(ses, canvas, box) {
  const t = D.makeCanvas(SIZE, SIZE), tc = t.getContext('2d', { willReadFrequently: true });
  tc.imageSmoothingQuality = 'high';
  tc.fillStyle = '#fff'; tc.fillRect(0, 0, SIZE, SIZE);
  tc.drawImage(canvas, box.x, box.y, box.w, box.h, 0, 0, SIZE, SIZE);
  const px = tc.getImageData(0, 0, SIZE, SIZE).data, n = SIZE * SIZE;
  let max = 1;
  for (let i = 0; i < px.length; i += 4) max = Math.max(max, px[i], px[i + 1], px[i + 2]);
  const mean = [0.485, 0.456, 0.406], std = [0.229, 0.224, 0.225], input = new Float32Array(3 * n);
  for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) input[c * n + i] = (px[i * 4 + c] / max - mean[c]) / std[c];
  const name = ses.outputNames[0];
  const out = await ses.run({ [ses.inputNames[0]]: new window.ort.Tensor('float32', input, [1, 3, SIZE, SIZE]) }, [name]);
  const raw = Float32Array.from(out[name].data);
  let lo = Infinity, hi = -Infinity;
  for (const v of raw) { if (v < lo) lo = v; if (v > hi) hi = v; }
  for (let i = 0; i < raw.length; i++) raw[i] = (raw[i] - lo) / (hi - lo || 1);
  return raw;
}
/* draw a 320×320 mask into a w×h float mask covering `box` (all in work pixels) */
function placeMask(raw, W, H, box) {
  const small = D.makeCanvas(SIZE, SIZE), sc = small.getContext('2d'), im = sc.createImageData(SIZE, SIZE);
  for (let i = 0; i < raw.length; i++) { im.data[i * 4] = im.data[i * 4 + 1] = im.data[i * 4 + 2] = raw[i] * 255; im.data[i * 4 + 3] = 255; }
  sc.putImageData(im, 0, 0);
  const c = D.makeCanvas(W, H), cx = c.getContext('2d', { willReadFrequently: true });
  cx.imageSmoothingQuality = 'high'; cx.fillStyle = '#000'; cx.fillRect(0, 0, W, H);
  cx.drawImage(small, box.x, box.y, box.w, box.h);
  const d = cx.getImageData(0, 0, W, H).data, p = new Float32Array(W * H);
  for (let i = 0; i < p.length; i++) p[i] = d[i * 4] / 255;
  return p;
}
async function findSubject(work) {
  const ses = await getSession(), W = work.width, H = work.height, all = { x: 0, y: 0, w: W, h: H };
  setProgress(80, '找出主體…');
  const first = placeMask(await infer(ses, work, all), W, H, all);
  let x0 = W, y0 = H, x1 = -1, y1 = -1;
  for (let y = 0, i = 0; y < H; y++) for (let x = 0; x < W; x++, i++) if (first[i] > 0.4) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  if (x1 < 0) return first;
  const mx = (x1 - x0) * 0.12 + 8, my = (y1 - y0) * 0.12 + 8;
  const box = { x: Math.max(0, Math.floor(x0 - mx)), y: Math.max(0, Math.floor(y0 - my)) };
  box.w = Math.min(W, Math.ceil(x1 + mx)) - box.x; box.h = Math.min(H, Math.ceil(y1 + my)) - box.y;
  if (box.w * box.h > 0.85 * W * H || box.w < 8 || box.h < 8) return first; // the subject already fills the photo
  setProgress(90, '近看主體細節…');
  const second = placeMask(await infer(ses, work, box), W, H, box);
  for (let i = 0; i < first.length; i++) second[i] = second[i] * 0.75 + first[i] * 0.25;
  return second;
}

/* ================= mask maths ================= */
function boxMean(src, W, H, r) {
  const I = new Float64Array((W + 1) * (H + 1));
  for (let y = 0; y < H; y++) {
    let row = 0;
    for (let x = 0; x < W; x++) { row += src[y * W + x]; I[(y + 1) * (W + 1) + x + 1] = I[y * (W + 1) + x + 1] + row; }
  }
  const out = new Float32Array(W * H);
  for (let y = 0; y < H; y++) {
    const y0 = Math.max(0, y - r), y1 = Math.min(H, y + r + 1);
    for (let x = 0; x < W; x++) {
      const x0 = Math.max(0, x - r), x1 = Math.min(W, x + r + 1);
      out[y * W + x] = (I[y1 * (W + 1) + x1] - I[y0 * (W + 1) + x1] - I[y1 * (W + 1) + x0] + I[y0 * (W + 1) + x0]) / ((x1 - x0) * (y1 - y0));
    }
  }
  return out;
}
/* guided filter (He et al.): the mask takes on the photo's own edges */
function guidedFilter(I, p, W, H, r, eps) {
  const n = W * H, Ip = new Float32Array(n), II = new Float32Array(n);
  for (let i = 0; i < n; i++) { Ip[i] = I[i] * p[i]; II[i] = I[i] * I[i]; }
  const mI = boxMean(I, W, H, r), mp = boxMean(p, W, H, r), mIp = boxMean(Ip, W, H, r), mII = boxMean(II, W, H, r);
  const a = new Float32Array(n), b = new Float32Array(n);
  for (let i = 0; i < n; i++) { a[i] = (mIp[i] - mI[i] * mp[i]) / (mII[i] - mI[i] * mI[i] + eps); b[i] = mp[i] - a[i] * mI[i]; }
  const ma = boxMean(a, W, H, r), mb = boxMean(b, W, H, r), q = new Float32Array(n);
  for (let i = 0; i < n; i++) q[i] = ma[i] * I[i] + mb[i];
  return q;
}
/* drop specks: keep the largest blob and anything at least 4% of its size */
function dropSpecks(p, W, H) {
  const label = new Int32Array(W * H), queue = new Int32Array(W * H), sizes = [0];
  for (let s = 0; s < p.length; s++) {
    if (label[s] || p[s] < 0.15) continue;
    const id = sizes.length; let qh = 0, qt = 0, solid = 0;
    queue[qt++] = s; label[s] = id;
    while (qh < qt) {
      const i = queue[qh++], x = i % W;
      if (p[i] > 0.5) solid++;
      const go = j => { if (!label[j] && p[j] >= 0.15) { label[j] = id; queue[qt++] = j; } };
      if (x > 0) go(i - 1); if (x < W - 1) go(i + 1); if (i >= W) go(i - W); if (i < W * (H - 1)) go(i + W);
    }
    sizes.push(solid);
  }
  const limit = Math.max(...sizes) * 0.04, out = new Float32Array(p);
  for (let i = 0; i < out.length; i++) if (label[i] && sizes[label[i]] < limit) out[i] = 0;
  return out;
}
/* plain background: colour = median of the border, removed inwards from the edges */
function colourKey(px, W, H, tolerance, everywhere) {
  const border = [], step = Math.max(1, Math.floor((W + H) / 400));
  const push = i => { if (px[i * 4 + 3] > 0) border.push([px[i * 4], px[i * 4 + 1], px[i * 4 + 2]]); };
  for (let x = 0; x < W; x += step) { push(x); push((H - 1) * W + x); }
  for (let y = 0; y < H; y += step) { push(y * W); push(y * W + W - 1); }
  if (!border.length) return new Float32Array(W * H).fill(1);
  const med = [0, 1, 2].map(c => border.map(b => b[c]).sort((a, b) => a - b)[border.length >> 1]);
  const T = tolerance * 2.2, soft = T * 0.6;
  const level = i => {
    const k = i * 4, v = Math.max(Math.abs(px[k] - med[0]), Math.abs(px[k + 1] - med[1]), Math.abs(px[k + 2] - med[2]));
    return v <= T ? 0 : v >= T + soft ? 1 : (v - T) / soft;
  };
  const alpha = new Float32Array(W * H).fill(1);
  if (everywhere) { for (let i = 0; i < alpha.length; i++) alpha[i] = level(i); return alpha; }
  const seen = new Uint8Array(W * H), queue = new Int32Array(W * H);
  let qh = 0, qt = 0;
  const seed = i => { if (!seen[i]) { seen[i] = 1; queue[qt++] = i; } };
  for (let x = 0; x < W; x++) { seed(x); seed((H - 1) * W + x); }
  for (let y = 0; y < H; y++) { seed(y * W); seed(y * W + W - 1); }
  while (qh < qt) {
    const i = queue[qh++], a = alpha[i] = level(i), x = i % W;
    if (a >= 1) continue; // reached the subject
    if (x > 0) seed(i - 1); if (x < W - 1) seed(i + 1); if (i >= W) seed(i - W); if (i < W * (H - 1)) seed(i + W);
  }
  return alpha;
}

/* ================= the job being edited ================= */
/* { kind:'ai'|'key', srcId, srcVer, W, H, px, guide, base, hint, strokes[], resultIds[] } */
let job = null, last = null, before = null, busy = false;
let brush = { mode: null, size: 60 };

function makeJob(kind, src, base, work) {
  const W = work.width, H = work.height;
  const px = work.getContext('2d', { willReadFrequently: true }).getImageData(0, 0, W, H).data, guide = new Float32Array(W * H);
  for (let i = 0; i < guide.length; i++) guide[i] = (0.299 * px[i * 4] + 0.587 * px[i * 4 + 1] + 0.114 * px[i * 4 + 2]) / 255;
  return { kind, srcId: src.id, srcVer: src.ver, W, H, px, guide, base, hint: new Int8Array(W * H), strokes: [], resultIds: [] };
}
function workCanvas(src, limit) {
  const k = Math.min(1, limit / Math.max(src.canvas.width, src.canvas.height));
  const c = D.makeCanvas(Math.max(1, Math.round(src.canvas.width * k)), Math.max(1, Math.round(src.canvas.height * k)));
  const x = c.getContext('2d', { willReadFrequently: true });
  x.imageSmoothingQuality = 'high'; x.drawImage(src.canvas, 0, 0, c.width, c.height);
  return c;
}

/* job + settings → alpha mask (Float32Array at work size) */
function solveMask(j) {
  const { W, H } = j;
  let p = j.kind === 'key' ? colourKey(j.px, W, H, opt.tolerance, opt.everywhere) : j.base;
  if (opt.clean) p = dropSpecks(p, W, H);
  p = new Float32Array(p);
  for (let i = 0; i < p.length; i++) if (j.hint[i]) p[i] = j.hint[i] > 0 ? 1 : 0;
  if (j.kind === 'ai') {
    const edge = opt.edge / 100;
    if (edge > 0) {
      const q = guidedFilter(j.guide, p, W, H, Math.max(2, Math.round(Math.max(W, H) * 0.008)), Math.pow(10, -1.2 - 2.8 * edge));
      for (let i = 0; i < p.length; i++) p[i] = p[i] * (1 - edge) + q[i] * edge;
    }
    const width = 1 - 0.92 * opt.hardness / 100;
    for (let i = 0; i < p.length; i++) p[i] = clamp((p[i] - 0.5) / width + 0.5, 0, 1);
  }
  return p;
}
function maskCanvas(p, W, H, feather) {
  const c = D.makeCanvas(W, H), x = c.getContext('2d'), im = x.createImageData(W, H), d = im.data;
  for (let i = 0; i < p.length; i++) { d[i * 4] = d[i * 4 + 1] = d[i * 4 + 2] = 255; d[i * 4 + 3] = p[i] * 255; }
  if (feather > 0.3) D.gaussBlur(d, W, H, feather);
  x.putImageData(im, 0, 0);
  return c;
}
/* smooth estimate of the old background's colour everywhere, from pixels known to be background */
function backgroundColour(j, p) {
  const { W, H, px } = j, n = W * H, r = Math.max(4, Math.round(Math.max(W, H) * 0.02)), w = new Float32Array(n);
  for (let i = 0; i < n; i++) w[i] = p[i] < 0.04 ? 1 : 0;
  const mw = boxMean(w, W, H, r), c = D.makeCanvas(W, H), x = c.getContext('2d'), im = x.createImageData(W, H);
  for (let ch = 0; ch < 3; ch++) {
    const v = new Float32Array(n);
    for (let i = 0; i < n; i++) v[i] = w[i] * px[i * 4 + ch];
    const mv = boxMean(v, W, H, r);
    for (let i = 0; i < n; i++) im.data[i * 4 + ch] = mw[i] > 0.002 ? mv[i] / mw[i] : px[i * 4 + ch];
  }
  for (let i = 0; i < n; i++) im.data[i * 4 + 3] = 255;
  x.putImageData(im, 0, 0);
  return c;
}

/* Build { cut, shadow, bg } canvases for a source at a given scale */
function build(j, source, scale) {
  const W = Math.max(1, Math.round(source.width * scale)), H = Math.max(1, Math.round(source.height * scale));
  const p = solveMask(j), mask = maskCanvas(p, j.W, j.H, opt.feather * j.W / source.width);
  const cut = D.makeCanvas(W, H), c = cut.getContext('2d', { willReadFrequently: true });
  c.imageSmoothingQuality = 'high';
  c.drawImage(source, 0, 0, W, H);
  c.globalCompositeOperation = 'destination-in'; c.drawImage(mask, 0, 0, W, H); c.globalCompositeOperation = 'source-over';
  const amount = opt.defringe / 100;
  if (amount > 0) {
    // edge pixels are a mix of subject and old background (C = aF + (1−a)B): solve for the subject's own colour F
    const b = D.makeCanvas(W, H), bx = b.getContext('2d', { willReadFrequently: true });
    bx.drawImage(backgroundColour(j, p), 0, 0, W, H);
    const im = c.getImageData(0, 0, W, H), d = im.data, B = bx.getImageData(0, 0, W, H).data;
    for (let k = 0; k < d.length; k += 4) {
      const a = d[k + 3] / 255;
      if (a <= 0 || a >= 0.99) continue;
      const g = amount * Math.min(2.5, (1 - a) / a);
      d[k] += (d[k] - B[k]) * g; d[k + 1] += (d[k + 1] - B[k + 1]) * g; d[k + 2] += (d[k + 2] - B[k + 2]) * g;
    }
    c.putImageData(im, 0, 0);
  }

  let bg = null;
  const kind = opt.background === 'image' && !bgImage ? 'transparent' : opt.background;
  if (kind !== 'transparent') {
    bg = D.makeCanvas(W, H);
    const x = bg.getContext('2d', { willReadFrequently: true });
    x.imageSmoothingQuality = 'high';
    if (kind === 'white' || kind === 'color') { x.fillStyle = kind === 'white' ? '#ffffff' : opt.color; x.fillRect(0, 0, W, H); }
    else if (kind === 'image') { const s = Math.max(W / bgImage.width, H / bgImage.height); x.drawImage(bgImage, (W - bgImage.width * s) / 2, (H - bgImage.height * s) / 2, bgImage.width * s, bgImage.height * s); }
    else {
      x.drawImage(source, 0, 0, W, H);
      if (kind === 'blur') x.drawImage(blurredBackground(j, p), 0, 0, W, H);
      else {
        const im = x.getImageData(0, 0, W, H), d = im.data;
        for (let k = 0; k < d.length; k += 4) d[k] = d[k + 1] = d[k + 2] = 0.2126 * d[k] + 0.7152 * d[k + 1] + 0.0722 * d[k + 2];
        x.putImageData(im, 0, 0);
      }
    }
  }
  let shadow = null;
  if (opt.shadow > 0) {
    const s = D.makeCanvas(j.W, j.H), x = s.getContext('2d'), M = Math.max(j.W, j.H), im = x.createImageData(j.W, j.H);
    for (let i = 0; i < p.length; i++) im.data[i * 4 + 3] = p[i] * 255 * 0.6 * opt.shadow / 100;
    D.gaussBlur(im.data, j.W, j.H, M * 0.014);
    x.putImageData(im, 0, 0);
    shadow = D.makeCanvas(W, H);
    shadow.getContext('2d').drawImage(s, W * 0.006, Math.max(W, H) * 0.016, W, H);
  }
  return { cut, shadow, bg, mask };
}
/* blur only real background into the background, so the subject leaves no glow around itself */
function blurredBackground(j, p) {
  const { W, H, px } = j, d = new Uint8ClampedArray(px), sigma = Math.max(3, Math.max(W, H) / 90);
  for (let i = 0; i < p.length; i++) { const w = 1 - p[i]; d[i * 4] *= w; d[i * 4 + 1] *= w; d[i * 4 + 2] *= w; d[i * 4 + 3] = 255 * w; }
  D.gaussBlur(d, W, H, sigma);
  for (let k = 0; k < d.length; k += 4) { const a = d[k + 3] / 255; if (a > 0.02) { d[k] /= a; d[k + 1] /= a; d[k + 2] /= a; } d[k + 3] = a > 0.02 ? 255 : 0; }
  const c = D.makeCanvas(W, H), x = c.getContext('2d');
  x.putImageData(new ImageData(d, W, H), 0, 0);
  return c;
}

/* ================= live preview through the shared bar ================= */
let queued = false, previewCanvas = null;
const queue = () => { if (job && !queued) { queued = true; requestAnimationFrame(() => { queued = false; if (job) paint(); }); } };
const source = j => D.S.layers.find(l => l.id === j.srcId);
function paint() {
  const src = source(job);
  if (!src) return;
  const { width: w, height: h } = src.canvas;
  const r = build(job, src.canvas, Math.min(1, 1400 / Math.max(w, h)));
  if (!previewCanvas || previewCanvas.width !== w || previewCanvas.height !== h) previewCanvas = D.makeCanvas(w, h);
  const x = previewCanvas.getContext('2d');
  x.clearRect(0, 0, w, h); x.imageSmoothingQuality = 'high';
  [r.bg, r.shadow, r.cut].forEach(c => c && x.drawImage(c, 0, 0, w, h));
  D.S.preview = previewCanvas;
  const m = $('#aiMask').getContext('2d'), k = Math.min(160 / job.W, 160 / job.H);
  m.fillStyle = '#000'; m.fillRect(0, 0, 160, 160);
  m.drawImage(r.mask, (160 - job.W * k) / 2, (160 - job.H * k) / 2, job.W * k, job.H * k);
  D.render();
}
function openPreview() {
  D.beginPreview({ owner: 'ai', label: job.kind === 'ai' ? 'AI 去背' : '純色去背', apply, cancel, undo: undoStroke });
  paint(); syncUI();
}
function finish() {
  if (D.S.preview === previewCanvas) D.S.preview = null;
  setBrush(null);
  D.endPreview('ai');
  job = null; before = null;
}
function apply() {
  if (!job) return;
  const S = D.S, src = source(job), j = job;
  finish();
  if (!src) { syncUI(); return; }
  const r = build(j, src.canvas, 1), add = [], tag = src.name.slice(0, 10);
  const layer = (name, canvas) => { const l = D.newLayer(name, canvas.width, canvas.height); l.ctx.drawImage(canvas, 0, 0); add.push(l); return l; };
  if (r.bg) layer('新背景', r.bg);
  if (r.shadow) layer('陰影', r.shadow);
  const cut = layer('去背：' + tag, r.cut);
  S.layers.splice(S.layers.indexOf(src) + 1, 0, ...add);
  src.visible = false;
  S.active = S.layers.indexOf(cut);
  j.resultIds = add.map(l => l.id); last = j;
  D.commit(j.kind === 'ai' ? 'AI 去背' : '純色去背');
  D.toast('已去背，原圖保留在隱藏的圖層');
  syncUI();
}
function cancel() {
  const b = before;
  finish();
  // re-editing a finished result hid its layers; put them back
  if (b) { D.S.layers = b.layers; D.S.active = b.active; b.src.visible = b.visible; D.S.layers.forEach(l => { if (b.vis.has(l.id)) l.visible = b.vis.get(l.id); }); refreshLayerList(); }
  D.render(); syncUI();
}
const refreshLayerList = () => document.dispatchEvent(new Event('darkroom:layers'));

/* When the active layer is an earlier result, go back to its original and replace that result on apply */
function pickSource() {
  const S = D.S, cur = D.activeLayer(), redo = last && last.resultIds.includes(cur.id);
  const src = redo && S.layers.find(l => l.id === last.srcId) || cur;
  if (src === cur && cur.visible) return cur;
  before = { layers: S.layers, active: S.active, src, visible: src.visible, vis: new Map(S.layers.map(l => [l.id, l.visible])) };
  if (src !== cur) S.layers = S.layers.filter(l => !last.resultIds.includes(l.id));
  src.visible = true; S.active = S.layers.indexOf(src);
  refreshLayerList();
  return src;
}
async function start(kind) {
  if (busy) return false;
  busy = true; syncUI();
  try {
    if (job && job.kind === kind) return true;
    D.commitAdjustIfAny();
    const src = pickSource();
    if (last && last.kind === kind && last.srcId === src.id && last.srcVer === src.ver) job = { ...last, hint: new Int8Array(last.hint), strokes: [] };
    else {
      const ver = src.ver, work = workCanvas(src, kind === 'ai' ? WORK_AI : WORK_KEY);
      const base = kind === 'ai' ? await findSubject(work) : null;
      D.commitAdjustIfAny(); // the user may have opened another preview while we were thinking
      if (D.S.layers.indexOf(src) < 0 || src.ver !== ver) throw new Error('照片在辨識時被修改了，請再試一次');
      D.S.active = D.S.layers.indexOf(src);
      job = makeJob(kind, src, base, work);
    }
    setProgress(null);
    openPreview();
    return true;
  } catch (err) {
    console.error(err);
    setProgress(null);
    if (before) cancel();
    const msg = String(err && err.message || err);
    const text = /wasm|WebAssembly|CompileError|Content Security/i.test(msg) ? '這個環境無法執行 AI 模型，請改用「純色背景」' : '去背失敗：' + msg.slice(0, 60);
    D.toast(text);
    lastError = text;
    return false;
  } finally { busy = false; syncUI(); }
}
let lastError = '';

/* ================= keep / remove brush ================= */
function setBrush(mode) {
  if (brush.mode === mode) return;
  brush.mode = mode;
  D.setGuestTool(mode ? { label: mode === 'keep' ? '塗抹要保留的地方' : '塗抹要移除的地方', start: strokeStart, size: () => brush.size, released: () => { brush.mode = null; syncUI(); } } : null);
  syncUI();
}
function stamp(j, a, b, r, v) {
  const n = Math.max(1, Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / Math.max(1, r / 2)));
  for (let s = 0; s <= n; s++) {
    const cx = a.x + (b.x - a.x) * s / n, cy = a.y + (b.y - a.y) * s / n;
    for (let y = Math.max(0, Math.floor(cy - r)); y <= Math.min(j.H - 1, cy + r); y++)
      for (let x = Math.max(0, Math.floor(cx - r)); x <= Math.min(j.W - 1, cx + r); x++)
        if ((x - cx) ** 2 + (y - cy) ** 2 <= r * r) j.hint[y * j.W + x] = v;
  }
}
function strokeStart(e) {
  const j = job, k = j.W / source(j).canvas.width, v = brush.mode === 'keep' ? 1 : -1, r = Math.max(0.7, brush.size / 2 * k);
  j.strokes.push(new Int8Array(j.hint)); if (j.strokes.length > 20) j.strokes.shift();
  const at = ev => { const p = D.toDoc(ev); return { x: p.x * k, y: p.y * k }; };
  let prev = at(e);
  stamp(j, prev, prev, r, v); queue();
  return {
    move(ev) { const p = at(ev); stamp(j, prev, p, r, v); prev = p; queue(); },
    end() { syncUI(); },
    cancel() { undoStroke(true); },
  };
}
function undoStroke(silent) {
  if (!job || !job.strokes.length) return false;
  job.hint = job.strokes.pop(); queue(); syncUI();
  if (silent !== true) D.toast('復原：修整筆刷');
  return true;
}

/* ================= panel ================= */
function syncUI() {
  const l = D.activeLayer(), on = !!job;
  $('#aiRun').disabled = $('#keyRun').disabled = busy;
  const redo = l && last && last.resultIds.includes(l.id);
  $('#aiRun').textContent = busy ? '辨識中…' : redo && last.kind === 'ai' ? '繼續修整' : 'AI 去背';
  $('#keyRun').textContent = redo && last.kind === 'key' ? '繼續修整' : '純色背景';
  $('#aiStart').hidden = on;
  $('#aiEdit').hidden = !on;
  if (l) $('#aiLayerName').textContent = redo ? (D.S.layers.find(x => x.id === last.srcId) || l).name : l.name;
  $$('#aiEdit [data-kind]').forEach(el => { el.hidden = !on || el.dataset.kind !== job.kind; });
  $$('#aiBrush button').forEach(b => { const hit = (b.dataset.brush || null) === brush.mode; b.classList.toggle('on', hit); b.setAttribute('aria-pressed', hit); });
  $('#aiBrushSizeRow').hidden = !brush.mode;
  $$('#aiBgs button').forEach(b => { const hit = b.dataset.bg === opt.background; b.classList.toggle('on', hit); b.setAttribute('aria-pressed', hit); });
  $('#aiColorRow').hidden = opt.background !== 'color';
  for (const [id, key] of SLIDERS) { $(id).value = opt[key]; $(id).nextElementSibling.textContent = opt[key]; }
  $('#aiClean').checked = opt.clean; $('#keyAll').checked = opt.everywhere; $('#aiColor').value = opt.color;
}
const SLIDERS = [['#aiRefine', 'edge'], ['#aiHard', 'hardness'], ['#aiFringe', 'defringe'], ['#aiFeather', 'feather'], ['#aiShadow', 'shadow'], ['#keyTol', 'tolerance']];
SLIDERS.forEach(([id, key]) => $(id).addEventListener('input', () => { opt[key] = +$(id).value; $(id).nextElementSibling.textContent = opt[key]; queue(); }));
$('#aiClean').addEventListener('change', e => { opt.clean = e.target.checked; queue(); });
$('#keyAll').addEventListener('change', e => { opt.everywhere = e.target.checked; queue(); });
$('#aiColor').addEventListener('input', e => { opt.color = e.target.value; queue(); });
$('#aiBrushSize').addEventListener('input', e => { brush.size = +e.target.value; e.target.nextElementSibling.textContent = e.target.value; D.render(); });
$('#aiBrush').addEventListener('click', e => { const b = e.target.closest('button'); if (b) setBrush(b.dataset.brush || null); });
Object.entries(BACKGROUNDS).forEach(([key, label]) => {
  const b = document.createElement('button'); b.dataset.bg = key; b.textContent = label;
  b.addEventListener('click', () => { if (key === 'image') { $('#aiBgFile').click(); return; } opt.background = key; syncUI(); queue(); });
  $('#aiBgs').appendChild(b);
});
$('#aiBgFile').addEventListener('change', async e => {
  const f = e.target.files[0]; e.target.value = '';
  if (!f) return;
  try { bgImage = await createImageBitmap(f); opt.background = 'image'; syncUI(); queue(); } catch (_) { D.toast('無法讀取這張背景圖片'); }
});
$('#aiRun').addEventListener('click', () => start('ai'));
$('#keyRun').addEventListener('click', () => start('key'));
document.addEventListener('darkroom:tab', e => { if (e.detail !== 'ai') setBrush(null); syncUI(); });
document.addEventListener('darkroom:change', syncUI);
$('#layerList').addEventListener('click', () => setTimeout(syncUI, 0));
syncUI();

/* one-call version for commands: run, apply, report */
D.removeBackground = async ({ method = 'ai', ...options } = {}) => {
  if (busy) throw new Error('正在處理上一個去背');
  const keep = { ...opt };
  opt = { ...DEFAULTS, ...options };
  try {
    if (!await start(method === 'ai' ? 'ai' : 'key')) throw new Error(lastError || '去背失敗');
    const p = solveMask(job); let sum = 0;
    for (const v of p) sum += v;
    apply();
    return { subject_share: +(sum / p.length).toFixed(3) };
  } finally { opt = keep; syncUI(); }
};
})();
