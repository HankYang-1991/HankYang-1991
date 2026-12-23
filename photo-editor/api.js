/* 暗房 Darkroom — command layer: `await Darkroom.run('remove_background', { background: 'white' })`.
   Checks arguments against commands.js, runs one command at a time, and answers with plain data. */
(() => {
'use strict';
const D = window.Darkroom, S = D.S, LIST = window.DARKROOM_COMMANDS;

/* the part of JSON Schema that commands.js uses */
function check(schema, args) {
  const props = schema.properties, out = {};
  if (args == null) args = {};
  if (typeof args !== 'object' || Array.isArray(args)) throw new Error('arguments must be an object');
  for (const k of Object.keys(args)) if (!Object.hasOwn(props, k)) throw new Error(`unknown argument "${k}"; allowed: ${Object.keys(props).join(', ') || 'none'}`);
  for (const [k, p] of Object.entries(props)) {
    let v = args[k];
    if (v == null) { if ((schema.required || []).includes(k)) throw new Error(`missing argument "${k}"`); if ('default' in p) out[k] = p.default; continue; }
    const type = p.type === 'integer' ? 'number' : p.type;
    if (typeof v !== type || (type === 'number' && !Number.isFinite(v))) throw new Error(`"${k}" must be a ${p.type}`);
    if (p.type === 'integer' && !Number.isInteger(v)) throw new Error(`"${k}" must be a whole number`);
    if (p.enum && !p.enum.includes(v)) throw new Error(`"${k}" must be one of: ${p.enum.join(', ')}`);
    if (p.minimum != null && v < p.minimum || p.maximum != null && v > p.maximum) throw new Error(`"${k}" must be between ${p.minimum ?? '-∞'} and ${p.maximum ?? '∞'}`);
    if (p.minLength && v.length < p.minLength || p.maxLength && v.length > p.maxLength) throw new Error(`"${k}" has the wrong length`);
    if (p.pattern && !new RegExp(p.pattern).test(v)) throw new Error(`"${k}" has the wrong format (${p.description || p.pattern})`);
    out[k] = v;
  }
  if (schema.minProperties && Object.keys(args).length < schema.minProperties) throw new Error('give at least one value');
  return out;
}

const blobToBase64 = blob => new Promise((res, rej) => {
  const r = new FileReader(); r.onload = () => res(r.result.slice(r.result.indexOf(',') + 1)); r.onerror = () => rej(new Error('read failed')); r.readAsDataURL(blob);
});
const TYPES = [['iVBOR', 'image/png'], ['/9j/', 'image/jpeg'], ['UklGR', 'image/webp'], ['R0lGOD', 'image/gif']];
function base64ToFile(data, name) {
  const m = /^data:([^;,]+)[^,]*,/.exec(data), body = (m ? data.slice(m[0].length) : data).replace(/\s+/g, '').replace(/-/g, '+').replace(/_/g, '/');
  const type = (TYPES.find(t => body.startsWith(t[0])) || [])[1] || (m && m[1].startsWith('image/') ? m[1] : null);
  if (!type) throw new Error('this is not a PNG, JPEG, WebP or GIF picture');
  let bin;
  try { bin = atob(body); } catch (_) { throw new Error('the picture is not valid base64'); }
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new File([bytes], name, { type });
}

const state = () => ({
  width: S.w, height: S.h,
  layers: S.layers.map((l, i) => ({ id: l.id, name: l.name, visible: l.visible, opacity: Math.round(l.opacity * 100), blend: l.blend, active: i === S.active })),
  can_undo: D.ops.canUndo(), can_redo: D.ops.canRedo(),
});
async function picture(options) {
  const blob = await D.ops.renderExport(options);
  if (!blob) throw new Error('the picture is too large to export at this size');
  const img = await createImageBitmap(blob);
  return { image: { data: await blobToBase64(blob), mimeType: blob.type }, width: img.width, height: img.height };
}
function pick(id) {
  if (id == null) return D.activeLayer();
  const i = S.layers.findIndex(l => l.id === id);
  if (i < 0) throw new Error(`no layer with id ${id}; call get_state for the list`);
  D.commitAdjustIfAny();
  S.active = i;
  return S.layers[i];
}
const redraw = () => { document.dispatchEvent(new Event('darkroom:layers')); D.render(); };

const RUN = {
  get_state: async () => state(),
  get_preview: a => picture({ format: 'jpg', quality: 80, scale: Math.min(1, a.max_size / Math.max(S.w, S.h)) }),
  export_image: a => picture(a),
  async open_image(a) {
    const file = base64ToFile(a.data, a.name), was = D.activeLayer();
    await D.ops.openFile(file, a.as_layer);
    if (D.activeLayer() === was) throw new Error('the picture could not be read');
  },
  async new_canvas(a) { D.ops.newDocument(a.width, a.height, a.background); },
  async remove_background({ tolerance, ...a }) { return { ...await D.removeBackground({ ...a, tolerance }), ...state() }; },
  async apply_flash_look({ look, center_x, center_y, date_stamp, date_text, ...sliders }) {
    const center = center_x != null || center_y != null ? { x: center_x ?? 0.5, y: center_y ?? 0.42 } : null;
    D.applyFlash(look, { center, date: date_stamp ?? (date_text ? true : undefined), date_text, ...sliders });
  },
  async apply_filter(a) { D.ops.filter(a.filter, a.strength); },
  async adjust(a) { D.ops.adjust(a); },
  async add_text(a) { await document.fonts.ready; D.ops.addText(a); },
  async transform(a) {
    const simple = { rotate_left: 'rotL', rotate_right: 'rotR', flip_horizontal: 'flipH', flip_vertical: 'flipV' }[a.action];
    if (simple) return void D.ops.image(simple);
    if (a.action === 'crop') {
      if ([a.x, a.y, a.width, a.height].some(v => v == null)) throw new Error('crop needs x, y, width and height');
      if (a.x >= S.w || a.y >= S.h) throw new Error(`the crop starts outside the ${S.w}×${S.h} picture`);
      return void D.ops.cropTo(a.x, a.y, a.width, a.height);
    }
    if (a.width == null && a.height == null) throw new Error('resize needs width or height');
    D.ops.resizeTo(a.width ?? S.w * a.height / S.h, a.height ?? S.h * a.width / S.w);
  },
  async edit_layer({ id, action, ...set }) {
    if (action === 'flatten') { if (S.layers.length > 1) D.ops.image('flatten'); return; }
    const l = pick(id), i = S.active;
    if (action === 'select') return redraw();
    if (action === 'set') {
      if (!Object.keys(set).length) throw new Error('set needs name, visible, opacity or blend');
      if (set.opacity != null) set.opacity /= 100;
      Object.assign(l, set);
      return D.commit('圖層設定');
    }
    const no = { delete: S.layers.length < 2 && 'the last layer cannot be deleted', move_up: i === S.layers.length - 1 && 'already the top layer', move_down: i === 0 && 'already the bottom layer', merge_down: i === 0 && 'nothing below to merge with' }[action];
    if (no) { redraw(); throw new Error(no); }
    D.ops.layer({ duplicate: 'lyDup', delete: 'lyDel', move_up: 'lyUp', move_down: 'lyDown', merge_down: 'lyMerge' }[action]);
  },
  async undo(a) { let n = 0; if (D.session) D.session.cancel(); while (n < a.steps && D.ops.canUndo()) { D.ops.undo(); n++; } return { undone: n, ...state() }; },
  async redo(a) { let n = 0; while (n < a.steps && D.ops.canRedo()) { D.ops.redo(); n++; } return { redone: n, ...state() }; },
};

let queue = Promise.resolve();
D.run = (name, args) => {
  const job = queue.then(async () => {
    const cmd = LIST.find(c => c.name === name);
    if (!cmd) throw new Error(`unknown command "${name}"; available: ${LIST.map(c => c.name).join(', ')}`);
    return (await RUN[name](check(cmd.inputSchema, args))) || state();
  });
  queue = job.catch(() => {});
  return job;
};
D.api = { commands: LIST, blobToBase64, base64ToFile };
})();
