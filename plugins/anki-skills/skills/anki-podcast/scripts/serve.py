#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = ["numpy>=1.24,<3", "segno>=1.6,<2"]
# ///
"""Offer finished podcasts to a phone on the same Wi-Fi: a page with a QR code, an RSS feed and the MP3 files.

  uv run serve.py DIR [--port 8787] [--minutes 120] [--host IP]

DIR is a podcast folder (it has podcast.json) or a folder with several of them. Read-only, plain HTTP, only on the
local network address, under a random path, and it stops by itself after --minutes without requests.
Prints READY {json} with the page address, then waits. Nothing is uploaded anywhere.
"""
import argparse
import html
import json
import os
import re
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from podcast import feed_xml, user_dir  # noqa: E402

TEXT = {
    "es": {"scan": "Escanea este código con la cámara del móvil, conectado a la misma Wi-Fi",
           "ap": "AntennaPod abre primero una vista previa: pulsa <b>Suscribirse</b> en esa pantalla. Hasta entonces puedes oír episodios, pero el podcast no queda guardado.",
           "copy": "Si el botón no abre tu app, añade esta dirección como podcast por RSS o URL:", "files": "Episodios",
           "iphone": "Acepta seguir el programa y búscalo en Biblioteca. Si no aparece, comprueba que Podcasts tenga permiso en Ajustes &gt; Privacidad y seguridad &gt; Red local. "
                     "También puedes tocar un episodio para oírlo aquí, o mantener pulsado el enlace y elegir «Descargar archivo enlazado».",
           "note": "Las apps que leen los feeds desde sus propios servidores (Pocket Casts, Overcast, Spotify…) no pueden ver esta dirección. "
                   "Descarga los episodios mientras el ordenador esté encendido y sirviendo.", "min": "min",
           "https": "Si Apple Podcasts muestra la dirección con http, cámbiala por esta:"},
    "en": {"scan": "Scan this code with your phone's camera, on the same Wi-Fi",
           "ap": "AntennaPod opens a preview first: press <b>Subscribe</b> on that screen. Until then you can play episodes, but the podcast is not saved.",
           "copy": "If the button does not open your app, add this address as a podcast by RSS or URL:", "files": "Episodes",
           "iphone": "Accept to follow the show and look for it in Library. If it is not there, check that Podcasts is allowed in Settings &gt; Privacy &amp; Security &gt; Local Network. "
                     "You can also tap an episode to play it here, or hold the link and choose “Download Linked File”.",
           "note": "Apps that read feeds from their own servers (Pocket Casts, Overcast, Spotify…) cannot see this address. "
                   "Download the episodes while the computer is on and serving.", "min": "min",
           "https": "If Apple Podcasts shows the address with http, replace it with this one:"}}
CSS = """body{font:17px/1.5 system-ui,sans-serif;margin:0 auto;padding:1.2rem;max-width:40rem;color:#1b2733;background:#f7f9fc}
h1{font-size:1.4rem}section{background:#fff;border:1px solid #d9e1ea;border-radius:12px;padding:1rem 1.2rem;margin:1rem 0}
a.b{display:block;text-align:center;background:#1f3a5f;color:#fff;text-decoration:none;border-radius:10px;padding:.8rem;margin:.5rem 0}
code{word-break:break-all;background:#eef2f7;padding:.2rem .4rem;border-radius:6px;user-select:all}li{margin:.6rem 0}
.qr{text-align:center}.qr svg{width:min(70vw,260px);height:auto}small{color:#54657a}@media(max-width:600px){.qr{display:none}}
@media(prefers-color-scheme:dark){body{background:#121a23;color:#e6edf5}section{background:#1b2632;border-color:#2f3e4e}code{background:#263442}
a{color:#9cc4ef}a.b{background:#3b6ea5}small{color:#9fb0c2}.qr svg{background:#fff;border-radius:8px}}"""


def fail(msg, code=1):
    print(f"[serve] ERROR: {msg}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))                       # sends nothing: it only asks for the outgoing address
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def token_for(root):
    """Same random path every time for the same folder, so subscriptions survive a restart."""
    f = user_dir("config") / "served.json"
    try:
        known = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    if str(root) not in known:
        known[str(root)] = secrets.token_urlsafe(9)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(known, indent=1) + "\n", encoding="utf-8")
        if os.name == "posix":
            f.chmod(0o600)
    return known[str(root)]


def podcasts(root):
    """{url id: (folder, podcast.json)}; read again on every request, so new episodes show up."""
    out = {}
    for d in [root] if (root / "podcast.json").is_file() else sorted(p for p in root.iterdir() if (p / "podcast.json").is_file()):
        try:
            out[str(len(out) + 1) if d != root else "p"] = (d, json.loads((d / "podcast.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "podcast", ""

    def log_message(self, fmt, *args):
        ua = self.headers.get("User-Agent", "") if getattr(self, "headers", None) else ""
        kind = next((k for k in ("AntennaPod", "Podcasts", "iPhone", "iPad", "Android") if k.lower() in ua.lower()), "other")
        print(f"[serve] {kind}: {self.command or '?'} {unquote(getattr(self, 'path', '(not HTTP)')).replace(self.server.token, '…')} {args[1] if len(args) > 1 else ''}", file=sys.stderr, flush=True)

    def body(self, status, data, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        s = self.server
        parts = unquote(self.path.split("?", 1)[0]).strip("/").split("/")
        if not secrets.compare_digest(parts[0].encode(), s.token.encode()):
            return self.body(404, b"Not found", "text/plain")
        s.last = time.time()
        shows = podcasts(s.root)
        if len(parts) == 1:
            return self.body(200, self.page(shows).encode(), "text/html; charset=utf-8")
        if len(parts) == 3 and parts[1] in shows:
            folder, show = shows[parts[1]]
            if parts[2] == "feed.xml":
                return self.body(200, feed_xml(show, f"{s.base}/{parts[1]}").encode(), "application/rss+xml; charset=utf-8")
            allowed = {Path(e["file"]).name: "audio/mpeg" for e in show["episodes"]} | {"cover.jpg": "image/jpeg"}
            if parts[2] in allowed and (folder / parts[2]).is_file():     # only what the podcast lists
                return self.file(folder / parts[2], allowed[parts[2]])
        self.body(404, b"Not found", "text/plain")

    def file(self, path, ctype):
        size, start, status = path.stat().st_size, 0, 200
        end = size - 1
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and (m[1] or m[2]):                              # iPhones only play audio from servers with ranges
            start = int(m[1]) if m[1] else max(0, size - int(m[2]))
            end = min(int(m[2]), size - 1) if m[1] and m[2] else size - 1
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        left = end - start + 1
        try:
            with path.open("rb") as f:
                f.seek(start)
                while left and (chunk := f.read(min(1 << 17, left))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
                    self.server.last = time.time()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def page(self, shows):
        s = self.server
        es = self.headers.get("Accept-Language", "").lower().startswith("es")
        t = TEXT["es" if es else "en"]
        ua = self.headers.get("User-Agent", "")
        apple, android, secure = "iPhone" in ua or "iPad" in ua, "Android" in ua, s.base.startswith("https://")
        out = [f'<!doctype html><html lang="{"es" if es else "en"}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
               f'<meta name="referrer" content="no-referrer"><title>Podcast</title><style>{CSS}</style>',
               f'<div class="qr">{s.qr}<p>{t["scan"]}</p></div>']
        for pid, (_, show) in shows.items():
            feed = f"{s.base}/{pid}/feed.xml"
            bare = feed.split("://", 1)[1]
            out.append(f"<section><h1>{html.escape(show['title'])}</h1>")
            # A computer, or a phone that asks for the desktop site, gets the steps for both
            if not apple:
                out.append(f'<h2>Android</h2><a class="b" href="antennapod-subscribe://{bare}">AntennaPod</a><p>{t["ap"]}</p>'
                           f"<p>{t['copy']}<br><code>{feed}</code></p>")
            if not android:
                out.append(f'<h2>iPhone</h2><a class="b" href="podcast://{bare}">Apple Podcasts</a><p>{t["iphone"]}</p>'
                           + (f"<p>{t['https']} <code>{feed}</code></p>" if secure else ""))
            out.append(f"<h2>{t['files']}</h2><ul>")
            for e in show["episodes"]:
                url = f"{s.base}/{pid}/{quote(e['file'])}"
                out.append(f'<li><a href="{url}" download>{html.escape(e["title"])}</a> <small>{round(e["seconds"] / 60)} {t["min"]}, {e["bytes"] / 1e6:.0f} MB</small></li>')
            out.append("</ul></section>")
        return "".join(out + [f"<p><small>{t['note']}</small></p></html>"])


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):   # phones cut connections all the time
            super().handle_error(request, client_address)


def main():
    for x in (sys.stdout, sys.stderr):
        x.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--host", help="local address to use (default: the one of the main network)")
    ap.add_argument("--base-url", help="https address of a private proxy, such as Tailscale Serve, in front of this server; "
                                       "it then listens only on this computer")
    ap.add_argument("--minutes", type=float, default=120, help="stop after this time without requests")
    a = ap.parse_args()
    root = a.folder.expanduser().resolve()
    if not root.is_dir() or not podcasts(root):
        fail(f"no podcast in {root}: build one first", 2)
    if a.base_url and not a.base_url.startswith("https://"):
        fail("--base-url must start with https://", 2)
    host = a.host or ("127.0.0.1" if a.base_url else lan_ip())
    try:
        srv = Server((host, a.port), Handler)
    except OSError as e:
        fail(f"cannot listen on port {a.port} ({e}). Is it already being served? Otherwise use another --port")
    import io
    import segno
    srv.root, srv.token, srv.last = root, token_for(root), time.time()
    srv.base = f"{a.base_url.rstrip('/') if a.base_url else f'http://{host}:{srv.server_address[1]}'}/{srv.token}"
    buf = io.BytesIO()
    segno.make(srv.base + "/", error="m").save(buf, kind="svg", scale=6, border=3, xmldecl=False, svgns=False, omitsize=True)
    srv.qr = buf.getvalue().decode()

    def watch():
        while time.time() - srv.last < a.minutes * 60:
            time.sleep(min(5, a.minutes * 60))
        print("[serve] no requests for a while: stopping", file=sys.stderr, flush=True)
        srv.shutdown()
    threading.Thread(target=watch, daemon=True).start()
    print("READY " + json.dumps({"page": srv.base + "/", "podcasts": len(podcasts(root)), "stops_after_idle_minutes": a.minutes}), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
