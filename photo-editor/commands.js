/* The one list of things other programs can ask Darkroom to do.
   Everything between the BEGIN/END marks is plain JSON: the page reads it here, and
   bridge/darkroom_bridge.py reads the same text to publish it as MCP tools and a REST API.
   "read": true = does not change the picture. */
window.DARKROOM_COMMANDS = /*BEGIN*/[
  {
    "name": "get_state", "title": "讀取目前狀態", "read": true,
    "description": "Read the open document: size in pixels, layers from bottom to top (id, name, visible, opacity, blend, active) and whether undo/redo is possible.",
    "inputSchema": { "type": "object", "properties": {}, "additionalProperties": false }
  },
  {
    "name": "get_preview", "title": "看目前畫面", "read": true, "image": true,
    "description": "Return a small JPEG of the picture as it looks now, to check a result.",
    "inputSchema": { "type": "object", "properties": {
      "max_size": { "type": "integer", "minimum": 64, "maximum": 2048, "default": 768, "description": "Longest side in pixels" }
    }, "additionalProperties": false }
  },
  {
    "name": "open_image", "title": "開啟影像",
    "description": "Open a picture. Without as_layer it replaces the open document (its undo history is lost); with as_layer it is placed as a new layer.",
    "inputSchema": { "type": "object", "properties": {
      "data": { "type": "string", "description": "The picture as base64 or a data: URL" },
      "name": { "type": "string", "default": "image" },
      "as_layer": { "type": "boolean", "default": false }
    }, "required": ["data"], "additionalProperties": false }
  },
  {
    "name": "new_canvas", "title": "新增畫布",
    "description": "Start an empty document. Replaces the open one (its undo history is lost).",
    "inputSchema": { "type": "object", "properties": {
      "width": { "type": "integer", "minimum": 1, "maximum": 8192 },
      "height": { "type": "integer", "minimum": 1, "maximum": 8192 },
      "background": { "type": "string", "default": "#ffffff", "description": "#rrggbb or transparent", "pattern": "^(#[0-9a-fA-F]{6}|transparent)$" }
    }, "required": ["width", "height"], "additionalProperties": false }
  },
  {
    "name": "remove_background", "title": "去除背景",
    "description": "Cut the subject of the active layer out of its background. The original stays as a hidden layer. method ai finds people, products and animals; method plain removes a single-colour background and is faster.",
    "inputSchema": { "type": "object", "properties": {
      "method": { "type": "string", "enum": ["ai", "plain"], "default": "ai" },
      "background": { "type": "string", "enum": ["transparent", "white", "color", "blur", "mono"], "default": "transparent" },
      "color": { "type": "string", "pattern": "^#[0-9a-fA-F]{6}$", "default": "#ffffff", "description": "Used with background color" },
      "shadow": { "type": "number", "minimum": 0, "maximum": 100, "default": 0 },
      "edge": { "type": "number", "minimum": 0, "maximum": 100, "default": 60, "description": "How closely the cut follows edges in the photo" },
      "hardness": { "type": "number", "minimum": 0, "maximum": 100, "default": 35 },
      "defringe": { "type": "number", "minimum": 0, "maximum": 100, "default": 70, "description": "Remove old background colour from the edge" },
      "feather": { "type": "number", "minimum": 0, "maximum": 20, "default": 1 },
      "tolerance": { "type": "number", "minimum": 1, "maximum": 100, "default": 22, "description": "Used with method plain" }
    }, "additionalProperties": false }
  },
  {
    "name": "apply_flash_look", "title": "套用閃光相機風格",
    "description": "Give the active layer the look of a compact camera with direct flash.",
    "inputSchema": { "type": "object", "properties": {
      "look": { "type": "string", "enum": ["gr-pos", "gr-neg", "gr-mono", "canon-ccd", "canon-warm", "fuji-cc", "fuji-neg", "fuji-qs", "sony-cyber", "contax"], "description": "gr = Ricoh GR, canon-ccd = cool Canon IXUS, canon-warm = warm Canon G7X, fuji-cc = Classic Chrome, fuji-neg = Classic Neg, fuji-qs = QuickSnap disposable, sony-cyber = Sony Cyber-shot, contax = Contax T2" },
      "amount": { "type": "number", "minimum": 0, "maximum": 100, "default": 100, "description": "Overall strength" },
      "flash": { "type": "number", "minimum": 0, "maximum": 100 },
      "bgDark": { "type": "number", "minimum": 0, "maximum": 100, "description": "How dark the background falls" },
      "smooth": { "type": "number", "minimum": 0, "maximum": 100, "description": "Skin smoothing" },
      "white": { "type": "number", "minimum": 0, "maximum": 100, "description": "Skin brightening" },
      "grain": { "type": "number", "minimum": 0, "maximum": 100 },
      "center_x": { "type": "number", "minimum": 0, "maximum": 1, "description": "Flash centre, 0 left to 1 right" },
      "center_y": { "type": "number", "minimum": 0, "maximum": 1, "description": "Flash centre, 0 top to 1 bottom" },
      "date_stamp": { "type": "boolean" },
      "date_text": { "type": "string", "maxLength": 14, "pattern": "^[0-9 '\\-]*$" }
    }, "required": ["look"], "additionalProperties": false }
  },
  {
    "name": "apply_filter", "title": "套用濾鏡",
    "description": "Apply a classic one-tap filter to the active layer.",
    "inputSchema": { "type": "object", "properties": {
      "filter": { "type": "string", "enum": ["mono", "noir", "sepia", "warm", "cool", "fade", "vivid", "retro", "invert", "auto", "pixel", "emboss", "edges", "soft"] },
      "strength": { "type": "number", "minimum": 0, "maximum": 100, "default": 100 }
    }, "required": ["filter"], "additionalProperties": false }
  },
  {
    "name": "adjust", "title": "調整光線與色彩",
    "description": "Adjust light and colour of the active layer. 0 means no change.",
    "inputSchema": { "type": "object", "properties": {
      "exposure": { "type": "number", "minimum": -100, "maximum": 100 },
      "brightness": { "type": "number", "minimum": -100, "maximum": 100 },
      "contrast": { "type": "number", "minimum": -100, "maximum": 100 },
      "highlights": { "type": "number", "minimum": -100, "maximum": 100 },
      "shadows": { "type": "number", "minimum": -100, "maximum": 100 },
      "temperature": { "type": "number", "minimum": -100, "maximum": 100, "description": "Positive is warmer" },
      "tint": { "type": "number", "minimum": -100, "maximum": 100 },
      "hue": { "type": "number", "minimum": -180, "maximum": 180 },
      "saturation": { "type": "number", "minimum": -100, "maximum": 100 },
      "vibrance": { "type": "number", "minimum": -100, "maximum": 100 },
      "sharpen": { "type": "number", "minimum": 0, "maximum": 100 },
      "blur": { "type": "number", "minimum": 0, "maximum": 40 },
      "vignette": { "type": "number", "minimum": 0, "maximum": 100 },
      "grain": { "type": "number", "minimum": 0, "maximum": 100 }
    }, "additionalProperties": false, "minProperties": 1 }
  },
  {
    "name": "add_text", "title": "加入文字",
    "description": "Add text as a new layer. x, y is the top of the first line in pixels.",
    "inputSchema": { "type": "object", "properties": {
      "text": { "type": "string", "minLength": 1, "maxLength": 2000 },
      "x": { "type": "number" }, "y": { "type": "number" },
      "size": { "type": "number", "minimum": 6, "maximum": 1000, "default": 72 },
      "color": { "type": "string", "pattern": "^#[0-9a-fA-F]{6}$", "default": "#ffffff" },
      "weight": { "type": "string", "enum": ["400", "700"], "default": "700" },
      "align": { "type": "string", "enum": ["left", "center", "right"], "default": "left" },
      "shadow": { "type": "boolean", "default": false }
    }, "required": ["text", "x", "y"], "additionalProperties": false }
  },
  {
    "name": "transform", "title": "裁切、縮放、旋轉",
    "description": "Change the whole document. crop needs x, y, width, height; resize needs width and/or height (one keeps proportions); the others need nothing more.",
    "inputSchema": { "type": "object", "properties": {
      "action": { "type": "string", "enum": ["crop", "resize", "rotate_left", "rotate_right", "flip_horizontal", "flip_vertical"] },
      "x": { "type": "number", "minimum": 0 }, "y": { "type": "number", "minimum": 0 },
      "width": { "type": "number", "minimum": 1, "maximum": 8192 },
      "height": { "type": "number", "minimum": 1, "maximum": 8192 }
    }, "required": ["action"], "additionalProperties": false }
  },
  {
    "name": "edit_layer", "title": "編輯圖層",
    "description": "Change one layer. Without id it uses the active layer. select makes it active; set changes name, visible, opacity or blend; the others act on it. flatten joins all layers.",
    "inputSchema": { "type": "object", "properties": {
      "id": { "type": "integer", "description": "From get_state" },
      "action": { "type": "string", "enum": ["select", "set", "duplicate", "delete", "move_up", "move_down", "merge_down", "flatten"] },
      "name": { "type": "string", "minLength": 1, "maxLength": 80 },
      "visible": { "type": "boolean" },
      "opacity": { "type": "number", "minimum": 0, "maximum": 100 },
      "blend": { "type": "string", "enum": ["source-over", "multiply", "screen", "overlay", "darken", "lighten", "color-dodge", "color-burn", "hard-light", "soft-light", "difference", "exclusion", "hue", "saturation", "color", "luminosity"] }
    }, "required": ["action"], "additionalProperties": false }
  },
  {
    "name": "undo", "title": "復原", "description": "Take back the last steps.",
    "inputSchema": { "type": "object", "properties": { "steps": { "type": "integer", "minimum": 1, "maximum": 30, "default": 1 } }, "additionalProperties": false }
  },
  {
    "name": "redo", "title": "重做", "description": "Repeat steps that were taken back.",
    "inputSchema": { "type": "object", "properties": { "steps": { "type": "integer", "minimum": 1, "maximum": 30, "default": 1 } }, "additionalProperties": false }
  },
  {
    "name": "export_image", "title": "匯出影像", "read": true, "image": true,
    "description": "Return the finished picture at full size.",
    "inputSchema": { "type": "object", "properties": {
      "format": { "type": "string", "enum": ["png", "jpg", "webp"], "default": "png" },
      "quality": { "type": "integer", "minimum": 10, "maximum": 100, "default": 92 },
      "scale": { "type": "number", "minimum": 0.05, "maximum": 2, "default": 1 }
    }, "additionalProperties": false }
  }
]/*END*/;
