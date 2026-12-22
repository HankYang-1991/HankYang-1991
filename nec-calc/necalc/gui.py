"""Tkinter desktop GUI (English / 繁體中文) for the NEC design calculator."""
import datetime
import json
import math
import os
import re
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox

from . import tables as T
from . import engine as E
from . import loads as L
from . import tray as TR
from . import shortcircuit as SC
from . import harmonics as HM
from . import report as R
from . import panel_io as PIO
from .codes import EDITIONS
from .i18n import tr, opt

WIRING_CODES = ("1ph2w", "1ph3w", "3ph3w", "3ph4w")
CONDUITS = ("EMT", "IMC", "RMC", "PVC40", "PVC80")
LOAD_TYPES = ("lighting", "receptacle", "heating", "equipment", "other")
CONT_DEFAULT = {"lighting": 100, "heating": 100, "receptacle": 0,
                "equipment": 0, "other": 0}

DEFAULTS = {
    # global
    "lang": "en", "edition": "2023",
    # branch / feeder
    "br.kind": "branch", "br.type": "lighting", "br.value": "1440",
    "br.unit": "VA", "br.pf": "0.9", "br.cont": "100", "br.ocpd": "",
    "br.motor_va": "0",
    # motor
    "mo.hp": "10", "mo.device": "itcb", "mo.fla": "", "mo.flc": "",
    "mo.sf": True, "mo.eeb": False,
    # transformer
    "xf.kva": "1500", "xf.pri_v": "24900", "xf.sec_v": "480",
    "xf.phases": "3", "xf.z": "5.75", "xf.loc": "any", "xf.pri_dev": "fuse",
    "xf.sec_dev": "cb", "xf.scheme": "pri_sec", "xf.pri_len": "100",
    "xf.pri_method": "cable", "xf.pri_fault": "0",
    # MV cable
    "mv.kv": "24.9", "mv.amps": "35", "mv.mat": "cu", "mv.ins": "25kV_133",
    "mv.fault": "10", "mv.time": "0.5", "mv.t1": "90", "mv.t2": "250",
    "mv.ocpd_type": "fuse", "mv.ocpd": "65", "mv.df": "1.25",
    "mv.conduit": "PVC40", "mv.od": "0", "mv.egc": True,
    # tray
    "tr.type": "ladder", "tr.depth": "4", "tr.width": "0",
    "tr.covered": False, "tr.arr": "random", "tr.ambient": "30",
    "tr.c.name": "F-1", "tr.c.kind": "lv_multi", "tr.c.size": "4/0",
    "tr.c.n": "3", "tr.c.qty": "1", "tr.c.od": "0", "tr.c.mat": "cu",
    "tr.c.ins": "25kV_133",
    # panel load calc
    "lc.name": "LP-1", "lc.system": "208Y/120", "lc.div": "1.0",
    "lc.tpf": "0.95", "lc.flen": "",
    "lc.l.name": "Lighting", "lc.l.ckt": "", "lc.l.cat": "lighting",
    "lc.l.qty": "1",
    "lc.l.rating": "1000", "lc.l.unit": "VA", "lc.l.pf": "0.9",
    "lc.l.v": "120", "lc.l.ph": "1", "lc.l.cont": False, "lc.l.df": "",
    "lc.l.conn": "auto",
    # reference
    "ref.table": "310.16",
    # short circuit / IC
    "sc.kv": "24.9", "sc.fault": "0", "sc.xr": "15", "sc.ztol": True,
    "sc.e.name": "PNL-1", "sc.e.kind": "cable", "sc.e.kva": "75",
    "sc.e.z_pct": "4.5", "sc.e.xr": "3", "sc.e.sec_v": "208",
    "sc.e.length_ft": "50", "sc.e.size": "4/0", "sc.e.sets": "1",
    "sc.e.material": "cu", "sc.e.conduit": "steel", "sc.e.rating": "800",
    "sc.e.device": "mccb", "sc.e.aic_ka": "0", "sc.e.motor_a": "0",
    # harmonics
    "hm.v": "480", "hm.isc": "52.3", "hm.il": "0", "hm.lin": "400",
    "hm.e.name": "VFD-1", "hm.e.qty": "1", "hm.e.hp": "50",
    "hm.e.drive_type": "6p_ac3", "hm.e.load_pct": "100", "hm.e.input_a": "0",
    "hm.e.thd_pct": "0",
    # system links (single source of truth between tabs)
    "link.mv_src": False, "link.xf_src": False, "link.sc_xf": False,
    "link.hm_bus": "", "link.br_bus": "", "link.lc_bus": "",
}

WIRING_DEFAULTS = {
    "br": dict(voltage="120", wiring="1ph2w", length="100", pf="0.9",
               vd="3", conduit="EMT"),
    "mo": dict(voltage="480", wiring="3ph3w", length="150", pf="0.85",
               vd="3", conduit="EMT"),
    "xf": dict(voltage="480", wiring="3ph4w", length="25", pf="0.9",
               vd="2", conduit="RMC"),
    "lc": dict(voltage="208", wiring="3ph4w", length="100", pf="0.9",
               vd="2", conduit="EMT"),
}
for _p, _d in WIRING_DEFAULTS.items():
    DEFAULTS.update({
        f"{_p}.w.voltage": _d["voltage"], f"{_p}.w.wiring": _d["wiring"],
        f"{_p}.w.mat": "cu", f"{_p}.w.ins": "THHN", f"{_p}.w.term": "75",
        f"{_p}.w.amb": "30", f"{_p}.w.extra": "0", f"{_p}.w.nccc": False,
        f"{_p}.w.sets": "0", f"{_p}.w.max": "500",
        f"{_p}.w.len": _d["length"], f"{_p}.w.pf": _d["pf"],
        f"{_p}.w.vd": _d["vd"], f"{_p}.w.conduit": _d["conduit"],
        f"{_p}.w.min": "12",
        # busway (Article 368); transformer secondaries default to busway
        f"{_p}.w.method": "busway" if _p == "xf" else "cable",
        f"{_p}.w.bw_type": "bw_feeder", f"{_p}.w.bw_neutral": "n100",
        f"{_p}.w.bw_ground": "g_int50", f"{_p}.w.bw_load": "concentrated",
        f"{_p}.w.bw_rating": "0", f"{_p}.w.bw_r": "0", f"{_p}.w.bw_x": "0",
        f"{_p}.w.bw_sccr": "0", f"{_p}.w.fault": "0",
        f"{_p}.w.bw_bracing": "auto", f"{_p}.w.bw_runs": "0",
    })

PANEL_EXAMPLE = L.EXAMPLE_LOADS

SC_EXAMPLE = [
    SC.SCSegment("MSB", "xfmr", kva=2500, z_pct=5.75, xr=8, sec_v=480,
                 device="lvpcb", aic_ka=65, motor_a=500),
    SC.SCSegment("DP-1", "busway", length_ft=150, rating=2000,
                 device="iccb", aic_ka=65),
    SC.SCSegment("DP-2", "cable", length_ft=200, size="500", sets=2,
                 device="mccb", aic_ka=35),
    SC.SCSegment("T-LP1", "xfmr", kva=75, z_pct=4.5, xr=3, sec_v=208,
                 device="mccb", aic_ka=10),
    SC.SCSegment("LP-1", "cable", length_ft=30, size="4/0",
                 device="mccb", aic_ka=10),
]

HARM_EXAMPLE = [
    HM.HarmDrive("AHU fans", 4, 50, "6p"),
    HM.HarmDrive("CHW pumps", 3, 75, "6p_ac3"),
    HM.HarmDrive("Cooling tower", 2, 40, "6p_dc"),
]

TRAY_EXAMPLE = [
    TR.TrayCable("FDR-1 (2 sets)", "lv_multi", "500", 3, 2),
    TR.TrayCable("FDR-2", "lv_multi", "4/0", 4, 1),
    TR.TrayCable("Branch circuits", "lv_multi", "10", 3, 12),
    TR.TrayCable("Control", "control", "14", 3, 8, od_in=0.55),
]


# which calculation each input belongs to (entry forms of the list editors
# are not inputs until a row is added; "tr_form" feeds the capacity table)
VAR_TABS = (("br.", ("br",)), ("mo.", ("mo",)), ("xf.", ("xf",)),
            ("mv.", ("mv", "xf")), ("tr.c.", ("tr_form",)), ("tr.", ("tr",)),
            ("lc.l.", ()), ("lc.", ("lc",)), ("sc.e.", ()), ("sc.", ("sc",)),
            ("hm.e.", ()), ("hm.", ("hm",)))
TAB_KEYS = ("br", "mo", "xf", "mv", "tr", "lc", "sc", "hm")  # notebook order
# bus links: link var -> [(target var, field of the short-circuit bus)]
BUS_LINKS = {"link.hm_bus": (("hm.isc", "isc_ka"), ("hm.v", "volts")),
             "link.br_bus": (("br.w.fault", "total_ka"),),
             "link.lc_bus": (("lc.w.fault", "total_ka"),)}
TAB_TITLES = {"br": "tab_branch", "mo": "tab_motor", "xf": "tab_xfmr",
              "mv": "tab_mv", "tr": "tab_tray", "lc": "tab_load",
              "sc": "tab_sc", "hm": "tab_harm"}
OPTIONAL_NUM = {"br.ocpd", "mo.fla", "mo.flc", "lc.l.df", "lc.flen"}
LIVE_DELAY_MS = 350
AUTOSAVE_MS = 120000

_FRAC_RE = re.compile(r"^(?:(\d+)-)?(\d*\.?\d+)(?:/(\d+))?$")


def _num_value(s):
    """'1,500' -> 1500.0, '1-1/2' -> 1.5, '1/2' -> 0.5; ValueError if not
    a finite number."""
    t = str(s).strip().replace(",", "").replace(" ", "")
    try:
        x = float(t)
    except ValueError:
        m = _FRAC_RE.match(t)
        if not m or (m.group(1) and not m.group(3)):
            raise ValueError(s)
        whole, num, den = m.groups()
        x = float(num)
        if den:
            if float(den) == 0:
                raise ValueError(s)
            x /= float(den)
        x += float(whole) if whole else 0.0
    if not math.isfinite(x):
        raise ValueError(s)
    return x


def _f(s, field="value"):
    try:
        return _num_value(s)
    except ValueError:
        raise E.CalcError("err_input", field=field)


M_TO_FT = 3.28084
LENGTH_VARS = {"br.w.len", "mo.w.len", "xf.w.len", "lc.w.len", "xf.pri_len",
               "sc.e.length_ft", "lc.flen"}
_LEN_RE = re.compile(r"^(.*?)\s*(m|ft|')$", re.I)


def _len_value(s):
    """Length in feet: '100' or '100ft' -> 100, '30m' -> 98.4."""
    t = str(s).strip()
    m = _LEN_RE.match(t)
    if m and m.group(1):
        x = _num_value(m.group(1))
        return x * M_TO_FT if m.group(2).lower() == "m" else x
    return _num_value(t)


def _flen(s, field="length"):
    try:
        return _len_value(s)
    except ValueError:
        raise E.CalcError("err_input", field=field)


def _var_tabs(name):
    for prefix, tabs in VAR_TABS:
        if name.startswith(prefix):
            return tabs
    return ()


def _numeric_var(name):
    """Inputs whose text must be a number (blank allowed)."""
    if name in OPTIONAL_NUM:
        return True
    d = DEFAULTS.get(name)
    if not isinstance(d, str) or not d:
        return False
    try:
        _num_value(d)
        return True
    except ValueError:
        return False


def _config_dir():
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") \
        or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "NEC-Calculator")


class ScrollFrame(ttk.Frame):
    """Vertically scrollable area: put children in ``.body``.  The scroll
    bar appears only when the content is taller than the area."""

    def __init__(self, master, background=None):
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0,
                                background=background)
        self.vsb = ttk.Scrollbar(self, orient="vertical",
                                 command=self.canvas.yview)
        self.body = ttk.Frame(self.canvas, padding=6)
        self._win = self.canvas.create_window(0, 0, window=self.body,
                                              anchor="nw")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)

    def _on_body(self, _e=None):
        self.canvas.configure(scrollregion=(
            0, 0, self.body.winfo_reqwidth(), self.body.winfo_reqheight()))
        self._update_bar()

    def _on_canvas(self, e):
        self.canvas.itemconfigure(self._win, width=e.width)
        self._update_bar()

    def overflows(self):
        return self.body.winfo_reqheight() > self.canvas.winfo_height() + 1

    def _update_bar(self):
        need = self.overflows()
        if need and not self.vsb.winfo_ismapped():
            self.vsb.pack(side="right", fill="y", before=self.canvas)
        elif not need and self.vsb.winfo_ismapped():
            self.vsb.pack_forget()
            self.canvas.yview_moveto(0)

    def scroll(self, units):
        if self.overflows():
            self.canvas.yview_scroll(units, "units")


class OptCombo(ttk.Combobox):
    """Read-only combobox that shows translated labels but stores codes."""

    def __init__(self, master, var, codes, lang, labeler=None, width=22,
                 command=None):
        self.codes = [str(c) for c in codes]
        self.var = var
        labeler = labeler or (lambda c: opt(c, lang))
        super().__init__(master, values=[labeler(c) for c in self.codes],
                         state="readonly", width=width)
        if str(var.get()) in self.codes:
            self.current(self.codes.index(str(var.get())))
        self.command = command
        self.bind("<<ComboboxSelected>>", self._on_select)

    def _on_select(self, _e=None):
        self.var.set(self.codes[self.current()])
        if self.command:
            self.command()


class App:
    def __init__(self, root, session=False):
        """session=True: restore the last session at start, save it on close
        and every few minutes (the desktop program); tests leave it off."""
        self.root = root
        self.v = {}
        for k, d in DEFAULTS.items():
            self.v[k] = tk.BooleanVar(value=d) if isinstance(d, bool) \
                else tk.StringVar(value=d)
        self.project_path = None
        self.modified = False
        self.stale = set()        # tabs whose inputs are invalid
        self._suspend = 0         # >0: var changes do not trigger work
        self._pending = set()
        self._after_id = None
        self._auto = False        # True while a live recalculation runs
        self._entries = {}        # numeric var -> [(widget, ttk style)]
        self.heads = {}           # tab key -> (headline label, state label)
        self._updated = {}        # tab key -> time of the last good result
        self._tr_mode = "tray"
        self._lc_mode = "feeder"
        for k in self.v:
            self.v[k].trace_add("write", lambda *_a, k=k: self._on_var(k))
        self.panels = [L.Panel("LP-1", "208Y/120", loads=[
            L.Load(**vars(x)) for x in PANEL_EXAMPLE])]
        self.cur_panel = 0
        self.panel_cb = None
        self.v["lc.name"].trace_add("write", self._panel_renamed)
        self.tray_cables = [TR.TrayCable(**vars(x)) for x in TRAY_EXAMPLE]
        self.sc_segs = [SC.SCSegment(**vars(x)) for x in SC_EXAMPLE]
        self.harm_drives = [HM.HarmDrive(**vars(x)) for x in HARM_EXAMPLE]
        self.results = {}       # tab key -> (title key, Result | callable)
        self.inputs = {}        # tab key -> [(label key, value)]
        self.texts = {}         # tab key -> Text widget
        self._method_frames = {}  # wiring prefix -> (cable, busway) frames
        self._lst_tv = {}         # list editor key -> Treeview
        self.current_tab = 0
        self._setup_style()
        self.build()
        self._bind_keys()
        root.bind("<Destroy>", self._on_destroy, add="+")
        restored = session and self.restore_session()
        if not restored:
            self.recalc_all()
        if session:
            root.protocol("WM_DELETE_WINDOW", self.on_close)
            self._autosave_id = root.after(AUTOSAVE_MS, self._autosave_tick)

    # ------------------------------------------------------------------
    @property
    def lang(self):
        return self.v["lang"].get()

    @property
    def edition(self):
        return self.v["edition"].get()

    def t(self, key, **kw):
        return tr(key, self.lang, **kw)

    def _setup_style(self):
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        families = set(tkfont.families(self.root))
        for fam in ("Microsoft JhengHei UI", "Microsoft JhengHei",
                    "PingFang TC", "Noto Sans CJK TC", "WenQuanYi Zen Hei"):
            if fam in families:
                for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont",
                             "TkHeadingFont"):
                    tkfont.nametofont(name).configure(family=fam, size=10)
                break
        mono = "Consolas" if "Consolas" in families else (
            "WenQuanYi Zen Hei Mono" if "WenQuanYi Zen Hei Mono" in families
            else "TkFixedFont")
        self.mono = (mono, 10)
        style.configure("Treeview", rowheight=22)
        style.configure("Accent.TButton", foreground="white",
                        background="#1f6feb")
        style.map("Accent.TButton", background=[("active", "#1158c7")])
        style.configure("Bad.TEntry", fieldbackground="#ffe1e1")
        style.configure("Bad.TCombobox", fieldbackground="#ffe1e1")

    # ------------------------------------------------------------------
    def build(self):
        self._suspend += 1
        try:
            self._build()
        finally:
            self._suspend -= 1
        for name in self._entries:
            self._validate(name)
        self._link_widgets()
        self._title()

    def _build(self):
        for w in self.root.winfo_children():
            w.destroy()
        self.texts = {}
        self.heads = {}
        self._entries = {}
        self._widgets = {}
        self._bus_combos = []

        bar = ttk.Frame(self.root, padding=(8, 6))
        bar.pack(fill="x")
        ttk.Label(bar, text=self.t("language")).pack(side="left")
        OptCombo(bar, self.v["lang"], ("en", "zh"), self.lang,
                 labeler=lambda c: {"en": "English", "zh": "中文"}[c],
                 width=9, command=self.on_lang).pack(side="left", padx=4)
        ttk.Label(bar, text=self.t("edition")).pack(side="left", padx=(12, 0))
        OptCombo(bar, self.v["edition"], EDITIONS, self.lang,
                 labeler=lambda c: f"NFPA 70 - {c}", width=14,
                 command=self.on_edition).pack(side="left", padx=4)
        for k, cmd in (("export_html", self.export_html),
                       ("save_as", lambda: self.save_project(save_as=True)),
                       ("save", self.save_project),
                       ("open", self.open_project),
                       ("new_project", self.new_project)):
            ttk.Button(bar, text=self.t(k), command=cmd).pack(side="right",
                                                              padx=2)

        ttk.Label(self.root, text=self.t("disclaimer"), foreground="#57606a",
                  wraplength=1200, padding=(8, 0, 8, 6)).pack(side="bottom",
                                                              fill="x")
        sbar = ttk.Frame(self.root, padding=(8, 0, 8, 2))
        sbar.pack(side="bottom", fill="x")
        self.status_lbl = ttk.Label(sbar, text=self.t("live_note"),
                                    foreground="#57606a")
        self.status_lbl.pack(side="left")
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=6, pady=(0, 4))
        tabs = [("tab_branch", self.tab_branch), ("tab_motor", self.tab_motor),
                ("tab_xfmr", self.tab_xfmr), ("tab_mv", self.tab_mv),
                ("tab_tray", self.tab_tray), ("tab_load", self.tab_load),
                ("tab_sc", self.tab_sc), ("tab_harm", self.tab_harm),
                ("tab_ref", self.tab_ref)]
        self._panes = []
        bg = ttk.Style(self.root).lookup("TFrame", "background") or None
        for key, fn in tabs:
            if key == "tab_ref":
                f = ttk.Frame(self.nb, padding=6)
                self.nb.add(f, text=self.t(key))
                fn(f)
                self._panes.append(None)
                continue
            # inputs scroll on small screens; the results always stay in
            # view below them, and the divider can be dragged
            pw = ttk.PanedWindow(self.nb, orient="vertical")
            sf = ScrollFrame(pw, background=bg)
            res = ttk.Frame(pw, padding=(6, 0, 6, 4))
            pw.add(sf, weight=1)
            pw.add(res, weight=1)
            self.nb.add(pw, text=self.t(key))
            self._res_parent = res
            try:
                fn(sf.body)
            finally:
                self._res_parent = None
            pw.manual = False
            pw.bind("<ButtonRelease-1>", lambda _e, pw=pw: setattr(
                pw, "manual", True))
            # refit when the pane is shown or resized, or the inputs change
            # height (e.g. cable <-> busway fields)
            for w, ev in ((pw, "<Configure>"), (pw, "<Map>"),
                          (sf.body, "<Configure>")):
                w.bind(ev, lambda _e: self._fit_later(), add="+")
            self._panes.append((pw, sf))
        self.nb.select(min(self.current_tab, len(tabs) - 1))
        self.nb.bind("<<NotebookTabChanged>>", self._tab_changed)
        self._fit_later()
        for key in list(self.results):
            self.render(key)
        for key in list(self.results):
            if key in self.stale:
                self._set_state(key, self.t("input_error_tag"))
            elif key in self._updated:
                self._set_state(key)

    def _tab_changed(self, _e=None):
        try:
            self.current_tab = self.nb.index(self.nb.select())
        except tk.TclError:
            return
        self._fit_later()

    RESULTS_MIN_PX = 230

    def _fit_later(self):
        old = getattr(self, "_fit_id", None)
        if old:
            try:
                self.root.after_cancel(old)
            except tk.TclError:
                pass
        self._fit_id = self.root.after_idle(self._fit_now)

    def _fit_now(self):
        self._fit_id = None
        self._fit_pane(self.current_tab)

    def _on_destroy(self, e):
        """Cancel pending callbacks when the window goes away."""
        if e.widget is not self.root:
            return
        for attr in ("_fit_id", "_after_id", "_autosave_id"):
            aid = getattr(self, attr, None)
            if aid:
                try:
                    self.root.after_cancel(aid)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _fit_pane(self, i):
        """Give the inputs their natural height, but never push the
        results below RESULTS_MIN_PX (the inputs scroll instead)."""
        panes = getattr(self, "_panes", [])
        if i >= len(panes) or panes[i] is None:
            return
        pw, sf = panes[i]
        try:
            if pw.manual or not pw.winfo_ismapped():
                return
            total = pw.winfo_height()
            if total < 100:
                return
            need = sf.body.winfo_reqheight() + 2
            pos = max(min(need, total - self.RESULTS_MIN_PX),
                      min(160, total // 2))
            if abs(pw.sashpos(0) - pos) > 1:
                pw.sashpos(0, pos)
        except tk.TclError:
            pass

    def _wheel(self, e):
        """Mouse wheel scrolls the input area under the pointer; it never
        changes a drop-down's value."""
        w = e.widget
        if not isinstance(w, tk.Misc):
            return None
        cls = w.winfo_class()
        if cls in ("Text", "Treeview", "Listbox"):
            return None
        if e.num == 4:
            units = -1
        elif e.num == 5:
            units = 1
        else:
            d = e.delta or 0
            units = -int(d / 120) if abs(d) >= 120 else (-1 if d > 0 else 1)
        path = str(w)
        for pane in getattr(self, "_panes", []):
            if pane and (path.startswith(str(pane[1].body)) or
                         path == str(pane[1].canvas)):
                pane[1].scroll(units)
                break
        return "break" if cls == "TCombobox" else None

    def on_lang(self):
        self.build()

    def on_edition(self):
        # re-run calculations so code references follow the edition
        self.recalc_all()

    # ------------------------------------------------------------------
    # live recalculation: every input change re-runs its tab
    # ------------------------------------------------------------------
    def _on_var(self, name):
        if name in self._entries:
            self._validate(name)
        if self._suspend:
            return
        if name.startswith("link."):
            self._set_modified(True)
            self.apply_links()
            return
        tabs = _var_tabs(name)
        if tabs or name == "edition":
            self._set_modified(True)
        if tabs:
            self.schedule(*tabs)

    # ---- system links -------------------------------------------------
    def _sc_buses(self):
        item = self.results.get("sc")
        if not item or callable(item[1]) or "sc" in self.stale:
            return {}
        return {b["name"]: b for b in item[1].summary.get("buses", [])}

    def _linked_vars(self):
        """Inputs currently driven by another tab (shown read-only)."""
        g = lambda k: self.v[k].get()
        out = set()
        if g("link.mv_src"):
            out.add("mv.kv")
            try:
                if _num_value(g("sc.fault") or 0) > 0:
                    out.add("mv.fault")
            except ValueError:
                pass
        if g("link.xf_src"):
            out.update(("xf.pri_v", "xf.pri_fault"))
        names = {x.name for x in self.sc_segs}
        for link, targets in BUS_LINKS.items():
            if g(link) and g(link) in names:
                out.update(t for t, _ in targets)
        return out

    def _link_widgets(self):
        none = self.t("link_none")
        for cb, name in getattr(self, "_bus_combos", []):
            try:
                cb.set(self.v[name].get() or none)
            except tk.TclError:
                pass
        linked = self._linked_vars()
        for name, widgets in getattr(self, "_widgets", {}).items():
            for w in widgets:
                try:
                    w.configure(state="disabled" if name in linked
                                else "normal")
                except tk.TclError:
                    pass

    def apply_links(self):
        """Copy linked values from their source tab; a changed value then
        recalculates its own tab, so one change updates the whole chain."""
        g = lambda k: self.v[k].get()
        sets = {}
        if g("link.mv_src") or g("link.xf_src"):
            try:
                kv = _num_value(g("sc.kv"))
                fault = _num_value(g("sc.fault") or 0)
            except ValueError:
                kv = None
            if kv is not None:
                if g("link.mv_src"):
                    sets["mv.kv"] = f"{kv:g}"
                    if fault > 0:
                        sets["mv.fault"] = f"{fault:g}"
                if g("link.xf_src"):
                    sets["xf.pri_v"] = f"{kv * 1000:g}"
                    sets["xf.pri_fault"] = f"{fault:g}"
        buses = self._sc_buses()
        for link, targets in BUS_LINKS.items():
            bus = buses.get(g(link))
            if bus:
                for var, field in targets:
                    sets[var] = f"{round(bus[field], 2):g}"
        for k, v in sets.items():
            if self.v[k].get() != v:
                self.v[k].set(v)
        if g("link.sc_xf"):
            self._link_sc_xfmr()
        self._link_widgets()

    def _link_sc_xfmr(self):
        """First transformer of the short-circuit path = Transformer tab."""
        g = lambda k: self.v["xf." + k].get()
        try:
            kva, z = _num_value(g("kva")), _num_value(g("z"))
            sec_v = _num_value(g("sec_v"))
        except ValueError:
            return
        seg = next((x for x in self.sc_segs if x.kind == "xfmr"), None)
        if seg is None:
            seg = SC.SCSegment("XFMR", "xfmr", kva=kva, z_pct=z, sec_v=sec_v)
            self.sc_segs.insert(0, seg)
        elif (seg.kva, seg.z_pct, seg.sec_v) == (kva, z, sec_v):
            return
        seg.kva, seg.z_pct, seg.sec_v = kva, z, sec_v
        if "sc" in self._lst_tv:
            try:
                self._lst_refresh("sc")
            except tk.TclError:
                pass
        self.schedule("sc")

    def schedule(self, *keys):
        """Recalculate these tabs shortly (changes are coalesced)."""
        self._pending.update(keys)
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
        self._after_id = self.root.after(LIVE_DELAY_MS, self.flush)

    def _recalcs(self):
        return {"br": self.calc_branch, "mo": self.calc_motor,
                "mv": self.calc_mv, "xf": self.calc_xfmr,
                "tr": self._recalc_tr, "lc": self._recalc_lc,
                "sc": self.calc_sc, "hm": self.calc_harm}

    def flush(self):
        """Run the pending recalculations now."""
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        keys, self._pending = self._pending, set()
        if "tr_form" in keys and self._tr_mode == "capacity":
            keys.add("tr")
        if "xf" in keys and self.v["link.sc_xf"].get():
            keys.add("sc")
        fns = self._recalcs()
        self._auto = True
        try:
            for key in ("br", "mo", "mv", "xf", "tr", "lc", "sc", "hm"):
                if key in keys:
                    fns[key]()
        finally:
            self._auto = False
        self.apply_links()

    def recalc_all(self):
        self._pending.update(TAB_KEYS)
        self.flush()

    def recalc_current(self):
        if self.current_tab < len(TAB_KEYS):
            self._recalcs()[TAB_KEYS[self.current_tab]]()

    def _recalc_tr(self):
        if self._tr_mode == "capacity":
            self.calc_capacity()
        else:
            self.calc_tray()

    # ------------------------------------------------------------------
    # status bar, title, project files, session
    # ------------------------------------------------------------------
    def status(self, msg, error=False):
        lbl = getattr(self, "status_lbl", None)
        if lbl is not None and lbl.winfo_exists():
            now = datetime.datetime.now().strftime("%H:%M")
            lbl.configure(text=f"{now}  {msg}",
                          foreground="#cf222e" if error else "#1a7f37")

    def _title(self):
        name = os.path.basename(self.project_path) if self.project_path \
            else self.t("untitled")
        self.root.title(f"{'*' if self.modified else ''}{name} — "
                        f"{self.t('app_title')}")

    def _set_modified(self, flag=True):
        if self.modified != flag:
            self.modified = flag
            self._title()

    def _bind_keys(self):
        mod = "Command" if self.root.tk.call("tk", "windowingsystem") == \
            "aqua" else "Control"
        for key, fn in (("n", self.new_project), ("o", self.open_project),
                        ("s", self.save_project), ("e", self.export_html)):
            self.root.bind_all(f"<{mod}-{key}>",
                               lambda _e, fn=fn: (fn(), "break")[1])
        self.root.bind_all(f"<{mod}-S>", lambda _e: (
            self.save_project(save_as=True), "break")[1])
        self.root.bind_all("<F5>", lambda _e: self.recalc_current())
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind_all(seq, self._wheel)
            self.root.bind_class("TCombobox", seq, self._wheel)

    def _confirm_discard(self):
        """True when it is fine to replace the current project."""
        if not self.modified:
            return True
        name = os.path.basename(self.project_path) if self.project_path \
            else self.t("untitled")
        ans = messagebox.askyesnocancel(self.t("save"),
                                        self.t("confirm_save", name=name))
        if ans is None:
            return False
        return self.save_project() if ans else True

    def new_project(self):
        if not self._confirm_discard():
            return
        self._suspend += 1
        try:
            keep = {"lang": self.lang, "edition": self.edition}
            for k, d in DEFAULTS.items():
                self.v[k].set(keep.get(k, d))
        finally:
            self._suspend -= 1
        self.panels = [L.Panel("LP-1", "208Y/120", loads=[
            L.Load(**vars(x)) for x in PANEL_EXAMPLE])]
        self.cur_panel = 0
        self.tray_cables = [TR.TrayCable(**vars(x)) for x in TRAY_EXAMPLE]
        self.sc_segs = [SC.SCSegment(**vars(x)) for x in SC_EXAMPLE]
        self.harm_drives = [HM.HarmDrive(**vars(x)) for x in HARM_EXAMPLE]
        self._tr_mode, self._lc_mode = "tray", "feeder"
        self.results.clear()
        self.inputs.clear()
        self.stale.clear()
        self.project_path = None
        self.modified = False
        self.build()
        self.recalc_all()
        self.status(self.t("new_project"))

    def _session_path(self):
        return os.path.join(_config_dir(), "session.json")

    def save_session(self):
        """Keep the whole working state so closing never loses work."""
        try:
            d = {"format": "necalc-session", "version": 1,
                 "project": self.project_dict(), "path": self.project_path,
                 "modified": self.modified, "tab": self.current_tab,
                 "tr_mode": self._tr_mode, "lc_mode": self._lc_mode}
            path = self._session_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(d, fh, ensure_ascii=False)
            os.replace(tmp, path)
            return True
        except (OSError, TypeError, ValueError):
            return False

    def restore_session(self):
        try:
            with open(self._session_path(), encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return False
        if not isinstance(d, dict) or d.get("format") != "necalc-session":
            return False
        self._tr_mode = d.get("tr_mode", "tray")
        self._lc_mode = d.get("lc_mode", "feeder")
        self.current_tab = int(d.get("tab", 0) or 0)
        try:
            self.load_project_dict(d["project"])
        except (KeyError, TypeError, ValueError):
            return False
        self.project_path = d.get("path")
        self.modified = bool(d.get("modified"))
        self._title()
        self.status(self.t("session_restored"))
        return True

    def _autosave_tick(self):
        if self.modified:
            self.save_session()
        self._autosave_id = self.root.after(AUTOSAVE_MS, self._autosave_tick)

    def on_close(self):
        self.save_session()
        self.root.destroy()

    # ------------------------------------------------------------------
    # small widget helpers
    # ------------------------------------------------------------------
    def _row(self, parent, r, key, widget_fn, col=0):
        ttk.Label(parent, text=self.t(key)).grid(row=r, column=col,
                                                 sticky="w", padx=4, pady=2)
        w = widget_fn(parent)
        w.grid(row=r, column=col + 1, sticky="we", padx=4, pady=2)
        return w

    def entry(self, name, width=24):
        def make(p):
            w = ttk.Entry(p, textvariable=self.v[name], width=width)
            self._register(name, w, "TEntry")
            return w
        return make

    def combo(self, name, codes, labeler=None, command=None, width=22):
        return lambda p: OptCombo(p, self.v[name], codes, self.lang,
                                  labeler=labeler, width=width,
                                  command=command)

    def editable(self, name, values, width=22):
        def make(p):
            w = ttk.Combobox(p, textvariable=self.v[name],
                             values=list(values), width=width)
            self._register(name, w, "TCombobox")
            return w
        return make

    def _register(self, name, widget, style):
        self._widgets.setdefault(name, []).append(widget)
        if _numeric_var(name):
            self._entries.setdefault(name, []).append((widget, style))

    def bus_combo(self, name, width=14):
        """Drop-down of the short-circuit tab's buses; first item = not
        linked.  Stores the bus name ("" = not linked) in var ``name``."""
        def make(p):
            none = self.t("link_none")
            cb = ttk.Combobox(p, state="readonly", width=width)

            def names():
                return [x.name for x in self.sc_segs]

            def fill():
                cb.configure(values=[none] + names())
            fill()
            cur = self.v[name].get()
            cb.set(cur if cur else none)
            cb.configure(postcommand=fill)

            def pick(_e=None):
                i = cb.current()
                self.v[name].set("" if i <= 0 else names()[i - 1])
            cb.bind("<<ComboboxSelected>>", pick)
            self._bus_combos.append((cb, name))
            return cb
        return make

    def _validate(self, name):
        """Red field background while the text is not a number."""
        raw = str(self.v[name].get()).strip()
        bad = False
        if raw:
            try:
                (_len_value if name in LENGTH_VARS else _num_value)(raw)
            except ValueError:
                bad = True
        for w, style in self._entries.get(name, ()):
            try:
                w.configure(style=("Bad." + style) if bad else style)
            except tk.TclError:
                pass
        return not bad

    def check(self, name, text_key=""):
        return lambda p: ttk.Checkbutton(p, variable=self.v[name],
                                         text=self.t(text_key)
                                         if text_key else "")

    def group(self, parent, key, col, row=0, rowspan=1):
        g = ttk.LabelFrame(parent, text=self.t(key), padding=6)
        g.grid(row=row, column=col, rowspan=rowspan, sticky="nsew", padx=4,
               pady=4)
        return g

    def results_area(self, parent, key, row=1, colspan=3):
        host = getattr(self, "_res_parent", None)
        if host is not None:          # results pane of a tab
            frm = ttk.LabelFrame(host, text=self.t("results"), padding=4)
            frm.pack(fill="both", expand=True)
        else:
            frm = ttk.LabelFrame(parent, text=self.t("results"), padding=4)
            frm.grid(row=row, column=0, columnspan=colspan, sticky="nsew",
                     padx=4, pady=4)
            parent.rowconfigure(row, weight=1)
        for c in range(colspan):
            parent.columnconfigure(c, weight=1)
        if key != "ref":
            hb = ttk.Frame(frm)
            hb.pack(fill="x", pady=(0, 3))
            ttk.Button(hb, text=self.t("copy"), width=8,
                       command=lambda: self.copy_results(key)).pack(
                side="right")
            state = ttk.Label(hb, text="", foreground="#57606a")
            state.pack(side="right", padx=6)
            head = ttk.Label(hb, text="", font=(tkfont.nametofont(
                "TkDefaultFont").cget("family"), 11, "bold"),
                anchor="w", justify="left")
            head.pack(side="left", fill="x", expand=True)
            hb.bind("<Configure>", lambda e, h=head: h.configure(
                wraplength=max(e.width - 260, 200)))
            self.heads[key] = (head, state)
        body = ttk.Frame(frm)
        body.pack(fill="both", expand=True)
        txt = tk.Text(body, wrap="word", font=self.mono, height=8,
                      background="#fbfcfd", relief="flat")
        sb = ttk.Scrollbar(body, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        txt.tag_configure("ng", foreground="#cf222e")
        txt.tag_configure("warn", foreground="#9a6700")
        txt.tag_configure("head", font=(self.mono[0], 11, "bold"),
                          foreground="#0b4f9c")
        txt.configure(state="disabled")     # read-only; select + copy work
        self.texts[key] = txt
        return txt

    def wiring_group(self, parent, prefix, col, show_voltage=True,
                     show_pf=True, row=0, allow_busway=True,
                     method_label="method"):
        g = self.group(parent, "grp_wiring", col, row=row)
        p = prefix + ".w."
        r = 0
        if show_voltage:
            self._row(g, r, "voltage", self.editable(
                p + "voltage", ("120", "208", "240", "277", "480", "600"),
                width=10))
            r += 1
            self._row(g, r, "wiring", self.combo(p + "wiring", WIRING_CODES,
                                                 width=16))
            r += 1
        if allow_busway:
            self._row(g, r, method_label, self.combo(
                p + "method", ("cable", "busway"), width=16,
                command=lambda: self._show_method(prefix))); r += 1
        self._row(g, r, "material", self.combo(p + "mat", ("cu", "al"),
                                               width=16)); r += 1
        # cable-only and busway-only fields share the same grid cell
        cab = ttk.Frame(g)
        bus = ttk.Frame(g)
        for fr in (cab, bus):
            fr.grid(row=r, column=0, columnspan=2, sticky="we")
            fr.columnconfigure(1, weight=1)
        q = 0
        self._row(cab, q, "insulation", self.combo(p + "ins", ("THHN", "XHHW"),
                                                   width=16)); q += 1
        self._row(cab, q, "term_temp", self.combo(
            p + "term", ("60", "75", "90"), labeler=lambda c: c + " °C",
            width=16)); q += 1
        self._row(cab, q, "conduit_type", self.combo(p + "conduit", CONDUITS,
                                                     width=16)); q += 1
        self._row(cab, q, "min_size", self.combo(
            p + "min", ("14", "12", "10"), labeler=T.size_label, width=16))
        q = 0
        self._row(bus, q, "bw_type", self.combo(
            p + "bw_type", ("bw_feeder", "bw_plugin"), width=16)); q += 1
        self._row(bus, q, "bw_neutral", self.combo(
            p + "bw_neutral", ("n100", "harm_x", "harm_y"), width=16)); q += 1
        self._row(bus, q, "bw_ground", self.combo(
            p + "bw_ground", ("g_int50", "g_int50cu", "g_housing"),
            width=16)); q += 1
        self._row(bus, q, "bw_bracing", self.combo(
            p + "bw_bracing", ("auto", "std", "high"), width=16)); q += 1
        self._row(bus, q, "bw_rating", self.editable(
            p + "bw_rating", ["0"] + [str(x) for x in sorted(
                T.ILINE_IMPEDANCE["cu"])], width=10)); q += 1
        g2 = self.group(parent, "grp_conditions", col + 1, row=row)
        r = 0
        self._row(g2, r, "length", self.entry(p + "len", 10)); r += 1
        if show_pf:
            self._row(g2, r, "pf", self.entry(p + "pf", 10)); r += 1
        self._row(g2, r, "vd_limit", self.entry(p + "vd", 10)); r += 1
        self._row(g2, r, "ambient", self.entry(p + "amb", 10)); r += 1
        cab2 = ttk.Frame(g2)
        bus2 = ttk.Frame(g2)
        for fr in (cab2, bus2):
            fr.grid(row=r, column=0, columnspan=2, sticky="we")
            fr.columnconfigure(1, weight=1)
        q = 0
        self._row(cab2, q, "extra_ccc", self.entry(p + "extra", 10)); q += 1
        self._row(cab2, q, "sets", self.entry(p + "sets", 10)); q += 1
        self._row(cab2, q, "max_size", self.combo(
            p + "max", ("250", "350", "500", "600", "750"),
            labeler=T.size_label, width=12)); q += 1
        ttk.Checkbutton(cab2, variable=self.v[p + "nccc"],
                        text=self.t("neutral_ccc")).grid(
            row=q, column=0, columnspan=2, sticky="w", padx=4)
        q = 0
        self._row(bus2, q, "bw_load", self.combo(
            p + "bw_load", ("concentrated", "distributed"), width=16)); q += 1
        self._row(bus2, q, "bw_fault", self.entry(p + "fault", 10)); q += 1
        if prefix in ("br", "lc"):
            self._row(bus2, q, "link_bus", self.bus_combo(
                f"link.{prefix}_bus", width=10)); q += 1
        self._row(bus2, q, "bw_runs", self.entry(p + "bw_runs", 10)); q += 1
        self._row(bus2, q, "bw_r", self.entry(p + "bw_r", 10)); q += 1
        self._row(bus2, q, "bw_x", self.entry(p + "bw_x", 10)); q += 1
        self._row(bus2, q, "bw_sccr", self.entry(p + "bw_sccr", 10)); q += 1
        self._method_frames[prefix] = (cab, cab2, bus, bus2)
        if not allow_busway:
            self.v[p + "method"].set("cable")
        self._show_method(prefix)
        return g, g2

    def _show_method(self, prefix):
        cab, cab2, bus, bus2 = self._method_frames[prefix]
        busway = self.v[prefix + ".w.method"].get() == "busway"
        for fr in (cab, cab2):
            fr.grid_remove() if busway else fr.grid()
        for fr in (bus, bus2):
            fr.grid() if busway else fr.grid_remove()

    def wiring_input(self, prefix):
        p = prefix + ".w."
        g = lambda k: self.v[p + k].get()
        return E.WiringInput(
            voltage=_f(g("voltage"), self.t("voltage")),
            wiring=g("wiring"), material=g("mat"), insulation=g("ins"),
            term_temp=int(g("term")), ambient_c=_f(g("amb"),
                                                   self.t("ambient")),
            extra_ccc=int(_f(g("extra"), self.t("extra_ccc"))),
            neutral_ccc=bool(g("nccc")),
            sets=int(_f(g("sets"), self.t("sets"))), max_size=g("max"),
            length_ft=_flen(g("len"), self.t("length")),
            pf=_f(g("pf"), self.t("pf")),
            vd_limit_pct=_f(g("vd"), self.t("vd_limit")),
            conduit_type=g("conduit"), min_size=g("min"),
            edition=self.edition, method=g("method"),
            bw_type=g("bw_type"), bw_neutral=g("bw_neutral"),
            bw_ground=g("bw_ground"), bw_load=g("bw_load"),
            bw_bracing=g("bw_bracing"),
            bw_runs=int(_f(g("bw_runs") or 0, self.t("bw_runs"))),
            bw_rating=_f(g("bw_rating") or 0, self.t("bw_rating")),
            bw_r=_f(g("bw_r") or 0, self.t("bw_r")),
            bw_x=_f(g("bw_x") or 0, self.t("bw_x")),
            bw_sccr=_f(g("bw_sccr") or 0, self.t("bw_sccr")),
            fault_ka=_f(g("fault") or 0, self.t("bw_fault")))

    def calc_button(self, parent, cmd, row, col=0, text_key="calculate"):
        b = ttk.Button(parent, text=self.t(text_key), command=cmd,
                       style="Accent.TButton")
        b.grid(row=row, column=col, columnspan=2, sticky="we", padx=4,
               pady=(8, 2))
        return b

    # ------------------------------------------------------------------
    # result rendering
    # ------------------------------------------------------------------
    def _run(self, key, fn):
        try:
            fn()
        except E.CalcError as e:
            self._calc_failed(key, tr(e.key, self.lang, **e.params))
            return False
        except (ValueError, KeyError, ZeroDivisionError) as e:
            self._calc_failed(key, f"{self.t('error')}: {e}")
            return False
        self.stale.discard(key)
        self._updated[key] = datetime.datetime.now().strftime("%H:%M:%S")
        self._set_state(key)
        return True

    def _calc_failed(self, key, msg):
        """A live update keeps the last valid result on screen (marked as
        not matching the inputs); an explicit Calculate shows the error."""
        if self._auto and key in self.results:
            self.stale.add(key)
            self._set_state(key, msg)
            return
        self.stale.add(key)
        self._show_error(key, msg)

    def _show_error(self, key, msg):
        txt = self.texts.get(key)
        self.results.pop(key, None)
        if txt:
            txt.configure(state="normal")
            txt.delete("1.0", "end")
            txt.insert("end", f"{self.t('error')}: {msg}", "ng")
            txt.configure(state="disabled")
        self._set_headline(key, None)
        self._set_state(key, msg)

    def _set_state(self, key, error=None):
        if key not in self.heads:
            return
        head, state = self.heads[key]
        if error:
            msg = self.t("stale_note", msg=error) if key in self.results \
                else error
            state.configure(text="", foreground="#cf222e")
            head.configure(text="✗ " + msg, foreground="#cf222e")
            return
        now = self._updated.get(key) or \
            datetime.datetime.now().strftime("%H:%M:%S")
        state.configure(text=self.t("auto_updated", time=now),
                        foreground="#57606a")

    def _set_headline(self, key, head):
        if key not in self.heads:
            return
        lbl = self.heads[key][0]
        if not head:
            lbl.configure(text="")
            return
        text, status = head[0], head[1]
        n = head[2] if len(head) > 2 else 0
        badge, color = {
            "ok": ("✓ " + self.t("ok"), "#1a7f37"),
            "warn": ("⚠ " + self.t("ok") + " (" + self.t("hl_warn", n=n)
                     + ")" if n else "⚠ " + self.t("ok"), "#9a6700"),
            "ng": ("✗ " + self.t("ng"), "#cf222e")}.get(status,
                                                         ("", "#0b4f9c"))
        lbl.configure(text=(badge + "   " if badge else "") + text,
                      foreground=color)

    def render(self, key):
        txt = self.texts.get(key)
        item = self.results.get(key)
        if not txt or not item:
            return
        title_key, res = item
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        try:
            if callable(res):
                res(txt)
                head = getattr(res, "headline", None)
                self._set_headline(key, head() if callable(head) else head)
                return
            self._render_result(txt, res)
            for name, child in res.children.items():
                txt.insert("end", "\n" + self.t(R.CHILD_TITLES.get(name,
                                                                    name))
                           + "\n", "head")
                self._render_result(txt, child)
            self._set_headline(key, R.headline(res, self.lang))
        finally:
            txt.configure(state="disabled")

    def copy_results(self, key):
        txt = self.texts.get(key)
        if not txt:
            return
        head = self.heads.get(key, (None,))[0]
        text = (head.cget("text") + "\n\n" if head is not None and
                head.cget("text") else "") + txt.get("1.0", "end").rstrip()
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.status(self.t("copied_results"))

    def _render_result(self, txt, res):
        rows = R.summary_rows(res, self.lang)
        if rows:
            txt.insert("end", f"[{self.t('summary')}]\n", "head")
            w = max(R.dwidth(a) for a, _ in rows) + 2
            for a, b in rows:
                txt.insert("end", f"  {R.dpad(a, w)}{b}\n")
        txt.insert("end", f"[{self.t('steps')}]\n", "head")
        for i, (s, ref, status) in enumerate(R.step_rows(res, self.lang), 1):
            tag = "ng" if status == self.t("ng") else ""
            line = f" {i:2d}. {s}"
            if status:
                line += f"  [{status}]"
            if ref:
                line += f"   — {ref}"
            txt.insert("end", line + "\n", tag)
        warns = R.warning_rows(res, self.lang)
        if warns:
            txt.insert("end", f"[{self.t('warnings')}]\n", "head")
            for w in warns:
                txt.insert("end", f"  ! {w}\n", "warn")

    # ------------------------------------------------------------------
    # Tab: branch circuit / feeder
    # ------------------------------------------------------------------
    def tab_branch(self, f):
        g = self.group(f, "grp_load", 0)
        r = 0
        self._row(g, r, "circuit_kind", self.combo("br.kind",
                                                   ("branch", "feeder"))); r += 1
        self._row(g, r, "load_type", self.combo(
            "br.type", LOAD_TYPES, command=self._branch_type)); r += 1
        self._row(g, r, "load_input", self.entry("br.value")); r += 1
        self._row(g, r, "load_unit", self.combo(
            "br.unit", ("VA", "kVA", "W", "kW", "A"), labeler=str)); r += 1
        self._row(g, r, "pf", self.entry("br.pf")); r += 1
        self._row(g, r, "cont_pct", self.entry("br.cont")); r += 1
        self._row(g, r, "ocpd_given", self.entry("br.ocpd")); r += 1
        self._row(g, r, "largest_motor_va", self.entry("br.motor_va")); r += 1
        self.wiring_group(f, "br", 1)
        self.results_area(f, "br")

    def _branch_type(self):
        self.v["br.cont"].set(str(CONT_DEFAULT.get(self.v["br.type"].get(),
                                                   0)))

    def calc_branch(self):
        def run():
            w = self.wiring_input("br")
            val = _f(self.v["br.value"].get(), self.t("load_input"))
            pf = _f(self.v["br.pf"].get(), self.t("pf"))
            w.pf = pf
            unit = self.v["br.unit"].get()
            phases = E.WIRING[w.wiring][0]
            amps = None
            if unit == "VA":
                va = val
            elif unit == "kVA":
                va = val * 1000
            elif unit == "W":
                va = val / pf
            elif unit == "kW":
                va = val * 1000 / pf
            else:
                amps = val
                va = val * w.voltage * (math.sqrt(3) if phases == 3 else 1)
            cont = _f(self.v["br.cont"].get(), self.t("cont_pct")) / 100.0
            ocpd_s = self.v["br.ocpd"].get().strip()
            ocpd = int(_f(ocpd_s, self.t("ocpd_given"))) if ocpd_s else None
            res = E.design_general(
                va, w, continuous_va=va * cont, ocpd=ocpd,
                kind=self.v["br.kind"].get(),
                largest_motor_va=_f(self.v["br.motor_va"].get() or 0),
                load_amps=amps)
            self.results["br"] = ("tab_branch", res)
            self.inputs["br"] = [
                ("circuit_kind", "opt_" + self.v["br.kind"].get()),
                ("load_type", "opt_" + self.v["br.type"].get()),
                ("load_input", f"{val:g} {unit}"), ("pf", f"{pf:g}"),
                ("cont_pct", self.v["br.cont"].get())] + \
                self._wiring_inputs("br")
            self.render("br")
        self._run("br", run)

    def _wiring_inputs(self, prefix):
        p = prefix + ".w."
        g = lambda k: self.v[p + k].get()
        return [("voltage", g("voltage")), ("wiring", "opt_" + g("wiring")),
                ("method", "opt_" + g("method")),
                ("material", "opt_" + g("mat")),
                ("insulation", "opt_" + g("ins")),
                ("term_temp", g("term")), ("conduit_type", g("conduit")),
                ("length", g("len")), ("vd_limit", g("vd")),
                ("ambient", g("amb"))]

    # ------------------------------------------------------------------
    # Tab: motor
    # ------------------------------------------------------------------
    def tab_motor(self, f):
        g = self.group(f, "grp_load", 0)
        r = 0
        self._row(g, r, "hp", self.combo("mo.hp", T.MOTOR_HP,
                                         labeler=lambda c: c + " HP"))
        r += 1
        self._row(g, r, "device", self.combo(
            "mo.device", ("itcb", "td_fuse", "ntd_fuse", "inst_cb"),
            width=28)); r += 1
        self._row(g, r, "nameplate_fla", self.entry("mo.fla")); r += 1
        self._row(g, r, "flc_override", self.entry("mo.flc")); r += 1
        ttk.Checkbutton(g, variable=self.v["mo.sf"], text=self.t("sf115")) \
            .grid(row=r, column=0, columnspan=2, sticky="w", padx=4); r += 1
        ttk.Checkbutton(g, variable=self.v["mo.eeb"],
                        text=self.t("design_b_ee")) \
            .grid(row=r, column=0, columnspan=2, sticky="w", padx=4); r += 1
        self.wiring_group(f, "mo", 1, allow_busway=False)
        self.results_area(f, "mo")

    def calc_motor(self):
        def run():
            w = self.wiring_input("mo")
            fla = self.v["mo.fla"].get().strip()
            flc = self.v["mo.flc"].get().strip()
            res = E.design_motor(
                self.v["mo.hp"].get(), w, device=self.v["mo.device"].get(),
                nameplate_fla=_f(fla) if fla else None,
                sf_115=self.v["mo.sf"].get(),
                design_b_ee=self.v["mo.eeb"].get(),
                flc_override=_f(flc) if flc else None)
            self.results["mo"] = ("tab_motor", res)
            self.inputs["mo"] = [
                ("hp", self.v["mo.hp"].get()),
                ("device", "opt_" + self.v["mo.device"].get())] + \
                self._wiring_inputs("mo")
            self.render("mo")
        self._run("mo", run)

    # ------------------------------------------------------------------
    # Tab: transformer
    # ------------------------------------------------------------------
    def tab_xfmr(self, f):
        g = self.group(f, "tab_xfmr", 0)
        r = 0
        self._row(g, r, "kva", self.editable(
            "xf.kva", [str(k) for k in T.XFMR_KVA_3PH])); r += 1
        self._row(g, r, "pri_v", self.editable(
            "xf.pri_v", ("24900", "13800", "12470", "4160", "480", "208"))); r += 1
        self._row(g, r, "sec_v", self.editable(
            "xf.sec_v", ("480", "208", "240", "120"))); r += 1
        self._row(g, r, "phases", self.combo("xf.phases", ("3", "1"),
                                             labeler=lambda c: c + "Ø")); r += 1
        self._row(g, r, "z_pct", self.entry("xf.z")); r += 1
        self._row(g, r, "location", self.combo("xf.loc",
                                               ("any", "supervised"))); r += 1
        self._row(g, r, "pri_device", self.combo("xf.pri_dev",
                                                 ("fuse", "cb"))); r += 1
        self._row(g, r, "sec_device", self.combo("xf.sec_dev",
                                                 ("cb", "fuse"))); r += 1
        self._row(g, r, "lv_scheme", self.combo("xf.scheme",
                                                ("pri_sec", "pri_only"))); r += 1
        self._row(g, r, "pri_length", self.entry("xf.pri_len")); r += 1
        self._row(g, r, "pri_method", self.combo(
            "xf.pri_method", ("cable", "busway"))); r += 1
        self._row(g, r, "pri_fault", self.entry("xf.pri_fault")); r += 1
        ttk.Checkbutton(g, variable=self.v["link.xf_src"],
                        text=self.t("link_xf_src")).grid(
            row=r, column=0, columnspan=2, sticky="w", padx=4); r += 1
        ttk.Label(g, text=self.t("pri_bw_note"), foreground="#57606a",
                  wraplength=300).grid(row=r, column=0, columnspan=2,
                                       sticky="w", padx=4); r += 1
        ttk.Label(g, text="MV primary cable: settings from \"" +
                  self.t("tab_mv") + "\" tab" if self.lang == "en" else
                  "高壓一次側電纜：沿用「" + self.t("tab_mv") + "」頁設定",
                  foreground="#57606a", wraplength=300).grid(
            row=r, column=0, columnspan=2, sticky="w", padx=4); r += 1
        self.wiring_group(f, "xf", 1, show_voltage=False,
                          method_label="sec_method")
        self.results_area(f, "xf")

    def _mv_input(self):
        g = lambda k: self.v["mv." + k].get()
        return E.MVInput(
            kv=_f(g("kv"), self.t("kv")), amps=_f(g("amps"), self.t("amps")),
            material=g("mat"), insulation_level=g("ins"),
            fault_ka=_f(g("fault"), self.t("fault_ka")),
            clear_time_s=_f(g("time"), self.t("clear_time")),
            t_oper=_f(g("t1")), t_sc=_f(g("t2")), ocpd_type=g("ocpd_type"),
            ocpd_amps=_f(g("ocpd") or 0), design_factor=_f(g("df")),
            conduit_type=g("conduit"), cable_od_in=_f(g("od") or 0),
            include_egc=bool(g("egc")), edition=self.edition)

    def calc_xfmr(self):
        def run():
            g = lambda k: self.v["xf." + k].get()
            x = E.TransformerInput(
                kva=_f(g("kva"), self.t("kva")),
                pri_v=_f(g("pri_v"), self.t("pri_v")),
                sec_v=_f(g("sec_v"), self.t("sec_v")),
                phases=int(g("phases")), z_pct=_f(g("z"), self.t("z_pct")),
                location=g("loc"), pri_device=g("pri_dev"),
                sec_device=g("sec_dev"), lv_scheme=g("scheme"),
                edition=self.edition)
            sec = self.wiring_input("xf")
            if x.phases == 1 and sec.wiring.startswith("3"):
                sec.wiring = "1ph3w"
            if x.phases == 3 and sec.wiring.startswith("1"):
                sec.wiring = "3ph4w"
            # primary: own conductor type and fault, other settings shared
            pri = self.wiring_input("xf")
            pri.method = g("pri_method")
            pri.wiring = "3ph3w" if x.phases == 3 else "1ph2w"
            pri.length_ft = _flen(g("pri_len"), self.t("pri_length"))
            pri.fault_ka = _f(g("pri_fault") or 0, self.t("pri_fault"))
            mv = self._mv_input() if x.pri_v > 1000 else None
            res = E.design_transformer(x, sec_wiring=sec, pri_wiring=pri,
                                       mv=mv)
            self.results["xf"] = ("tab_xfmr", res)
            self.inputs["xf"] = [("kva", g("kva")), ("pri_v", g("pri_v")),
                                 ("sec_v", g("sec_v")), ("z_pct", g("z")),
                                 ("location", "opt_" + g("loc")),
                                 ("pri_device", "opt_" + g("pri_dev")),
                                 ("pri_method", "opt_" + g("pri_method"))]
            self.render("xf")
        self._run("xf", run)

    # ------------------------------------------------------------------
    # Tab: MV cable
    # ------------------------------------------------------------------
    def tab_mv(self, f):
        g = self.group(f, "tab_mv", 0)
        r = 0
        self._row(g, r, "kv", self.editable("mv.kv", ("24.9", "13.8",
                                                      "12.47", "34.5"))); r += 1
        self._row(g, r, "amps", self.entry("mv.amps")); r += 1
        self._row(g, r, "material", self.combo("mv.mat", ("cu", "al"))); r += 1
        self._row(g, r, "ins_level", self.combo(
            "mv.ins", ("25kV_100", "25kV_133", "35kV_100"))); r += 1
        self._row(g, r, "design_factor", self.entry("mv.df")); r += 1
        self._row(g, r, "ocpd_type", self.combo("mv.ocpd_type",
                                                ("fuse", "relay"))); r += 1
        self._row(g, r, "ocpd_amps", self.entry("mv.ocpd")); r += 1
        g2 = self.group(f, "grp_conditions", 1)
        r = 0
        self._row(g2, r, "fault_ka", self.entry("mv.fault")); r += 1
        self._row(g2, r, "clear_time", self.entry("mv.time")); r += 1
        self._row(g2, r, "t_oper", self.entry("mv.t1")); r += 1
        self._row(g2, r, "t_sc", self.entry("mv.t2")); r += 1
        self._row(g2, r, "conduit_type", self.combo("mv.conduit",
                                                    CONDUITS)); r += 1
        self._row(g2, r, "cable_od", self.entry("mv.od")); r += 1
        ttk.Checkbutton(g2, variable=self.v["mv.egc"],
                        text=self.t("include_egc")).grid(
            row=r, column=0, columnspan=2, sticky="w", padx=4); r += 1
        ttk.Checkbutton(g2, variable=self.v["link.mv_src"],
                        text=self.t("link_mv_src")).grid(
            row=r, column=0, columnspan=2, sticky="w", padx=4)
        self.results_area(f, "mv", colspan=2)

    def calc_mv(self):
        def run():
            res = E.design_mv_cable(self._mv_input())
            self.results["mv"] = ("tab_mv", res)
            g = lambda k: self.v["mv." + k].get()
            self.inputs["mv"] = [("kv", g("kv")), ("amps", g("amps")),
                                 ("material", "opt_" + g("mat")),
                                 ("ins_level", "opt_" + g("ins")),
                                 ("fault_ka", g("fault")),
                                 ("clear_time", g("time")),
                                 ("ocpd_amps", g("ocpd"))]
            self.render("mv")
        self._run("mv", run)

    # ------------------------------------------------------------------
    # Tab: cable tray
    # ------------------------------------------------------------------
    def tab_tray(self, f):
        g = self.group(f, "tab_tray", 0)
        r = 0
        self._row(g, r, "tray_type", self.combo("tr.type", T.TRAY_TYPES)); r += 1
        self._row(g, r, "tray_depth", self.combo(
            "tr.depth", [str(d) for d in T.TRAY_DEPTHS],
            labeler=lambda c: c + " in")); r += 1
        self._row(g, r, "tray_width", self.editable(
            "tr.width", ["0"] + [str(w) for w in T.TRAY_WIDTHS])); r += 1
        self._row(g, r, "tray_arrangement", self.combo("tr.arr",
                                                       TR.ARRANGEMENTS)); r += 1
        self._row(g, r, "ambient", self.entry("tr.ambient")); r += 1
        ttk.Checkbutton(g, variable=self.v["tr.covered"],
                        text=self.t("tray_covered")).grid(
            row=r, column=0, columnspan=2, sticky="w", padx=4); r += 1
        self.calc_button(g, self.calc_tray, r, text_key="show_tray"); r += 1
        self.calc_button(g, self.calc_capacity, r, text_key="capacity_table")

        g2 = self.group(f, "cable_kind", 1)
        r = 0
        self._row(g2, r, "col_name", self.entry("tr.c.name", 18)); r += 1
        self._row(g2, r, "cable_kind", self.combo(
            "tr.c.kind", TR.KINDS, command=self._tray_kind)); r += 1
        self.tray_size_cb = self._row(g2, r, "cable_size", self.editable(
            "tr.c.size", self._tray_sizes(), width=10)); r += 1
        self._row(g2, r, "n_cond", self.combo("tr.c.n", ("1", "2", "3", "4"),
                                              labeler=str, width=10)); r += 1
        self._row(g2, r, "cable_qty", self.entry("tr.c.qty", 10)); r += 1
        self._row(g2, r, "cable_od_in", self.entry("tr.c.od", 10)); r += 1
        self._row(g2, r, "material", self.combo("tr.c.mat", ("cu", "al"),
                                                width=10)); r += 1
        self._row(g2, r, "ins_level", self.combo(
            "tr.c.ins", ("25kV_100", "25kV_133", "35kV_100"),
            width=10)); r += 1
        bf = ttk.Frame(g2)
        bf.grid(row=r, column=0, columnspan=2, sticky="we", pady=(6, 0))
        for k, cmd in (("add", self.tray_add), ("update", self.tray_update),
                       ("delete", self.tray_delete), ("clear", self.tray_clear)):
            ttk.Button(bf, text=self.t(k), command=cmd, width=8).pack(
                side="left", padx=2)

        g3 = self.group(f, "tab_tray", 2)
        cols = ("col_name", "col_kind", "col_size", "n_cond", "col_qty",
                "col_od", "col_area")
        tv = ttk.Treeview(g3, columns=cols, show="headings", height=9,
                          selectmode="browse")
        widths = (120, 150, 70, 50, 45, 60, 70)
        for c, wdt in zip(cols, widths):
            tv.heading(c, text=self.t(c))
            tv.column(c, width=wdt, anchor="w")
        tv.pack(fill="both", expand=True)
        tv.bind("<<TreeviewSelect>>", self._tray_select)
        tv.bind("<Delete>", lambda _e: self.tray_delete())
        self.tray_tv = tv
        self._tray_refresh()
        self.results_area(f, "tr")

    def _tray_sizes(self):
        k = self.v["tr.c.kind"].get()
        if k == "lv_multi":
            return list(T.TC_3C_OD_TYPICAL)
        if k == "lv_single":
            return [s for s in T.WIRE_AREA["XHHW"]
                    if E.cmil_of(s) >= T.CMIL["1/0"]]
        if k in ("mv_single", "mv_multi"):
            return list(T.MV_SIZES)
        return ["14", "12", "10"]

    def _tray_kind(self):
        sizes = self._tray_sizes()
        self.tray_size_cb.configure(values=sizes)
        if self.v["tr.c.size"].get() not in sizes:
            self.v["tr.c.size"].set(sizes[len(sizes) // 2])
        k = self.v["tr.c.kind"].get()
        self.v["tr.c.n"].set("1" if k in ("lv_single", "mv_single") else "3")

    def _tray_form(self):
        g = lambda k: self.v["tr.c." + k].get()
        return TR.TrayCable(name=g("name"), kind=g("kind"), size=g("size"),
                            n_cond=int(g("n")),
                            qty=int(_f(g("qty"), self.t("cable_qty"))),
                            od_in=_f(g("od") or 0, self.t("cable_od_in")),
                            material=g("mat"), ins_level=g("ins"))

    def _tray_refresh(self):
        tv = self.tray_tv
        tv.delete(*tv.get_children())
        for i, c in enumerate(self.tray_cables):
            try:
                od = f"{c.od():.2f}" + ("*" if c.od_is_typical() else "")
                area = f"{c.area():.3f}"
            except E.CalcError:
                od, area = "?", "?"
            tv.insert("", "end", iid=str(i), values=(
                c.name, opt(c.kind, self.lang), c.size, c.n_cond, c.qty, od,
                area))

    def _tray_select(self, _e=None):
        sel = self.tray_tv.selection()
        if not sel:
            return
        c = self.tray_cables[int(sel[0])]
        for k, v in (("name", c.name), ("kind", c.kind), ("size", c.size),
                     ("n", str(c.n_cond)), ("qty", str(c.qty)),
                     ("od", f"{c.od_in:g}"), ("mat", c.material),
                     ("ins", c.ins_level)):
            self.v["tr.c." + k].set(v)

    def _list_changed(self, key):
        self._set_modified(True)
        self.schedule(key)

    def tray_add(self):
        try:
            self.tray_cables.append(self._tray_form())
        except E.CalcError as e:
            messagebox.showerror(self.t("error"),
                                 tr(e.key, self.lang, **e.params))
            return
        self._tray_refresh()
        self._tr_mode = "tray"
        self._list_changed("tr")

    def tray_update(self):
        sel = self.tray_tv.selection()
        if sel:
            try:
                self.tray_cables[int(sel[0])] = self._tray_form()
            except E.CalcError as e:
                messagebox.showerror(self.t("error"),
                                     tr(e.key, self.lang, **e.params))
                return
            self._tray_refresh()
            self._tr_mode = "tray"
            self._list_changed("tr")

    def tray_delete(self):
        sel = self.tray_tv.selection()
        if sel:
            del self.tray_cables[int(sel[0])]
            self._tray_refresh()
            self._tr_mode = "tray"
            self._list_changed("tr")

    def tray_clear(self):
        self.tray_cables = []
        self._tray_refresh()
        self._tr_mode = "tray"
        self._list_changed("tr")

    def _tray_input(self):
        g = lambda k: self.v["tr." + k].get()
        return TR.TrayInput(
            tray_type=g("type"), depth_in=_f(g("depth")),
            width_in=_f(g("width") or 0, self.t("tray_width")),
            covered=bool(g("covered")), arrangement=g("arr"),
            ambient_c=_f(g("ambient"), self.t("ambient")),
            cables=list(self.tray_cables), edition=self.edition)

    def calc_tray(self):
        self._tr_mode = "tray"

        def run():
            x = self._tray_input()
            res = TR.design_tray(x)
            self.results["tr"] = ("tab_tray", res)
            self.inputs["tr"] = [
                ("tray_type", "opt_" + x.tray_type),
                ("tray_depth", f"{x.depth_in:g} in"),
                ("tray_arrangement", "opt_" + x.arrangement),
                ("tray_covered", "opt_yes" if x.covered else "opt_no")] + [
                (c.name, f"{c.qty} × {opt(c.kind, self.lang)} {c.size} "
                         f"({c.n_cond}C), OD {c.od():.2f} in")
                for c in x.cables]
            self.render("tr")
        self._run("tr", run)

    def calc_capacity(self):
        self._tr_mode = "capacity"

        def run():
            g = lambda k: self.v["tr." + k].get()
            c = lambda k: self.v["tr.c." + k].get()
            kind = c("kind")
            tbl = TR.capacity_table(
                kind, tray_type=g("type"), depth_in=_f(g("depth")),
                n_cond=int(c("n")), material=c("mat"), ins_level=c("ins"),
                od_in=_f(c("od") or 0))
            draw = self._capacity_renderer(kind, g("type"), tbl)
            draw.headline = (self.t("cap_title", kind=opt(kind, self.lang),
                                    tray=opt(g("type"), self.lang)), None)
            self.results["tr"] = ("capacity_table", draw)
            self.inputs.pop("tr", None)
            self.render("tr")
        self._run("tr", run)

    def _capacity_renderer(self, kind, tray_type, tbl):
        widths = T.TRAY_WIDTHS

        def draw(txt):
            txt.insert("end", self.t("cap_title", kind=opt(kind, self.lang),
                                     tray=opt(tray_type, self.lang))
                       + "\n", "head")
            hdr = R.dpad(self.t('col_size'), 12) + "".join(
                f'{str(w) + chr(34):>7}' for w in widths)
            txt.insert("end", hdr + "\n" + "-" * len(hdr) + "\n")
            for s, row in tbl.items():
                cells = "".join(f"{('-' if not v else v):>7}"
                                for v in row.values())
                txt.insert("end", f"{T.size_label(s) if s != '-' else s:<12}"
                           + cells + "\n")
            txt.insert("end", "\n" + self.t("w_tray_od_typical") + "\n",
                       "warn")

        def html_frag():
            import html as H
            out = [f"<p><b>{H.escape(self.t('cap_title', kind=opt(kind, self.lang), tray=opt(tray_type, self.lang)))}</b></p>",
                   "<table><tr><th>" + H.escape(self.t("col_size")) + "</th>"]
            out += [f"<th>{w}\"</th>" for w in widths]
            out.append("</tr>")
            for s, row in tbl.items():
                out.append(f"<tr><td>{H.escape(T.size_label(s))}</td>" +
                           "".join(f"<td>{v or '-'}</td>"
                                   for v in row.values()) + "</tr>")
            out.append("</table>")
            return "".join(out)
        draw.html = html_frag
        return draw

    # ------------------------------------------------------------------
    # Tab: panel load calculation
    # ------------------------------------------------------------------
    def tab_load(self, f):
        # toolbar: panel selector and Excel / CSV list import / export
        bar = ttk.Frame(f)
        bar.grid(row=0, column=0, columnspan=3, sticky="we", padx=4)
        ttk.Label(bar, text=self.t("panel_list")).pack(side="left")
        cb = ttk.Combobox(bar, state="readonly", width=14,
                          values=[p.name for p in self.panels])
        cb.current(self.cur_panel)
        cb.bind("<<ComboboxSelected>>",
                lambda _e: self.panel_select(cb.current()))
        cb.pack(side="left", padx=4)
        self.panel_cb = cb
        for k, cmd in (("new_panel", self.panel_new),
                       ("delete_panel", self.panel_delete)):
            ttk.Button(bar, text=self.t(k), command=cmd).pack(side="left",
                                                               padx=2)
        ttk.Button(bar, text=self.t("calc_all_panels"), command=self.calc_all,
                   style="Accent.TButton").pack(side="right", padx=2)
        for k, cmd in (("export_csv", self.export_csv),
                       ("excel_template", self.export_template),
                       ("export_excel", self.export_excel),
                       ("import_excel", self.import_excel)):
            ttk.Button(bar, text=self.t(k), command=cmd).pack(side="right",
                                                               padx=2)
        top = ttk.Frame(f)
        top.grid(row=1, column=0, columnspan=3, sticky="nsew")
        g = self.group(top, "panel_name", 0)
        r = 0
        self._row(g, r, "panel_name", self.entry("lc.name", 14)); r += 1
        self._lc_system = self._row(g, r, "panel_system", self.combo(
            "lc.system", list(L.SYSTEMS), labeler=str, width=12)); r += 1
        self._row(g, r, "diversity", self.entry("lc.div", 14)); r += 1
        self._row(g, r, "target_pf", self.entry("lc.tpf", 14)); r += 1
        self._row(g, r, "feeder_len_panel", self.entry("lc.flen", 14))
        r += 1
        self.calc_button(g, self.calc_load, r, text_key="show_load"); r += 1
        self.calc_button(g, self.calc_feeder, r, text_key="size_feeder"); r += 1
        ttk.Button(g, text=self.t("load_example"),
                   command=self.load_example).grid(
            row=r, column=0, columnspan=2, sticky="we", padx=4, pady=2)

        inner = ttk.Notebook(top)
        inner.grid(row=0, column=1, sticky="nsew", padx=4, pady=4)
        top.columnconfigure(1, weight=1)
        pg1 = ttk.Frame(inner, padding=4)
        pg2 = ttk.Frame(inner, padding=4)
        inner.add(pg1, text=self.t("grp_load"))
        inner.add(pg2, text=self.t("size_feeder") + " - " +
                  self.t("grp_wiring"))

        g2 = self.group(pg1, "grp_load", 0)
        r = 0
        self._row(g2, r, "col_name", self.entry("lc.l.name", 20)); r += 1
        self._row(g2, r, "xl_circuit", self.entry("lc.l.ckt", 20)); r += 1
        self._row(g2, r, "col_cat", self.combo("lc.l.cat", L.CATEGORIES,
                                               width=18)); r += 1
        self._row(g2, r, "col_qty", self.entry("lc.l.qty", 20)); r += 1
        self._row(g2, r, "col_rating", self.entry("lc.l.rating", 20)); r += 1
        self._row(g2, r, "col_unit", self.combo("lc.l.unit", L.UNITS,
                                                labeler=str, width=18)); r += 1
        self._row(g2, r, "pf", self.entry("lc.l.pf", 20)); r += 1
        g3 = self.group(pg1, "grp_conditions", 1)
        r = 0
        self._row(g3, r, "col_v", self.editable(
            "lc.l.v", ("120", "208", "240", "277", "480"), width=10)); r += 1
        self._row(g3, r, "phases", self.combo("lc.l.ph", ("1", "3"),
                                              labeler=lambda c: c + "Ø",
                                              width=10)); r += 1
        self._row(g3, r, "phase_conn", self.combo(
            "lc.l.conn", L.PHASE_CONN,
            labeler=lambda c: opt(c, self.lang) if c == "auto" else c,
            width=10)); r += 1
        self._row(g3, r, "df_auto", self.entry("lc.l.df", 12)); r += 1
        ttk.Checkbutton(g3, variable=self.v["lc.l.cont"],
                        text=self.t("continuous")).grid(
            row=r, column=0, columnspan=2, sticky="w", padx=4); r += 1
        bf = ttk.Frame(pg1)
        bf.grid(row=1, column=0, columnspan=2, sticky="w", padx=4)
        for k, cmd in (("add", self.load_add), ("update", self.load_update),
                       ("delete", self.load_delete),
                       ("clear", self.load_clear)):
            ttk.Button(bf, text=self.t(k), command=cmd, width=10).pack(
                side="left", padx=2)
        # feeder wiring (voltage/system come from the panel)
        self.wiring_group(pg2, "lc", 0, show_voltage=False, show_pf=False)

        tvf = ttk.Frame(f)
        tvf.grid(row=2, column=0, columnspan=3, sticky="nsew", padx=4)
        f.rowconfigure(2, weight=1)
        cols = R.LOAD_COLS
        tv = ttk.Treeview(tvf, columns=cols, show="headings", height=8,
                          selectmode="browse")
        widths = (55, 150, 80, 40, 60, 45, 45, 45, 35, 45, 55, 60, 60, 55, 75,
                  55)
        for c, wdt in zip(cols, widths):
            tv.heading(c, text=self.t(c))
            tv.column(c, width=wdt, anchor="w" if c in (
                "col_ckt", "col_name", "col_cat") else "e")
        sb = ttk.Scrollbar(tvf, command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tv.bind("<<TreeviewSelect>>", self._load_select)
        tv.bind("<Delete>", lambda _e: self.load_delete())
        self.load_tv = tv
        self.results_area(f, "lc", row=3)
        self._load_refresh()

    # ---- multiple panels ------------------------------------------
    @property
    def panel_loads(self):
        return self.panels[self.cur_panel].loads

    @panel_loads.setter
    def panel_loads(self, loads):
        self.panels[self.cur_panel].loads = loads

    def _vars_to_panel(self, strict=False):
        """Copy the panel fields of the Load tab into the current panel."""
        p = self.panels[self.cur_panel]
        g = lambda k: self.v[k].get()
        p.name = g("lc.name").strip() or p.name
        p.system = g("lc.system")
        p.edition = self.edition
        flen = g("lc.flen").strip()
        for attr, val, label in (
                ("diversity", g("lc.div"), "diversity"),
                ("target_pf", g("lc.tpf"), "target_pf"),
                ("feeder_length_ft", flen or "0", "feeder_len_panel")):
            try:
                setattr(p, attr, (_flen if attr == "feeder_length_ft" else _f)(
                    val, self.t(label)))
            except E.CalcError:
                if strict:
                    raise
        return p

    def _panel_to_vars(self):
        p = self.panels[self.cur_panel]
        self.v["lc.name"].set(p.name)
        self.v["lc.system"].set(p.system)
        self.v["lc.div"].set(f"{p.diversity:g}")
        self.v["lc.tpf"].set(f"{p.target_pf:g}")
        self.v["lc.flen"].set(f"{p.feeder_length_ft:g}"
                              if p.feeder_length_ft else "")
        cb = getattr(self, "_lc_system", None)
        if cb is not None and cb.winfo_exists() and p.system in cb.codes:
            cb.current(cb.codes.index(p.system))

    def _panel_list_refresh(self):
        cb = self.panel_cb
        if cb is not None and cb.winfo_exists():
            cb.configure(values=[p.name for p in self.panels])
            cb.current(self.cur_panel)

    def _panel_renamed(self, *_a):
        if not self.panels:
            return
        name = self.v["lc.name"].get().strip()
        if name:
            self.panels[self.cur_panel].name = name
            try:
                self._panel_list_refresh()
            except tk.TclError:
                pass

    def panel_select(self, i):
        self._vars_to_panel()
        tv = getattr(self, "load_tv", None)
        if tv is not None and tv.winfo_exists():
            tv.selection_remove(*tv.selection())
        self.cur_panel = max(0, min(i, len(self.panels) - 1))
        self._panel_to_vars()
        self._panel_list_refresh()
        self._load_refresh()

    def panel_new(self):
        self._vars_to_panel()
        names = {p.name.lower() for p in self.panels}
        n = len(self.panels) + 1
        while f"PANEL-{n}".lower() in names:
            n += 1
        cur = self.panels[self.cur_panel]
        self.panels.append(L.Panel(f"PANEL-{n}", cur.system,
                                   edition=self.edition))
        self.panel_select(len(self.panels) - 1)
        self._list_changed("lc")

    def panel_delete(self, confirm=True):
        p = self.panels[self.cur_panel]
        if confirm and not messagebox.askyesno(
                self.t("delete_panel"),
                self.t("confirm_delete_panel", name=p.name,
                       n=len(p.loads))):
            return
        del self.panels[self.cur_panel]
        if not self.panels:
            self.panels.append(L.Panel("PANEL-1", p.system,
                                       edition=self.edition))
        self.cur_panel = min(self.cur_panel, len(self.panels) - 1)
        self._panel_to_vars()
        self._panel_list_refresh()
        self._load_refresh()
        self._list_changed("lc")

    def _panel(self):
        p = self._vars_to_panel(strict=True)
        return L.Panel(name=p.name, system=p.system,
                       diversity=p.diversity, target_pf=p.target_pf,
                       loads=list(p.loads), edition=self.edition,
                       feeder_length_ft=p.feeder_length_ft)

    def _feeder_wiring(self, panel):
        w = self.wiring_input("lc")
        if panel.feeder_length_ft > 0:
            w.length_ft = panel.feeder_length_ft
        return w

    def _load_refresh(self):
        tv = self.load_tv
        # same rows: update in place so the selection and form stay as is
        same = len(tv.get_children()) == len(self.panel_loads)
        if not same:
            tv.delete(*tv.get_children())
        try:
            calc = L.calculate(self._panel())
        except (E.CalcError, ValueError, ZeroDivisionError):
            calc = None
        for i, ld in enumerate(self.panel_loads):
            if calc:
                vals = R.load_row_values(calc["rows"][i], self.lang)
            else:
                vals = [ld.circuit, ld.name, opt(ld.category, self.lang),
                        ld.qty, ld.rating, ld.unit, ld.pf, ld.voltage,
                        ld.phases, "", "", "", "", "", "", ""]
            if same:
                tv.item(str(i), values=vals)
            else:
                tv.insert("", "end", iid=str(i), values=vals)

    def _load_form(self):
        g = lambda k: self.v["lc.l." + k].get()
        df = g("df").strip()
        return L.Load(name=g("name"), category=g("cat"),
                      qty=int(_f(g("qty"), self.t("col_qty"))),
                      rating=_f(g("rating"), self.t("col_rating")),
                      unit=g("unit"), pf=_f(g("pf"), self.t("pf")),
                      voltage=_f(g("v"), self.t("col_v")),
                      phases=int(g("ph")), continuous=bool(g("cont")),
                      demand_factor=_f(df, self.t("df_auto")) if df else None,
                      phase_conn=g("conn"), circuit=g("ckt").strip())

    def _load_select(self, _e=None):
        sel = self.load_tv.selection()
        if not sel:
            return
        ld = self.panel_loads[int(sel[0])]
        for k, v in (("name", ld.name), ("ckt", ld.circuit),
                     ("cat", ld.category),
                     ("qty", str(ld.qty)), ("rating", f"{ld.rating:g}"),
                     ("unit", ld.unit), ("pf", f"{ld.pf:g}"),
                     ("v", f"{ld.voltage:g}"), ("ph", str(ld.phases)),
                     ("cont", ld.continuous),
                     ("df", "" if ld.demand_factor is None
                      else f"{ld.demand_factor:g}"),
                     ("conn", ld.phase_conn or "auto")):
            self.v["lc.l." + k].set(v)

    def _load_guard(self, fn):
        try:
            fn()
        except E.CalcError as e:
            messagebox.showerror(self.t("error"),
                                 tr(e.key, self.lang, **e.params))
            return
        self._load_refresh()
        self._list_changed("lc")

    def load_add(self):
        self._load_guard(lambda: self.panel_loads.append(self._load_form()))

    def load_update(self):
        sel = self.load_tv.selection()
        if sel:
            def upd():
                self.panel_loads[int(sel[0])] = self._load_form()
            self._load_guard(upd)

    def load_delete(self):
        sel = self.load_tv.selection()
        if sel:
            del self.panel_loads[int(sel[0])]
            self._load_refresh()
            self._list_changed("lc")

    def load_clear(self):
        self.panel_loads = []
        self._load_refresh()
        self._list_changed("lc")

    def load_example(self):
        self.panel_loads = [L.Load(**vars(x)) for x in PANEL_EXAMPLE]
        self._load_refresh()
        self._list_changed("lc")

    def _recalc_lc(self):
        mode = self._lc_mode
        if mode == "all":
            self.calc_all()
        else:
            self.calc_load(feeder=mode == "feeder")

    def calc_load(self, feeder=False):
        self._lc_mode = "feeder" if feeder else "one"

        def run():
            panel = self._panel()
            calc = L.calculate(panel)
            feeder_res = None
            if feeder:
                feeder_res = L.size_feeder(panel, calc,
                                           self._feeder_wiring(panel))
            self._load_refresh()

            def draw(txt):
                txt.insert("end", f"{panel.name}  ({panel.system})\n", "head")
                rows = R.load_summary_rows(calc, self.lang)
                wdt = max(R.dwidth(a) for a, _ in rows) + 2
                for a, b in rows:
                    txt.insert("end", f"  {R.dpad(a, wdt)}{b}\n")
                notes = R.load_notes(calc, self.lang)
                if notes:
                    txt.insert("end", f"[{self.t('notes')}]\n", "head")
                    for n in notes:
                        txt.insert("end", f"  • {n}\n")
                if feeder_res:
                    txt.insert("end", "\n" + self.t("size_feeder") + "\n",
                               "head")
                    self._render_result(txt, feeder_res)

            def html_frag():
                h = R.load_calc_html(panel, calc, self.lang)
                if feeder_res:
                    parts = []
                    R._html_block(feeder_res, self.lang, parts)
                    h += "".join(parts)
                return h
            def headline():
                txt = (f"{panel.name}  ·  {self.t('lc_design')} "
                       f"{calc['design_kva']:.2f} kVA → "
                       f"{calc['i_design']:.1f} A")
                if not feeder_res:
                    return txt, "ok"
                hl, status, n = R.headline(feeder_res, self.lang)
                return f"{txt}  ·  {hl}", status, n

            draw.html = html_frag
            draw.csv = lambda: R.load_calc_csv(panel, calc, self.lang)
            draw.headline = headline
            self.results["lc"] = ("tab_load", draw)
            self.render("lc")
        self._run("lc", run)

    def calc_feeder(self):
        self.calc_load(feeder=True)

    # ---- all panels / Excel ----------------------------------------
    def _calc_all_results(self):
        self._vars_to_panel(strict=True)
        return PIO.calculate_all(self.panels, self.edition,
                                 self._feeder_wiring)

    def calc_all(self, notes=None, header=None):
        """Calculate every panel and show a one-line-per-panel summary.
        notes: import notes, header: (i18n key, params) shown above it."""
        self._lc_mode = "all"

        def run():
            results = self._calc_all_results()

            def draw(txt):
                note_lines = PIO.issue_lines(notes or [], self.lang)
                if header:
                    txt.insert("end", self.t(header[0], **header[1]) + "\n",
                               "head")
                if note_lines:
                    txt.insert("end", f"[{self.t('import_notes')}]\n",
                               "head")
                    for n in note_lines:
                        txt.insert("end", f"  ! {n}\n", "warn")
                    txt.insert("end", "\n")
                txt.insert("end", f"{self.t('all_panels_title')} "
                           f"({len(results)})\n", "head")
                errors = self._table(txt, *PIO.summary_table(results,
                                                             self.lang))
                for e in errors:
                    txt.insert("end", f"  {e}\n", "ng")
                for it in results:
                    if it["calc"]:
                        for n in R.load_notes(it["calc"], self.lang):
                            txt.insert("end", f"  • {it['panel'].name}: "
                                       f"{n}\n")

            def headline():
                ok = [it for it in results if it["calc"]]
                total = math.fsum(it["calc"]["design_kva"] for it in ok)
                bad = any(it["error"] or it["feeder_error"] or (
                    it["feeder"] and R.result_status(it["feeder"]) == "ng")
                    for it in results)
                return (f"{self.t('all_panels_title')} ({len(results)})  ·  "
                        f"Σ {self.t('lc_design')} {total:.2f} kVA",
                        "ng" if bad else "ok")

            draw.html = lambda: PIO.summary_html(results, self.lang)
            draw.csv = lambda: PIO.summary_csv(results, self.lang)
            draw.headline = headline
            self.results["lc"] = ("tab_load", draw)
            self.render("lc")
        self._run("lc", run)

    def _table(self, txt, head, rows, total, errors):
        """Insert a table aligned with pixel tab stops (CJK-safe)."""
        font = tkfont.Font(root=self.root, font=txt.cget("font"))
        pad = font.measure("   ")
        table = [head] + rows + [total]
        widths = [max(font.measure(str(r[i])) for r in table)
                  for i in range(len(head))]
        stops, x = [], widths[0] + pad
        last = len(head) - 1
        for i in range(1, len(head)):
            if i in (1, last):                  # text: left aligned
                stops += [x, "left"]
                x += widths[i] + pad
            else:                               # numbers: right aligned
                x += widths[i]
                stops += [x, "right"]
                x += pad
        txt.tag_configure("tbl", tabs=stops)
        txt.tag_configure("tblh", foreground="#0b4f9c")
        rule = "-" * max(int((x - pad) / max(font.measure("-"), 1)), 10)
        for j, r in enumerate(table):
            tags = ("tbl", "tblh") if j in (0, len(table) - 1) else ("tbl",)
            txt.insert("end", "\t".join(str(v) for v in r) + "\n", tags)
            if j in (0, len(table) - 2):
                txt.insert("end", rule + "\n", "tblh")
        return errors

    def import_excel(self, path=None, replace=None):
        """Import panels / loads from .xlsx or .csv.  replace: True =
        replace all panels, False = add / update by name, None = ask."""
        if path is None:
            path = filedialog.askopenfilename(filetypes=[
                ("Excel / CSV", "*.xlsx *.xlsm *.csv"),
                ("Excel", "*.xlsx *.xlsm"), ("CSV", "*.csv"),
                ("*", "*.*")])
        if not path:
            return
        try:
            panels, notes = PIO.read_panels(path, self.edition)
        except E.CalcError as e:
            messagebox.showerror(self.t("error"),
                                 tr(e.key, self.lang, **e.params))
            return
        if not panels:
            messagebox.showerror(self.t("error"), self.t("io_no_data"))
            return
        self._vars_to_panel()
        if replace is None:
            ans = messagebox.askyesnocancel(
                self.t("import_excel"),
                self.t("import_replace_q", n=len(panels)))
            if ans is None:
                return
            replace = ans
        if replace:
            self.panels = panels
        else:
            for p in panels:
                k = p.name.strip().lower()
                idx = next((i for i, q in enumerate(self.panels)
                            if q.name.strip().lower() == k), None)
                if idx is None:
                    self.panels.append(p)
                else:
                    self.panels[idx] = p
        self.cur_panel = self.panels.index(panels[0])
        self._suspend += 1
        try:
            self._panel_to_vars()
        finally:
            self._suspend -= 1
        self._panel_list_refresh()
        self._load_refresh()
        self._set_modified(True)
        header = ("imported_n", dict(
            panels=len(panels), loads=sum(len(p.loads) for p in panels),
            file=os.path.basename(path)))
        self.calc_all(notes=notes, header=header)

    def export_excel(self, path=None):
        try:
            results = self._calc_all_results()
        except E.CalcError as e:
            self._show_error("lc", tr(e.key, self.lang, **e.params))
            return
        if path is None:
            path = filedialog.asksaveasfilename(
                defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                initialfile="panel_load_calc.xlsx")
        if not path:
            return
        PIO.write_results(path, [it["panel"] for it in results], results,
                          self.lang, self.edition)
        self.status(f"{self.t('saved_to')}: {path}")

    def export_template(self, path=None):
        if path is None:
            path = filedialog.asksaveasfilename(
                defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                initialfile="panel_list_template.xlsx")
        if not path:
            return
        PIO.write_template(path, self.lang, self.edition)
        self.status(f"{self.t('saved_to')}: {path}")

    # ------------------------------------------------------------------
    # generic list editor (short-circuit path, harmonic drives)
    # ------------------------------------------------------------------
    LISTS = {
        "sc": {"attr": "sc_segs", "cls": SC.SCSegment, "prefix": "sc.e.",
               "fields": (("name", str), ("kind", str), ("kva", float),
                          ("z_pct", float), ("xr", float), ("sec_v", float),
                          ("length_ft", float), ("size", str), ("sets", int),
                          ("material", str), ("conduit", str),
                          ("rating", float), ("device", str),
                          ("aic_ka", float), ("motor_a", float))},
        "hm": {"attr": "harm_drives", "cls": HM.HarmDrive, "prefix": "hm.e.",
               "fields": (("name", str), ("qty", int), ("hp", float),
                          ("drive_type", str), ("load_pct", float),
                          ("input_a", float), ("thd_pct", float))},
    }

    def _lst_form(self, key):
        spec = self.LISTS[key]
        kw = {}
        for name, conv in spec["fields"]:
            raw = self.v[spec["prefix"] + name].get()
            if conv is str:
                kw[name] = raw
            else:
                parse = _flen if name == "length_ft" else _f
                kw[name] = conv(parse(raw or 0, self.t(name)))
        return spec["cls"](**kw)

    def _lst_items(self, key):
        return getattr(self, self.LISTS[key]["attr"])

    def _lst_refresh(self, key):
        tv = self._lst_tv[key]
        tv.delete(*tv.get_children())
        for i, it in enumerate(self._lst_items(key)):
            tv.insert("", "end", iid=str(i), values=self._lst_row(key, it))

    def _lst_row(self, key, it):
        if key == "sc":
            if it.kind == "xfmr":
                det = f"{it.kva:g} kVA, Z {it.z_pct:g}%, X/R {it.xr:g}, " \
                      f"{it.sec_v:g} V"
            elif it.kind == "busway":
                det = f"{it.rating:g} A busway, {it.length_ft:g} ft"
            else:
                det = f"{it.sets} x #{it.size} {it.material.upper()}, " \
                      f"{it.length_ft:g} ft"
            aic = f"{it.aic_ka:g} kA" if it.aic_ka else "-"
            return (it.name, opt(it.kind, self.lang), det,
                    opt(it.device, self.lang), aic)
        return (it.name, it.qty, f"{it.hp:g}", opt(it.drive_type, self.lang),
                f"{it.load_pct:g}")

    def _lst_select(self, key):
        sel = self._lst_tv[key].selection()
        if not sel:
            return
        spec = self.LISTS[key]
        it = self._lst_items(key)[int(sel[0])]
        for name, conv in spec["fields"]:
            val = getattr(it, name)
            self.v[spec["prefix"] + name].set(
                val if conv is str else f"{val:g}")

    def _lst_action(self, key, action):
        items = self._lst_items(key)
        sel = self._lst_tv[key].selection()
        try:
            if action == "add":
                items.append(self._lst_form(key))
            elif action == "update" and sel:
                items[int(sel[0])] = self._lst_form(key)
            elif action == "delete" and sel:
                del items[int(sel[0])]
            elif action == "clear":
                items.clear()
            elif action == "example":
                ex = SC_EXAMPLE if key == "sc" else HARM_EXAMPLE
                items[:] = [type(x)(**vars(x)) for x in ex]
        except E.CalcError as e:
            messagebox.showerror(self.t("error"),
                                 tr(e.key, self.lang, **e.params))
            return
        except ValueError as e:
            messagebox.showerror(self.t("error"), str(e))
            return
        self._lst_refresh(key)
        self._list_changed(key)

    def _lst_panel(self, parent, key, col, cols, widths, title_key):
        g = self.group(parent, title_key, col)
        tv = ttk.Treeview(g, columns=cols, show="headings", height=9,
                          selectmode="browse")
        for c, wdt in zip(cols, widths):
            tv.heading(c, text=self.t(c))
            tv.column(c, width=wdt, anchor="w")
        tv.pack(fill="both", expand=True)
        tv.bind("<<TreeviewSelect>>", lambda _e: self._lst_select(key))
        tv.bind("<Delete>", lambda _e: self._lst_action(key, "delete"))
        self._lst_tv[key] = tv
        self._lst_refresh(key)

    def _lst_buttons(self, g, key, row):
        bf = ttk.Frame(g)
        bf.grid(row=row, column=0, columnspan=4, sticky="we", pady=(6, 0))
        for k in ("add", "update", "delete", "clear", "load_example"):
            ttk.Button(bf, text=self.t(k), width=9,
                       command=lambda k=k: self._lst_action(
                           key, "example" if k == "load_example" else k)
                       ).pack(side="left", padx=2)

    # ------------------------------------------------------------------
    # Tab: short circuit / IC
    # ------------------------------------------------------------------
    def tab_sc(self, f):
        g = self.group(f, "grp_source", 0)
        r = 0
        self._row(g, r, "src_kv", self.editable(
            "sc.kv", ("24.9", "13.8", "12.47", "4.16", "0.48"), width=7)); r += 1
        self._row(g, r, "src_fault", self.entry("sc.fault", 8)); r += 1
        self._row(g, r, "src_xr", self.entry("sc.xr", 8)); r += 1
        ttk.Checkbutton(g, variable=self.v["sc.ztol"], text=self.t("z_tol"))\
            .grid(row=r, column=0, columnspan=2, sticky="w", padx=4); r += 1
        ttk.Checkbutton(g, variable=self.v["link.sc_xf"],
                        text=self.t("link_sc_xf")).grid(
            row=r, column=0, columnspan=2, sticky="w", padx=4); r += 1

        e = self.group(f, "seg_kind", 1)
        p = "sc.e."
        rows = [
            ("seg_name", self.entry(p + "name", 12),
             "seg_kind", self.combo(p + "kind", SC.SEG_KINDS, width=12)),
            ("kva", self.entry(p + "kva", 8),
             "z_pct", self.entry(p + "z_pct", 8)),
            ("xr", self.entry(p + "xr", 8),
             "sec_v", self.editable(p + "sec_v", ("480", "208", "240"), 8)),
            ("length", self.entry(p + "length_ft", 8),
             "cable_size", self.combo(p + "size", T.SIZES, labeler=str,
                                      width=8)),
            ("sets", self.entry(p + "sets", 8),
             "material", self.combo(p + "material", ("cu", "al"), width=10)),
            ("conduit_mag", self.combo(p + "conduit", ("steel", "pvc"),
                                       width=12),
             "busway_rating_a", self.editable(
                 p + "rating", [str(x) for x in sorted(
                     T.ILINE_IMPEDANCE["cu"])], 8)),
            ("device_type", self.combo(p + "device", T.SC_DEVICES, width=12),
             "aic_sel", self.editable(p + "aic_ka",
                                      ["0"] + [str(x) for x in
                                               T.AIC_RATINGS], 8)),
            ("motor_load", self.entry(p + "motor_a", 8), None, None),
        ]
        for i, (k1, w1, k2, w2) in enumerate(rows):
            self._row(e, i, k1, w1, col=0)
            if k2:
                self._row(e, i, k2, w2, col=2)
        self._lst_buttons(e, "sc", len(rows))
        self._lst_panel(f, "sc", 2, ("seg_name", "seg_kind", "notes",
                                     "device_type", "aic_sel"),
                        (90, 90, 190, 120, 70), "sc_path")
        self.results_area(f, "sc")
        f.columnconfigure(0, weight=0, minsize=370)
        f.columnconfigure(1, weight=0, minsize=650)
        f.columnconfigure(2, weight=1, minsize=250)

    def calc_sc(self):
        def run():
            g = lambda k: self.v["sc." + k].get()
            src = SC.SCSource(kv=_f(g("kv"), self.t("src_kv")),
                              fault_ka=_f(g("fault") or 0,
                                          self.t("src_fault")),
                              xr=_f(g("xr"), self.t("src_xr")),
                              z_tol=bool(g("ztol")), edition=self.edition)
            res = SC.design_shortcircuit(
                src, [SC.SCSegment(**vars(x)) for x in self.sc_segs])
            self.results["sc"] = ("tab_sc", res)
            self.inputs["sc"] = [("src_kv", g("kv")),
                                 ("src_fault", g("fault")),
                                 ("src_xr", g("xr"))] + [
                (x.name, " | ".join(str(v) for v in
                                    self._lst_row("sc", x)[1:]))
                for x in self.sc_segs]
            self.render("sc")
        self._run("sc", run)

    # ------------------------------------------------------------------
    # Tab: harmonics / filters
    # ------------------------------------------------------------------
    def tab_harm(self, f):
        g = self.group(f, "grp_pcc", 0)
        r = 0
        self._row(g, r, "pcc_v", self.editable(
            "hm.v", ("480", "208", "600", "4160"), width=10)); r += 1
        self._row(g, r, "pcc_isc", self.entry("hm.isc", 10)); r += 1
        self._row(g, r, "pcc_il", self.entry("hm.il", 10)); r += 1
        self._row(g, r, "linear_a", self.entry("hm.lin", 10)); r += 1
        self._row(g, r, "link_pcc", self.bus_combo("link.hm_bus", width=10))
        r += 1

        e = self.group(f, "drives", 1)
        p = "hm.e."
        r = 0
        self._row(e, r, "col_name", self.entry(p + "name", 16)); r += 1
        self._row(e, r, "col_qty", self.entry(p + "qty", 8)); r += 1
        self._row(e, r, "hp", self.editable(p + "hp", T.MOTOR_HP, 8)); r += 1
        self._row(e, r, "drive_type", self.combo(p + "drive_type",
                                                 T.HARM_DRIVE_TYPES,
                                                 width=26)); r += 1
        self._row(e, r, "load_pct", self.entry(p + "load_pct", 8)); r += 1
        self._row(e, r, "input_a", self.entry(p + "input_a", 8)); r += 1
        self._row(e, r, "thd_pct", self.entry(p + "thd_pct", 8)); r += 1
        self._lst_buttons(e, "hm", r)
        self._lst_panel(f, "hm", 2, ("col_name", "col_qty", "hp",
                                     "drive_type", "load_pct"),
                        (110, 40, 60, 190, 60), "drives")
        self.results_area(f, "hm")
        f.columnconfigure(0, weight=0, minsize=390)
        f.columnconfigure(1, weight=0, minsize=520)
        f.columnconfigure(2, weight=1, minsize=330)

    def calc_harm(self):
        def run():
            g = lambda k: self.v["hm." + k].get()
            x = HM.HarmInput(voltage=_f(g("v"), self.t("pcc_v")),
                             isc_ka=_f(g("isc"), self.t("pcc_isc")),
                             il_a=_f(g("il") or 0, self.t("pcc_il")),
                             linear_a=_f(g("lin") or 0, self.t("linear_a")),
                             drives=[HM.HarmDrive(**vars(d))
                                     for d in self.harm_drives],
                             edition=self.edition)
            res = HM.design_harmonics(x)
            self.results["hm"] = ("tab_harm", res)
            self.inputs["hm"] = [("pcc_v", g("v")), ("pcc_isc", g("isc")),
                                 ("pcc_il", g("il")),
                                 ("linear_a", g("lin"))] + [
                (d.name, f"{d.qty} x {d.hp:g} HP, "
                         f"{opt(d.drive_type, self.lang)}, {d.load_pct:g} %")
                for d in self.harm_drives]
            self.render("hm")
        self._run("hm", run)

    # ------------------------------------------------------------------
    # Tab: reference tables
    # ------------------------------------------------------------------
    REF_TABLES = ("310.16", "310.17", "310.15(B)(1)(1)", "310.15(C)(1)",
                  "250.122", "Ch9 T4", "Ch9 T5", "Ch9 T9", "430.248",
                  "430.250", "430.52", "450.3(A)", "392.22", "MV (TYPICAL)",
                  "I-Line busway")

    def tab_ref(self, f):
        top = ttk.Frame(f)
        top.grid(row=0, column=0, sticky="we")
        ttk.Label(top, text="NEC").pack(side="left", padx=4)
        OptCombo(top, self.v["ref.table"], self.REF_TABLES, self.lang,
                 labeler=str, width=22,
                 command=lambda: self._ref_show()).pack(side="left")
        self.results_area(f, "ref", colspan=1)
        self._ref_show()

    def _ref_show(self):
        txt = self.texts["ref"]
        txt.delete("1.0", "end")
        txt.insert("end", ref_table_text(self.v["ref.table"].get()))

    # ------------------------------------------------------------------
    # export / project files
    # ------------------------------------------------------------------
    def changed_tabs(self):
        """Tabs whose inputs differ from the defaults (the ones in use)."""
        out = set()
        for k, d in DEFAULTS.items():
            if self.v[k].get() != d:
                out.update(t for t in _var_tabs(k) if t in TAB_KEYS)
        for key, items, example in (
                ("tr", self.tray_cables, TRAY_EXAMPLE),
                ("sc", self.sc_segs, SC_EXAMPLE),
                ("hm", self.harm_drives, HARM_EXAMPLE)):
            if [vars(x) for x in items] != [vars(x) for x in example]:
                out.add(key)
        if len(self.panels) != 1 or [vars(x) for x in self.panels[0].loads] \
                != [vars(x) for x in PANEL_EXAMPLE]:
            out.add("lc")
        return out

    def _choose_tabs(self, avail):
        """Dialog: which calculations go into the report."""
        changed = self.changed_tabs()
        default = [k for k in avail if k in changed and k not in self.stale] \
            or [k for k in avail if k not in self.stale]
        dlg = tk.Toplevel(self.root)
        dlg.title(self.t("export_html"))
        dlg.transient(self.root)
        frm = ttk.Frame(dlg, padding=12)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=self.t("report_pick")).pack(anchor="w",
                                                        pady=(0, 6))
        picks = {}
        for k in avail:
            picks[k] = tk.BooleanVar(value=k in default)
            label = self.t(self.results[k][0])
            if k in self.stale:
                label += f"  ({self.t('input_error_tag')})"
            ttk.Checkbutton(frm, text=label, variable=picks[k]).pack(
                anchor="w")
        chosen = []

        def ok():
            chosen.extend(k for k in avail if picks[k].get())
            dlg.destroy()
        bf = ttk.Frame(frm)
        bf.pack(fill="x", pady=(10, 0))
        ttk.Button(bf, text=self.t("cancel"), command=dlg.destroy).pack(
            side="right", padx=2)
        ttk.Button(bf, text=self.t("ok_btn"), command=ok,
                   style="Accent.TButton").pack(side="right", padx=2)
        dlg.bind("<Return>", lambda _e: ok())
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + max(
            (self.root.winfo_width() - dlg.winfo_reqwidth()) // 2, 0)
        y = self.root.winfo_rooty() + max(
            (self.root.winfo_height() - dlg.winfo_reqheight()) // 3, 0)
        dlg.geometry(f"+{x}+{y}")
        dlg.grab_set()
        dlg.wait_window()
        return chosen

    def export_html(self, path=None, keys=None):
        """keys: tabs to include (None = ask); path: None = ask."""
        self.flush()
        avail = [k for k in TAB_KEYS if k in self.results]
        if not avail:
            self.status(self.t("no_results"), error=True)
            return
        if keys is None:
            keys = self._choose_tabs(avail)
        keys = [k for k in avail if k in keys]
        if not keys:
            return
        items, inputs = [], {}
        for key in keys:
            title_key, res = self.results[key]
            title = self.t(title_key)
            if callable(res):
                res = res.html()
            items.append((title, res))
            if key in self.inputs:
                inputs[title] = [
                    (self.t(k), self.t(v) if str(v).startswith("opt_")
                     else v) for k, v in self.inputs[key]]
        if path is None:
            stem = os.path.splitext(os.path.basename(self.project_path))[0] \
                if self.project_path else "nec_design"
            path = filedialog.asksaveasfilename(
                defaultextension=".html", filetypes=[("HTML", "*.html")],
                initialfile=f"{stem}_report.html")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(R.to_html(items, self.lang, self.edition, inputs))
        self.status(f"{self.t('saved_to')}: {path}")

    def export_csv(self):
        item = self.results.get("lc")
        if not item or not hasattr(item[1], "csv"):
            self.calc_load()
            item = self.results.get("lc")
            if not item:
                return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile=f"{self.v['lc.name'].get()}_load_calc.csv")
        if not path:
            return
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            fh.write(item[1].csv())
        self.status(f"{self.t('saved_to')}: {path}")

    def project_dict(self):
        self._vars_to_panel()
        return {"format": "necalc-project", "version": 2,
                "vars": {k: v.get() for k, v in self.v.items()},
                "panels": [p.to_dict() for p in self.panels],
                "cur_panel": self.cur_panel,
                "panel_loads": [vars(x) for x in self.panel_loads],
                "tray_cables": [vars(x) for x in self.tray_cables],
                "sc_segments": [vars(x) for x in self.sc_segs],
                "harm_drives": [vars(x) for x in self.harm_drives]}

    def load_project_dict(self, d):
        self._suspend += 1
        try:
            self._load_project_dict(d)
        finally:
            self._suspend -= 1
        self.stale.clear()
        self.build()
        self.recalc_all()

    def _load_project_dict(self, d):
        for k, val in d.get("vars", {}).items():
            if k in self.v:
                self.v[k].set(val)
        if d.get("panels"):
            self.panels = [L.Panel.from_dict(x) for x in d["panels"]]
            self.cur_panel = min(int(d.get("cur_panel", 0)),
                                 len(self.panels) - 1)
            self._panel_to_vars()
        else:               # version 1: one panel described by the vars
            self.panels = [L.Panel(
                "PANEL", loads=[L.Load(**x)
                                for x in d.get("panel_loads", [])])]
            self.cur_panel = 0
            self._vars_to_panel()
        self.tray_cables = [TR.TrayCable(**x)
                            for x in d.get("tray_cables", [])]
        if "sc_segments" in d:
            self.sc_segs = [SC.SCSegment(**x) for x in d["sc_segments"]]
        if "harm_drives" in d:
            self.harm_drives = [HM.HarmDrive(**x) for x in d["harm_drives"]]
        self.results.clear()
        self.inputs.clear()

    def save_project(self, path=None, save_as=False):
        """Save to the current file (Ctrl+S); ask for a name the first time
        or with save_as.  Returns True when saved."""
        if path is None:
            if self.project_path and not save_as:
                path = self.project_path
            else:
                path = filedialog.asksaveasfilename(
                    defaultextension=".json",
                    filetypes=[("Project", "*.json")],
                    initialfile=os.path.basename(self.project_path)
                    if self.project_path else "nec_project.json")
        if not path:
            return False
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(self.project_dict(), fh, ensure_ascii=False,
                          indent=2)
        except OSError as e:
            messagebox.showerror(self.t("error"), str(e))
            return False
        self.project_path = path
        self.modified = False
        self._title()
        self.status(f"{self.t('saved_to')}: {path}")
        return True

    def open_project(self, path=None):
        if not self._confirm_discard():
            return
        if path is None:
            path = filedialog.askopenfilename(
                filetypes=[("Project", "*.json")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                d = json.load(fh)
            self.load_project_dict(d)
        except (OSError, ValueError, TypeError, KeyError) as e:
            messagebox.showerror(self.t("error"), f"{path}: {e}")
            return
        self.project_path = path
        self.modified = False
        self._title()
        self.status(self.t("opened", file=os.path.basename(path)))


# ---------------------------------------------------------------------------
# Reference table text
# ---------------------------------------------------------------------------
def _fmt_rows(header, rows):
    widths = [max(len(str(x)) for x in col) for col in zip(header, *rows)]
    line = "  ".join(f"{h:>{w}}" for h, w in zip(header, widths))
    out = [line, "-" * len(line)]
    for r in rows:
        out.append("  ".join(f"{('-' if x is None else x)!s:>{w}}"
                             for x, w in zip(r, widths)))
    return "\n".join(out)


def ref_table_text(name):
    if name == "310.16":
        rows = [(T.size_label(s), *T.AMPACITY_CU[s],
                 *(T.AMPACITY_AL.get(s) or (None,) * 3)) for s in T.SIZES]
        return "Table 310.16 (30 °C, ≤3 CCC)\n" + _fmt_rows(
            ("Size", "Cu60", "Cu75", "Cu90", "Al60", "Al75", "Al90"), rows)
    if name == "310.17":
        rows = [(T.size_label(s), *T.AMPACITY_FREE_AIR_CU[s],
                 *(T.AMPACITY_FREE_AIR_AL.get(s) or (None,) * 3))
                for s in T.SIZES]
        return "Table 310.17 (free air, 30 °C)\n" + _fmt_rows(
            ("Size", "Cu60", "Cu75", "Cu90", "Al60", "Al75", "Al90"), rows)
    if name == "310.15(B)(1)(1)":
        return "Ambient temperature correction (30 °C base)\n" + _fmt_rows(
            ("≤ °C", "60C", "75C", "90C"), T.TEMP_CORRECTION)
    if name == "310.15(C)(1)":
        rows = [("4-6", "80%"), ("7-9", "70%"), ("10-20", "50%"),
                ("21-30", "45%"), ("31-40", "40%"), ("41+", "35%")]
        return "Adjustment for >3 CCC\n" + _fmt_rows(("CCC", "Factor"), rows)
    if name == "250.122":
        return "Minimum EGC\n" + _fmt_rows(("OCPD A", "Cu", "Al"),
                                           T.EGC_TABLE)
    if name == "Ch9 T4":
        types = list(T.CONDUIT_AREA)
        rows = [(ts, *[T.CONDUIT_AREA[t].get(ts) for t in types])
                for ts in T.TRADE_SIZES]
        return "Conduit total area 100 % (in²); fill 53/31/40 %\n" + \
            _fmt_rows(("Trade", *types), rows)
    if name == "Ch9 T5":
        rows = [(T.size_label(s), T.WIRE_AREA["THHN"].get(s),
                 T.WIRE_AREA["XHHW"].get(s)) for s in T.SIZES]
        return "Insulated conductor area (in²)\n" + _fmt_rows(
            ("Size", "THHN/THWN-2", "XHHW-2"), rows)
    if name == "Ch9 T9":
        rows = [(T.size_label(s), *v) for s, v in T.TABLE9.items()]
        return "AC R & X, ohm/1000 ft, 75 °C\n" + _fmt_rows(
            ("Size", "XL PVC", "XL Stl", "RCu PVC", "RCu Al", "RCu Stl",
             "RAl PVC", "RAl Al", "RAl Stl"), rows)
    if name == "430.248":
        rows = [(hp, *v) for hp, v in T.FLC_1PH.items()]
        return "FLC single-phase motors (A)\n" + _fmt_rows(
            ("HP", *[f"{v}V" for v in T.FLC_1PH_VOLTS]), rows)
    if name == "430.250":
        rows = [(hp, *v) for hp, v in T.FLC_3PH.items()]
        return "FLC three-phase induction motors (A)\n" + _fmt_rows(
            ("HP", *[f"{v}V" for v in T.FLC_3PH_VOLTS]), rows)
    if name == "430.52":
        rows = [(k, f"{v * 100:.0f}%") for k, v in
                T.MOTOR_OCPD_PERCENT.items()]
        return "Table 430.52(C)(1) max % of FLC\n" + _fmt_rows(
            ("Device", "Max"), rows)
    if name == "450.3(A)":
        rows = [(f"{k[0]}/{k[1]}", *[f"{x * 100:.0f}%" for x in v])
                for k, v in T.XFMR_450_3A.items()]
        return "Table 450.3(A) transformers > 1000 V\n" + _fmt_rows(
            ("Location/Z", "Pri CB", "Pri Fuse", "Sec>1kV CB",
             "Sec>1kV Fuse", "Sec≤1kV"), rows)
    if name == "392.22":
        rows = [(w, T.TRAY_A_COL1[w], f"{T.TRAY_A_COL1[w]}-1.2Sd",
                 T.TRAY_A_COL3[w], f"{T.TRAY_A_COL3[w]}-Sd",
                 T.TRAY_B_COL1[w], f"{T.TRAY_B_COL1[w]}-1.1Sd")
                for w in T.TRAY_WIDTHS]
        return ("Table 392.22(A) & 392.22(B)(1) allowable fill (in²)\n" +
                _fmt_rows(("W in", "A col1", "A col2", "A col3", "A col4",
                           "B col1", "B col2"), rows))
    if name == "MV (TYPICAL)":
        rows = [(T.size_label(s), T.MV_AMPACITY_TYPICAL["cu"].get(s),
                 T.MV_AMPACITY_TYPICAL["al"].get(s),
                 T.MV_AMPACITY_AIR_TYPICAL["cu"].get(s),
                 T.MV_CABLE_OD_TYPICAL["25kV_133"].get(s))
                for s in T.MV_SIZES]
        return ("TYPICAL MV data - verify with NEC 315.60 / manufacturer\n" +
                _fmt_rows(("Size", "Duct Cu", "Duct Al", "Air Cu",
                           "OD 25kV133"), rows))
    if name == "I-Line busway":
        rows = []
        for r in sorted(T.ILINE_IMPEDANCE["cu"]):
            al = T.ILINE_IMPEDANCE["al"].get(r)
            cu = T.ILINE_IMPEDANCE["cu"][r]
            sc = [T.ILINE_SCCR[(m, t, b)].get(r)
                  for m in ("al", "cu") for t in ("bw_feeder", "bw_plugin")
                  for b in ("std", "high")]
            rows.append((r, *(al[:2] if al else (None, None)), *cu[:2], *sc))
        return ("Schneider Electric I-Line busway, catalog 5600CT9101 "
                "(03/2018)\nTable 5: R / X line-to-neutral, milliohm per "
                "100 ft, 60 Hz, 80 °C.  Table 1: SCCR kA (UL 3-cycle)\n"
                "F = feeder, P = plug-in, H = high short circuit\n" +
                _fmt_rows(("A", "Al R", "Al X", "Cu R", "Cu X", "AlF",
                           "AlFH", "AlP", "AlPH", "CuF", "CuFH", "CuP",
                           "CuPH"), rows))
    return ""


def main():
    root = tk.Tk()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    w, h = min(1320, sw - 40), min(860, sh - 80)
    root.geometry(f"{w}x{h}+{max((sw - w) // 2, 0)}+{max((sh - h) // 3, 0)}")
    root.minsize(min(1000, w), min(640, h))
    App(root, session=True)
    root.mainloop()


if __name__ == "__main__":
    main()
