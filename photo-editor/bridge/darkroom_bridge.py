#!/usr/bin/env python3
"""暗房橋接 — let AI assistants and scripts drive the Darkroom window on this computer.

    python bridge/darkroom_bridge.py                start, open Darkroom in the browser
    python bridge/darkroom_bridge.py --stdio        run as an MCP server for Claude Desktop / Claude Code
    python bridge/darkroom_bridge.py --print-config show the settings to paste into Claude Desktop

While it runs:
    http://localhost:8787/                 the app
    http://localhost:8787/mcp              MCP server (Streamable HTTP)
    http://localhost:8787/api/commands     REST: what can be done
    http://localhost:8787/api/run/<name>   REST: do it (POST, JSON)

Python 3.9+, standard library only. Listens on this computer only and refuses requests made by
other websites. Pictures go from the browser window to this program and nowhere else.
"""
import argparse
import base64
import json
import mimetypes
import os
import pathlib
import queue
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.6"
APP_DIR = pathlib.Path(__file__).resolve().parent.parent
PROTOCOLS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
MAX_BODY = 96 * 1024 * 1024
POLL_SECONDS = 20
MAGIC = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"RIFF": "image/webp", b"GIF8": "image/gif"}
SAVE_TYPES = {".png": "png", ".jpg": "jpg", ".jpeg": "jpg", ".webp": "webp"}


def log(*parts):
    print("[darkroom]", *parts, file=sys.stderr, flush=True)


class CommandError(Exception):
    """A problem the caller can fix; its text is shown to them."""


def load_commands():
    """Read the shared list out of commands.js and add the file options only a local program can offer."""
    text = (APP_DIR / "commands.js").read_text(encoding="utf-8")
    commands = json.loads(text.split("/*BEGIN*/", 1)[1].split("/*END*/", 1)[0])
    for c in commands:
        props = c["inputSchema"]["properties"]
        if c["name"] == "open_image":
            props["path"] = {"type": "string", "description": "Picture file on this computer. Use this or data."}
            c["inputSchema"].pop("required", None)
        if c["name"] == "export_image":
            props["path"] = {"type": "string", "description": "Save here (.png, .jpg or .webp) instead of returning the picture"}
            props["overwrite"] = {"type": "boolean", "default": False, "description": "Allow replacing an existing file"}
            c["description"] = "Save the finished picture to a file, or return it when no path is given."
    return commands


# --------------------------------------------------------------------------- the open app window
class Window:
    """Hands commands to the Darkroom page, which collects them by long polling."""

    def __init__(self, url, auto_open):
        self.url, self.auto_open = url, auto_open
        self.jobs, self.waiting = queue.Queue(), {}
        self.client, self.seen, self.opened = None, 0.0, 0.0
        self.lock = threading.Lock()

    @property
    def connected(self):
        return self.client is not None and time.time() - self.seen < POLL_SECONDS + 10

    def attach(self, client):
        with self.lock:
            self.client, self.seen = client, time.time()
        log("window connected")

    def next_job(self, client):
        """The next command for this window, None if there is none yet, False if another window took over."""
        end = time.time() + POLL_SECONDS
        while time.time() < end:
            if client != self.client:
                return False
            self.seen = time.time()
            try:
                job = self.jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            if job["id"] in self.waiting:  # skip commands whose caller gave up
                return job
        return None

    def finish(self, job_id, reply):
        slot = self.waiting.get(job_id)
        if slot:
            slot.put(reply)

    def run(self, name, args, timeout=180):
        if not self.connected:
            if self.auto_open and time.time() - self.opened > 30:
                self.opened = time.time()
                webbrowser.open(self.url)
            end = time.time() + 25
            while not self.connected and time.time() < end:
                time.sleep(0.2)
            if not self.connected:
                raise CommandError(f"Darkroom is not open. Open {self.url} in a browser and try again.")
        job_id, slot = uuid.uuid4().hex, queue.Queue()
        self.waiting[job_id] = slot
        self.jobs.put({"id": job_id, "name": name, "args": args})
        try:
            reply = slot.get(timeout=timeout)
        except queue.Empty:
            raise CommandError("Darkroom did not answer in time. Is its window still open and in front?") from None
        finally:
            self.waiting.pop(job_id, None)
        if "error" in reply:
            raise CommandError(str(reply["error"]))
        return reply["result"]


# --------------------------------------------------------------------------- commands with file paths
def read_picture(path):
    p = pathlib.Path(path).expanduser()
    if not p.is_file():
        raise CommandError(f"no such file: {p}")
    if p.stat().st_size > MAX_BODY // 2:
        raise CommandError("the file is larger than 48 MB")
    raw = p.read_bytes()
    if not any(raw.startswith(m) for m in MAGIC):
        raise CommandError("only PNG, JPEG, WebP and GIF pictures can be opened")
    return p, base64.b64encode(raw).decode()


class Darkroom:
    def __init__(self, window):
        self.window, self.commands = window, load_commands()

    def call(self, name, args):
        """→ (data, image or None)"""
        if not any(c["name"] == name for c in self.commands):
            raise CommandError(f"unknown command {name!r}")
        if not isinstance(args, dict):
            raise CommandError("arguments must be a JSON object")
        args = dict(args)
        target = None
        if name == "open_image":
            path = args.pop("path", None)
            if path and args.get("data"):
                raise CommandError("give path or data, not both")
            if path:
                p, args["data"] = read_picture(path)
                args.setdefault("name", p.name)
            elif not args.get("data"):
                raise CommandError("give path (a picture on this computer) or data (base64)")
        if name == "export_image":
            path, overwrite = args.pop("path", None), args.pop("overwrite", False)
            if path:
                target = pathlib.Path(path).expanduser().resolve()
                kind = SAVE_TYPES.get(target.suffix.lower())
                if not kind:
                    raise CommandError("the file name must end in .png, .jpg or .webp")
                if args.setdefault("format", kind) != kind:
                    raise CommandError(f"format {args['format']} does not match the file name")
                if target.exists() and not overwrite:
                    raise CommandError(f"{target} already exists; pass overwrite: true to replace it")
                if not target.parent.is_dir():
                    raise CommandError(f"no such folder: {target.parent}")
        result = dict(self.window.run(name, args))
        image = result.pop("image", None)
        if target:
            raw = base64.b64decode(image["data"])
            target.write_bytes(raw)
            result.update(saved=str(target), bytes=len(raw))
            image = None
        return result, image


# --------------------------------------------------------------------------- MCP
class Mcp:
    def __init__(self, darkroom):
        self.darkroom = darkroom

    def tools(self):
        return [{
            "name": c["name"], "title": c["title"], "description": c["description"], "inputSchema": c["inputSchema"],
            "annotations": {"title": c["title"], "readOnlyHint": bool(c.get("read")) and c["name"] != "export_image",
                            "destructiveHint": c["name"] in ("open_image", "new_canvas"), "openWorldHint": False},
        } for c in self.darkroom.commands]

    def handle(self, msg):
        """One JSON-RPC message → its reply, or None for notifications."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "not a JSON-RPC 2.0 message"}}
        if "id" not in msg or "method" not in msg:
            return None
        method, params = msg["method"], msg.get("params") or {}
        ok = lambda result: {"jsonrpc": "2.0", "id": msg["id"], "result": result}
        fail = lambda code, text: {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": code, "message": text}}
        if method == "initialize":
            wanted = params.get("protocolVersion")
            return ok({
                "protocolVersion": wanted if wanted in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "darkroom", "title": "暗房 Darkroom", "version": VERSION},
                "instructions": "Edits the picture open in the user's Darkroom window; they watch every step and can undo it. "
                                "Call get_state first, and get_preview after a change to check how it looks. "
                                "Opening a picture replaces the open one, so ask first if can_undo is true.",
            })
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": self.tools()})
        if method == "tools/call":
            name = params.get("name")
            if not any(c["name"] == name for c in self.darkroom.commands):
                return fail(-32602, f"unknown tool: {name}")
            try:
                data, image = self.darkroom.call(name, params.get("arguments") or {})
            except CommandError as e:
                return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
            content = [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]
            if image:
                content.append({"type": "image", "data": image["data"], "mimeType": image["mimeType"]})
            return ok({"content": content})
        return fail(-32601, f"method not found: {method}")


# --------------------------------------------------------------------------- calls to outside services
class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the user's key to another address, so report it instead of following."""

    def redirect_request(self, *args, **kwargs):
        return None


OUTSIDE = urllib.request.build_opener(NoRedirect)


def outside_call(spec):
    """Forward one request for the page, which cannot reach most services itself (CORS)."""
    url = str(spec.get("url", ""))
    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        raise CommandError("the address must start with http:// or https://")
    body = base64.b64decode(spec["body"]) if spec.get("body") else None
    req = urllib.request.Request(url, data=body, method=spec.get("method", "POST"), headers=dict(spec.get("headers") or {}))
    try:
        res = OUTSIDE.open(req, timeout=120)
    except urllib.error.HTTPError as e:
        res = e
    except (urllib.error.URLError, OSError) as e:
        raise CommandError(f"cannot reach {urllib.parse.urlsplit(url).netloc}: {getattr(e, 'reason', e)}") from None
    with res:
        if "text/event-stream" in (res.headers.get("Content-Type") or "") and spec.get("until_id") is not None:
            raw = read_until_reply(res, spec["until_id"])
        else:
            raw = res.read(MAX_BODY + 1)
        if len(raw) > MAX_BODY:
            raise CommandError("the answer is too large")
        return {"status": res.status, "headers": {k.lower(): v for k, v in res.headers.items()}, "body": base64.b64encode(raw).decode()}


def read_until_reply(res, reply_id):
    """An MCP server may keep its event stream open; stop at the reply we are waiting for."""
    out, data = b"", b""
    while len(out) <= MAX_BODY:
        line = res.readline()
        if not line:
            break
        out += line
        if line.startswith(b"data:"):
            data += line[5:].strip()
        elif not line.strip():
            try:
                if json.loads(data or b"null").get("id") == reply_id:
                    break
            except (ValueError, AttributeError):
                pass
            data = b""
    return out


# --------------------------------------------------------------------------- HTTP
def make_handler(port, window, darkroom, mcp):
    hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
    origins = {f"http://{h}" for h in hosts}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "Darkroom/" + VERSION

        def log_message(self, *args):
            pass

        def allowed(self):
            # Host stops DNS-rebinding pages, Origin and Sec-Fetch-Site stop ordinary cross-site requests
            origin = self.headers.get("Origin")
            return (self.headers.get("Host") in hosts and (origin is None or origin in origins)
                    and self.headers.get("Sec-Fetch-Site", "none") in ("none", "same-origin"))

        def send(self, status, body=b"", kind="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self):
            path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            if not self.allowed():
                return self.send(403, {"error": "only this computer may use the bridge"})
            if path == "/api/status":
                return self.send(200, {"darkroom": VERSION, "window_connected": window.connected})
            if path == "/api/commands":
                return self.send(200, darkroom.commands)
            if path == "/mcp":
                return self.send(405, {"error": "use POST"})
            file = (APP_DIR / (path.lstrip("/") or "index.html")).resolve()
            inside = APP_DIR in file.parents and not any(part.startswith(".") or part == "bridge" for part in file.relative_to(APP_DIR).parts)
            if not inside or not file.is_file():
                return self.send(404, {"error": "not found"})
            kind = {".js": "text/javascript", ".webmanifest": "application/manifest+json", ".onnx": "application/octet-stream"}.get(file.suffix)
            self.send(200, file.read_bytes(), kind or mimetypes.guess_type(file.name)[0] or "application/octet-stream")

        do_HEAD = do_GET

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if not self.allowed() or size > MAX_BODY:
                self.close_connection = True  # the body stays unread
                return self.send(413 if size > MAX_BODY else 403, {"error": "refused"})
            raw = self.rfile.read(size)
            if "application/json" not in (self.headers.get("Content-Type") or ""):
                return self.send(415, {"error": "send Content-Type: application/json"})
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                return self.send(400, {"error": "the body is not valid JSON"})
            path = urllib.parse.urlsplit(self.path).path
            try:
                if path == "/mcp":
                    replies = [r for r in map(mcp.handle, body if isinstance(body, list) else [body]) if r]
                    if not replies:
                        return self.send(202)
                    return self.send(200, replies if isinstance(body, list) else replies[0])
                if path.startswith("/api/run/"):
                    data, image = darkroom.call(path[len("/api/run/"):], body)
                    if image and "image/" in (self.headers.get("Accept") or ""):
                        return self.send(200, base64.b64decode(image["data"]), image["mimeType"])
                    return self.send(200, {**data, "image": image} if image else data)
                if path == "/bridge/hello":
                    window.attach(str(body["client"]))
                    return self.send(200, {"version": VERSION, "url": window.url})
                if path == "/bridge/next":
                    job = window.next_job(str(body["client"]))
                    return self.send(409 if job is False else 200, job or {})
                if path == "/bridge/result":
                    window.finish(body.get("id"), body)
                    return self.send(200, {})
                if path == "/bridge/proxy":
                    return self.send(200, outside_call(body))
                self.send(404, {"error": "not found"})
            except CommandError as e:
                self.send(422, {"error": str(e)})
            except (KeyError, TypeError, ValueError) as e:
                self.send(400, {"error": f"bad request: {e}"})

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows this flag would let two programs share the port

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


def serve(port, auto_open):
    """Start the HTTP side. Raises OSError when the port is taken."""
    window = Window(f"http://localhost:{port}/", auto_open)
    darkroom = Darkroom(window)
    mcp = Mcp(darkroom)
    server = Server(("127.0.0.1", port), make_handler(port, window, darkroom, mcp))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return mcp


def running_bridge(port):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/api/status", timeout=3) as r:
            return "darkroom" in json.load(r)
    except (OSError, ValueError):
        return False


def forward(port, msg):
    """Hand a message to the bridge that already owns the port."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}/mcp", json.dumps(msg).encode(), {"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=240) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def stdio(port, auto_open):
    # keep the real stdout for MCP; anything else that prints (such as a starting browser) goes to stderr
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    lines = open(0, encoding="utf-8", closefd=False)
    local = None

    def answer(msg):
        nonlocal local
        for _ in range(2):
            if local:
                return local.handle(msg)
            try:
                local = serve(port, auto_open)
            except OSError:
                if not running_bridge(port):
                    raise CommandError(f"port {port} is used by another program; choose one with --port") from None
                try:
                    return forward(port, msg)
                except OSError:
                    continue  # it just quit: take over
        raise CommandError("the bridge could not start")

    for line in lines:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not valid JSON"}}
        else:
            try:
                reply = answer(msg)
            except (CommandError, OSError) as e:
                reply = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32000, "message": str(e)}} if isinstance(msg, dict) and "id" in msg else None
        if reply is not None:
            out.write(json.dumps(reply, ensure_ascii=False) + "\n")
            out.flush()


def main():
    ap = argparse.ArgumentParser(description="Let AI assistants and scripts drive Darkroom (MCP + REST).")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--stdio", action="store_true", help="run as an MCP server over stdin/stdout")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    ap.add_argument("--print-config", action="store_true", help="show the Claude Desktop settings and quit")
    a = ap.parse_args()
    if a.print_config:
        args = [str(pathlib.Path(__file__).resolve()), "--stdio"] + (["--port", str(a.port)] if a.port != 8787 else [])
        print(json.dumps({"mcpServers": {"darkroom": {"command": sys.executable, "args": args}}}, indent=2, ensure_ascii=False))
        return
    if a.stdio:
        return stdio(a.port, not a.no_open)
    url = f"http://localhost:{a.port}/"
    try:
        serve(a.port, not a.no_open)
    except OSError:
        if not running_bridge(a.port):
            sys.exit(f"port {a.port} is used by another program; choose one with --port")
        print(f"The bridge is already running: {url}")
        return
    print(f"暗房 Darkroom：{url}\nMCP：{url}mcp\nREST：{url}api/commands\nCtrl+C 結束", flush=True)
    if not a.no_open:
        webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
