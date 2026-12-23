/* 暗房 Darkroom — connections, in both directions.
   in:  bridge/darkroom_bridge.py passes commands from AI assistants (MCP) and scripts (REST) to this window
   out: the user's own HTTP APIs and MCP servers receive the current picture and send one back
   plus Google Drive when the page runs inside Claude. Answers from outside are data: shown as text, never as HTML. */
(() => {
'use strict';
const D = window.Darkroom;
const { $, $$ } = D;
const inClaude = !!(window.claude && typeof window.claude.use === 'function');
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const row = (label, input) => el('label', { className: 'row' }, el('span', { textContent: label }), input);
const hostOf = url => { try { return new URL(url).host; } catch (_) { return ''; } };

/* ================= in: commands from the bridge ================= */
const bridge = { on: false, url: '' };
const post = (path, body) => fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
const LABEL = Object.fromEntries(window.DARKROOM_COMMANDS.map(c => [c.name, c]));
async function startBridge() {
  if (inClaude || !/^(localhost|127\.0\.0\.1)$/.test(location.hostname)) return;
  const client = crypto.randomUUID();
  let misses = 0;
  for (;;) {
    try {
      if (!bridge.on) {
        const r = await post('/bridge/hello', { client });
        if (!r.ok) return;            // an ordinary local web server, not the bridge
        bridge.url = (await r.json()).url; bridge.on = true; misses = 0; showBridge();
      }
      const r = await post('/bridge/next', { client });
      if (r.status === 409) { bridge.on = false; bridge.taken = true; showBridge(); return; }
      if (!r.ok) throw new Error(r.status);
      const job = await r.json();
      if (!job.id) continue;
      if (document.body.dataset.mode === 'video') $('#modeSeg [data-mode=photo]').click();
      let reply;
      try {
        reply = { id: job.id, result: await D.run(job.name, job.args) };
        if (!LABEL[job.name].read) D.toast('AI 助理：' + LABEL[job.name].title);
      } catch (err) { reply = { id: job.id, error: String(err && err.message || err) }; }
      await post('/bridge/result', reply);
    } catch (_) {
      if (bridge.on) { bridge.on = false; showBridge(); }
      if (++misses > 60) return;
      await new Promise(r => setTimeout(r, 2000));
    }
  }
}
function showBridge() {
  $('#cnDot').classList.toggle('live', bridge.on);
  $('#btnConnect').title = bridge.on ? '連接：AI 助理可以操作這個視窗' : '連接 AI 與 API';
  const s = $('#cnBridge');
  s.textContent = bridge.on ? '已連線，AI 助理和腳本可以操作這個視窗。'
    : bridge.taken ? '另一個暗房視窗已接手連線。重新整理這一頁可以換回來。' : '尚未連線。';
  s.classList.toggle('ok', bridge.on);
  $('#cnHow').hidden = bridge.on;
}

/* ================= out: requests to other services ================= */
const toB64 = async body => body == null ? null : D.api.blobToBase64(await new Response(body).blob());
const fromB64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
/* one request, through the bridge when there is one (no CORS limits), else straight from the page */
async function call(url, { method = 'POST', headers = {}, body = null, untilId } = {}) {
  if (!/^https?:\/\//i.test(url)) throw new Error('網址要以 http:// 或 https:// 開頭');
  if (bridge.on) {
    if (body instanceof FormData) { const r = new Response(body); headers = { ...headers, 'Content-Type': r.headers.get('content-type') }; body = await r.blob(); }
    const r = await post('/bridge/proxy', { url, method, headers, body: await toB64(body), until_id: untilId ?? null });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error);
    return { status: j.status, headers: new Headers(Object.entries(j.headers).filter(([k]) => !/^(set-cookie|connection)$/.test(k))), blob: new Blob([fromB64(j.body)], { type: j.headers['content-type'] || '' }) };
  }
  let r;
  try { r = await fetch(url, { method, headers, body, credentials: 'omit', signal: AbortSignal.timeout(120000) }); }
  catch (err) {
    if (err.name === 'TimeoutError') throw new Error('對方超過 2 分鐘沒有回應');
    throw new Error(inClaude ? 'Claude 裡的網頁不能連到外部服務，請改用橋接或自己架設的網址' : `連不到 ${hostOf(url)}：可能是網址錯誤，或對方不允許網頁直接呼叫（CORS）。用橋接開啟暗房就沒有這個限制`);
  }
  return { status: r.status, headers: r.headers, blob: await r.blob() };
}
function failText(status, text) {
  let m = text;
  try { const j = JSON.parse(text); m = j.error?.message || j.errors?.[0]?.title || j.message || (typeof j.error === 'string' ? j.error : text); } catch (_) {}
  const hint = { 401: '金鑰不正確', 402: '額度用完了', 403: '沒有權限', 404: '網址不存在', 413: '影像太大', 429: '呼叫太頻繁' }[status];
  return `對方回覆 ${status}${hint ? '（' + hint + '）' : ''}${m ? '：' + String(m).slice(0, 160) : ''}`;
}

/* the picture that is sent: what the user sees, as PNG, shrunk if they set a limit */
const currentPicture = max => D.ops.renderExport({ format: 'png', scale: Math.min(1, (max || 1e9) / Math.max(D.S.w, D.S.h)) });
async function addPicture(blob, name, hideOriginal) {
  let img;
  try { img = await createImageBitmap(blob); } catch (_) { throw new Error('對方回覆的不是影像'); }
  D.commitAdjustIfAny();
  const S = D.S, l = D.newLayer(name.slice(0, 40));
  const k = Math.min(S.w / img.width, S.h / img.height);
  l.ctx.imageSmoothingQuality = 'high';
  l.ctx.drawImage(img, (S.w - img.width * k) / 2, (S.h - img.height * k) / 2, img.width * k, img.height * k);
  if (hideOriginal) S.layers.forEach(x => { x.visible = false; });
  S.layers.push(l); S.active = S.layers.length - 1;
  D.commit('外部服務：' + name);
}

/* ---------- HTTP API ---------- */
const getPath = (o, path) => path.split('.').filter(Boolean).reduce((v, k) => v == null ? v : v[k], o);
function setPath(o, path, v) {
  const ks = path.split('.').filter(Boolean);
  ks.slice(0, -1).forEach((k, i) => { if (o[k] == null) o[k] = /^\d+$/.test(ks[i + 1]) ? [] : {}; o = o[k]; });
  o[ks.at(-1)] = v;
}
async function runApi(c) {
  const pic = await currentPicture(c.maxSize), headers = {};
  if (c.authHeader && c.secret) headers[c.authHeader] = (c.authPrefix ? c.authPrefix + ' ' : '') + c.secret;
  const extra = c.extra.trim() ? JSON.parse(c.extra) : {};
  let body;
  if (c.send === 'form') {
    body = new FormData();
    for (const [k, v] of Object.entries(extra)) body.append(k, typeof v === 'object' ? JSON.stringify(v) : String(v));
    body.append(c.field, pic, 'image.png');
  } else if (c.send === 'raw') { body = pic; headers['Content-Type'] = 'image/png'; }
  else {
    const b64 = await D.api.blobToBase64(pic);
    setPath(extra, c.field, c.send === 'json-url' ? 'data:image/png;base64,' + b64 : b64);
    body = JSON.stringify(extra); headers['Content-Type'] = 'application/json';
  }
  const r = await call(c.url, { headers, body });
  if (r.status < 200 || r.status >= 300) throw new Error(failText(r.status, await r.blob.text()));
  if (!c.resultPath) return addPicture(r.blob, c.name, c.replace);
  let json;
  try { json = JSON.parse(await r.blob.text()); } catch (_) { throw new Error('對方回覆的不是 JSON，請把「影像在回覆的哪裡」留空再試'); }
  const v = getPath(json, c.resultPath);
  if (typeof v !== 'string') throw new Error(`回覆裡找不到 ${c.resultPath}`);
  if (/^https?:\/\//i.test(v)) { const g = await call(v, { method: 'GET' }); return addPicture(g.blob, c.name, c.replace); }
  return addPicture(D.api.base64ToFile(v, 'result'), c.name, c.replace);
}

/* ---------- MCP client (Streamable HTTP) ---------- */
class McpClient {
  constructor(c) { this.c = c; this.id = 0; }
  async rpc(method, params, notify) {
    const id = notify ? undefined : ++this.id;
    const headers = { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream' };
    if (this.c.secret) headers.Authorization = 'Bearer ' + this.c.secret;
    if (this.sid) headers['Mcp-Session-Id'] = this.sid;
    if (this.version) headers['MCP-Protocol-Version'] = this.version;
    const r = await call(this.c.url, { headers, body: JSON.stringify({ jsonrpc: '2.0', id, method, params }), untilId: id });
    this.sid = r.headers.get('mcp-session-id') || this.sid;
    const text = await r.blob.text();
    if (r.status < 200 || r.status >= 300) throw new Error(failText(r.status, text));
    if (notify) return null;
    let msgs;
    try {
      msgs = /event-stream/.test(r.headers.get('content-type') || '')
        ? text.split(/\r?\n\r?\n/).map(ev => ev.split(/\r?\n/).filter(l => l.startsWith('data:')).map(l => l.slice(5).trim()).join('\n')).filter(Boolean).map(d => JSON.parse(d)).flat()
        : [JSON.parse(text)].flat();
    } catch (_) { throw new Error('這個網址不是 MCP 伺服器（看不懂回覆）'); }
    const m = msgs.find(x => x && x.id === id);
    if (!m) throw new Error('MCP 伺服器沒有回覆結果');
    if (m.error) throw new Error(m.error.message || 'MCP 錯誤');
    return m.result;
  }
  async open() {
    const r = await this.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'darkroom', version: '0.6' } });
    this.version = r.protocolVersion;
    await this.rpc('notifications/initialized', {}, true);
    const tools = []; let cursor;
    do { const t = await this.rpc('tools/list', cursor ? { cursor } : {}); tools.push(...t.tools); cursor = t.nextCursor; } while (cursor && tools.length < 500);
    return tools;
  }
}

/* ================= saved connections ================= */
/* keys stay in memory unless the user ticks 記住; they are never written anywhere else */
const STORE = 'darkroom.connections';
let list = [];
try { list = JSON.parse(localStorage.getItem(STORE)) || []; } catch (_) {}
function save() {
  try { localStorage.setItem(STORE, JSON.stringify(list.map(c => c.remember ? c : { ...c, secret: '' }))); } catch (_) {}
}
const API = { type: 'api', name: '', url: '', authHeader: 'Authorization', authPrefix: 'Bearer', secret: '', remember: false, send: 'form', field: 'image', extra: '', resultPath: '', maxSize: 2048, replace: false };
const PRESETS = {
  api: { ...API, name: '我的 API' },
  removebg: { ...API, name: 'remove.bg 去背', url: 'https://api.remove.bg/v1.0/removebg', authHeader: 'X-Api-Key', authPrefix: '', field: 'image_file', extra: '{"size": "auto"}', maxSize: 4096, replace: true },
  mcp: { type: 'mcp', name: '我的 MCP 伺服器', url: '', secret: '', remember: false },
};
function renderList() {
  const box = $('#cnList');
  box.replaceChildren(...list.map((c, i) => {
    const run = el('button', { className: 'btn sm primary', textContent: c.type === 'mcp' ? '選工具' : '執行' });
    run.addEventListener('click', () => c.type === 'mcp' ? openTools(c, run) : runWith(run, () => runApi(c), '已加入新圖層'));
    const edit = el('button', { className: 'btn sm', textContent: '編輯' });
    edit.addEventListener('click', () => openForm(c, i));
    return el('li', {}, el('div', { className: 'cn-name' }, el('b', { textContent: c.name }), el('small', { textContent: `${c.type === 'mcp' ? 'MCP' : 'API'} · ${hostOf(c.url)}` })), run, edit);
  }));
  $('#cnEmpty').hidden = inClaude || list.length > 0;
}
async function runWith(btn, fn, done) {
  const text = btn.textContent;
  btn.disabled = true; btn.textContent = '處理中…'; status('');
  try { await fn(); status(done, 'ok'); D.toast(done); }
  catch (err) { status(String(err && err.message || err), 'bad'); }
  finally { btn.disabled = false; btn.textContent = text; }
}
function status(text, kind = '') { const s = $('#cnStatus'); s.textContent = text; s.className = 'note ' + kind; s.hidden = !text; }
function show(view) { ['main', 'form', 'tools', 'drive'].forEach(v => { $('#cn-' + v).hidden = v !== view; }); $('#cnClose').hidden = view === 'form' || view === 'tools'; status(''); $('#dlgConnect').scrollTop = 0; }

const input = (value, props = {}) => el('input', { type: 'text', value, autocomplete: 'off', spellcheck: false, ...props });
const select = (value, options) => { const s = el('select', {}, ...Object.entries(options).map(([v, t]) => el('option', { value: v, textContent: t }))); s.value = value; return s; };
function openForm(src, index) {
  const c = { ...src }, f = $('#cnForm'), F = {};
  const add = (key, label, node) => { node.id = 'cn-f-' + key; F[key] = node; return row(label, node); };
  const secret = input(c.secret, { type: 'password', autocomplete: 'new-password', placeholder: c.type === 'mcp' ? '不需要就留空' : '貼上金鑰' });
  const tick = (key, label) => { const b = el('input', { type: 'checkbox', checked: c[key], id: 'cn-f-' + key }); F[key] = b; return el('label', { className: 'row' }, b, el('span', { textContent: label })); };
  const nodes = [add('name', '名稱', input(c.name, { maxLength: 40 })), add('url', '網址', input(c.url, { inputMode: 'url', placeholder: 'https://' })), add('secret', c.type === 'mcp' ? '存取權杖' : '金鑰', secret), tick('remember', '把金鑰記在這個瀏覽器（共用電腦請不要勾）')];
  if (c.type === 'api') nodes.push(el('details', { open: !c.url },
    el('summary', { textContent: '進階設定' }),
    add('authHeader', '金鑰標頭', input(c.authHeader)), add('authPrefix', '金鑰前綴', input(c.authPrefix, { placeholder: '例如 Bearer，可留空' })),
    add('send', '送出方式', select(c.send, { form: '表單檔案（multipart）', json: 'JSON，base64', 'json-url': 'JSON，data: 網址', raw: '直接送影像內容' })),
    add('field', '影像欄位', input(c.field)), add('extra', '其他欄位', input(c.extra, { placeholder: '{"size": "auto"}' })),
    add('resultPath', '影像在回覆的哪裡', input(c.resultPath, { placeholder: '直接回傳影像就留空；JSON 例如 data.0.b64_json' })),
    add('maxSize', '長邊上限 px', input(c.maxSize, { type: 'number', min: 64, max: 8192 })),
    tick('replace', '結果取代畫面（隱藏原本的圖層）')));
  f.replaceChildren(...nodes);
  $('#cnDelete').hidden = index == null;
  $('#cnDelete').onclick = () => { list.splice(index, 1); save(); renderList(); show('main'); };
  $('#cnSave').onclick = () => {
    for (const [k, n] of Object.entries(F)) c[k] = n.type === 'checkbox' ? n.checked : n.type === 'number' ? +n.value || 2048 : n.value.trim();
    if (!/^https?:\/\/[^/]/i.test(c.url)) return status('請填入 http:// 或 https:// 開頭的網址', 'bad');
    if (c.type === 'api') {
      try { const x = c.extra ? JSON.parse(c.extra) : {}; if (!x || typeof x !== 'object' || Array.isArray(x)) throw 0; } catch (_) { return status('「其他欄位」要是 JSON 物件，例如 {"size": "auto"}', 'bad'); }
      if (!c.field && c.send !== 'raw') return status('請填影像欄位的名稱', 'bad');
    }
    c.name = c.name || hostOf(c.url);
    if (index == null) list.push(c); else list[index] = c;
    save(); renderList(); show('main');
  };
  show('form');
}

/* ---------- tools of an MCP server: pick one, fill in its fields, run ---------- */
async function openTools(c, btn) {
  const client = new McpClient(c); let tools;
  btn.disabled = true; status('連線中…');
  try { tools = await client.open(); } catch (err) { status(String(err.message || err), 'bad'); return; } finally { btn.disabled = false; }
  if (!tools.length) return status('這個伺服器沒有提供工具', 'bad');
  show('tools');
  $('#cnToolsTitle').textContent = c.name;
  const pick = $('#cnTool'), box = $('#cnArgs'), out = $('#cnOut');
  pick.replaceChildren(...tools.map((t, i) => el('option', { value: i, textContent: t.title || t.name })));
  let fields = [];
  const draw = () => {
    const t = tools[+pick.value], sch = t.inputSchema || {}, need = sch.required || [];
    $('#cnToolDesc').textContent = (t.description || '').slice(0, 400);
    out.replaceChildren(); status('');
    fields = Object.entries(sch.properties || {}).map(([key, p]) => {
      const type = Array.isArray(p.type) ? p.type.find(x => x !== 'null') : p.type;
      let node, read;
      if (p.enum) { node = select(String(p.default ?? (need.includes(key) ? p.enum[0] : '')), { ...(need.includes(key) ? {} : { '': '（不填）' }), ...Object.fromEntries(p.enum.map(v => [v, v])) }); read = () => p.enum.find(v => String(v) === node.value); }
      else if (type === 'boolean') { node = select(p.default == null ? '' : String(p.default), { '': '（不填）', true: '是', false: '否' }); read = () => node.value ? node.value === 'true' : undefined; }
      else if (type === 'number' || type === 'integer') { node = input(p.default ?? '', { type: 'number', step: type === 'integer' ? 1 : 'any' }); read = () => node.value === '' ? undefined : +node.value; }
      else if (type === 'object' || type === 'array') { node = input(p.default ? JSON.stringify(p.default) : '', { placeholder: type === 'array' ? '[…]' : '{…}' }); read = () => node.value.trim() ? JSON.parse(node.value) : undefined; }
      else {
        const text = input(p.default ?? '', { placeholder: (p.description || '').slice(0, 80) });
        const looks = /image|img|photo|picture|base64|b64|data/i.test(key) && !/name|path|type|format|url$/i.test(key);
        const src = select(looks ? 'b64' : 'text', { text: '自己輸入', b64: '目前影像（base64）', url: '目前影像（data: 網址）' });
        const sync = () => { text.hidden = src.value !== 'text'; }; src.addEventListener('change', sync); sync();
        node = el('div', { className: 'cn-pair' }, src, text);
        read = async () => src.value === 'text' ? (text.value === '' && !need.includes(key) ? undefined : text.value) : (src.value === 'url' ? 'data:image/png;base64,' : '') + await D.api.blobToBase64(await currentPicture(2048));
      }
      if (p.description) node.title = p.description;
      return { key, read, row: row(key + (need.includes(key) ? ' *' : ''), node) };
    });
    box.replaceChildren(...fields.map(f => f.row));
  };
  pick.onchange = draw; draw();
  $('#cnCall').onclick = () => runWith($('#cnCall'), async () => {
    const args = {};
    for (const f of fields) {
      let v; try { v = await f.read(); } catch (_) { throw new Error(`「${f.key}」不是正確的 JSON`); }
      if (v !== undefined) args[f.key] = v;
    }
    const r = await client.rpc('tools/call', { name: tools[+pick.value].name, arguments: args });
    const parts = r.content || [], texts = parts.filter(x => x.type === 'text').map(x => x.text).join('\n');
    if (r.isError) throw new Error(texts.slice(0, 300) || '工具執行失敗');
    out.replaceChildren(...parts.filter(x => x.type === 'image').map(x => {
      const blob = new Blob([fromB64(x.data)], { type: x.mimeType }), img = el('img', { alt: '工具回傳的影像', src: URL.createObjectURL(blob) });
      const add = el('button', { className: 'btn sm primary', textContent: '加為圖層' });
      add.addEventListener('click', () => runWith(add, () => addPicture(blob, c.name, false), '已加入新圖層'));
      return el('div', { className: 'cn-img' }, img, add);
    }), ...(texts ? [el('pre', { textContent: texts.slice(0, 4000) })] : []));
  }, '完成');
}

/* ================= Google Drive, only inside Claude ================= */
const DRIVE = 'Google Drive';
let drive = null;
function driveError(e) {
  return {
    needs_reauth: 'Google Drive 的授權過期了，請到 claude.ai「設定 → 連接器」重新連接', server_not_connected: '請先到 claude.ai「設定 → 連接器」加入 Google Drive',
    selection_required: '你有多個 Google Drive 連接器，請先在 Claude 的提示中選一個', not_in_manifest: '你沒有允許這個頁面使用 Google Drive', consent_required: '你沒有允許這個頁面使用 Google Drive',
    approval_required: '這個動作需要你按「允許」', blocked_by_policy: '你的組織不允許這個動作', cancelled: '已取消', capability_disabled: '這裡不能把檔案傳到 Google Drive',
    server_unavailable: 'Google Drive 暫時沒有回應，請稍後再試',
  }[e && e.code] || 'Google Drive 發生問題：' + String(e && e.message || e).slice(0, 160);
}
async function driveBrowse(more) {
  show('drive');
  const box = $('#cnFiles');
  if (!more) box.replaceChildren();
  status('讀取中…');
  try {
    const q = $('#cnSearch').value.trim().replace(/[\\']/g, '\\$&');
    const r = await drive.callTool(DRIVE, 'search_files', { query: `mimeType contains 'image/'${q ? ` and title contains '${q}'` : ''}`, pageSize: 20, excludeContentSnippets: true, ...(q ? {} : { orderBy: 'modifiedTime desc' }), ...(more ? { pageToken: more } : {}) });
    const p = r.payload || {}, files = p.files || [];
    box.append(...files.map(f => {
      const b = el('button', { className: 'cn-file' }, el('b', { textContent: f.title }), el('small', { textContent: `${String(f.modifiedTime || '').slice(0, 10)} · ${(+f.fileSize / 1048576 || 0).toFixed(1)} MB` }));
      b.addEventListener('click', () => driveOpen(f));
      return b;
    }));
    const next = $('#cnMore'); next.hidden = !p.nextPageToken; next.onclick = () => driveBrowse(p.nextPageToken);
    status(box.children.length ? '' : '找不到影像');
  } catch (e) { status(driveError(e), 'bad'); }
}
async function driveOpen(f) {
  status(`下載 ${f.title}…`);
  try {
    const r = await drive.callTool(DRIVE, 'download_file_content', { fileId: f.id }, { cache: false });
    const file = driveFile(r, f);
    if (!file) throw new Error('看不懂 Google Drive 回傳的檔案');
    D.closeModal();
    await D.ops.openFile(file);
  } catch (e) { status(driveError(e), 'bad'); }
}
/* the file arrives as base64, as a field of the answer or as an image/resource block */
function driveFile(r, f) {
  const p = r.payload, found = [];
  if (p && typeof p === 'object') found.push(p.content, p.base64Content, p.data, p.blob, p.fileContent); else found.push(p);
  for (const b of r.content || []) found.push(b.data, b.resource && b.resource.blob);
  for (const v of found) { if (typeof v !== 'string' || v.length < 40) continue; try { return D.api.base64ToFile(v, f.title); } catch (_) {} }
  return null;
}
async function driveSave() {
  const fmt = $('#expFmt').value, name = ($('#expName').value.trim() || 'darkroom') + '.' + fmt, note = $('#expInfo'), btn = $('#expDrive');
  btn.disabled = true; note.textContent = '正在存到 Google Drive…';
  try {
    const blob = await D.ops.renderExport({ format: fmt, quality: +$('#expQuality').value, scale: +$('#expScale').value });
    if (blob.size > 16 * 1048576) throw new Error('檔案超過 16 MB，請改用 JPEG 或縮小');
    const canFile = (await drive.listTools()).fileArgs;
    if (!canFile && blob.size > 700000) throw new Error('這個版本的 Claude 只能存 0.7 MB 以下的檔案，請改用 JPEG 或縮小');
    await drive.callTool(DRIVE, 'create_file', { title: name, contentMimeType: blob.type, base64Content: canFile ? { $file: { data: blob, name: name.replace(/[^\w.-]+/g, '_'), type: blob.type } } : await D.api.blobToBase64(blob) });
    note.textContent = `已存到 Google Drive：${name}`; D.toast('已存到 Google Drive');
  } catch (e) { note.textContent = driveError(e); }
  finally { btn.disabled = false; }
}
if (inClaude) window.claude.use('mcp').then(m => {
  drive = m;
  $$('.needs-drive').forEach(n => { n.hidden = !m; });
}).catch(() => {});

/* ================= dialog ================= */
function openConnect(view = 'main') { D.openModal('#dlgConnect'); $('#cnClaudeNote').hidden = !inClaude; $('#cnAdd').hidden = inClaude; renderList(); showBridge(); show(view); }
$$('[data-connect]').forEach(b => b.addEventListener('click', () => { if (b.dataset.connect === 'drive') { openConnect('drive'); driveBrowse(); } else openConnect(); }));
$$('#cnAdd button').forEach(b => b.addEventListener('click', () => openForm({ ...PRESETS[b.dataset.preset] })));
$$('#dlgConnect [data-back]').forEach(b => b.addEventListener('click', () => show('main')));
$('#cnSearch').addEventListener('keydown', e => { if (e.key === 'Enter') driveBrowse(); });
$('#cnFind').addEventListener('click', () => driveBrowse());
$('#expDrive').addEventListener('click', driveSave);
$('#cnCopy').addEventListener('click', async () => {
  try { await navigator.clipboard.writeText($('#cnCmd').textContent); D.toast('已複製'); }
  catch (_) { getSelection().selectAllChildren($('#cnCmd')); }
});
D.connect = { get bridge() { return bridge.on; } };
startBridge();
})();
