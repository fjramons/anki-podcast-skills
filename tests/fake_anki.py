"""A tiny AnkiConnect stand-in that serves tests/collection/collection.json, so tests need no Anki."""
import json
import re
import shlex
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

COL = json.loads((Path(__file__).parent / "collection" / "collection.json").read_text(encoding="utf-8"))


def cards():
    out = []
    for i, n in enumerate(COL["notes"]):
        m, s = COL["models"][n["model"]], n["state"]
        count = len(set(re.findall(r"\{\{c(\d+)::", n["fields"].get("Text", "")))) if m.get("cloze") else len(m["templates"])
        for o in range(count):
            due = "due" in s
            out.append({"cardId": 5000 + i * 10 + o, "note": 1000 + i, "ord": o, "deckName": n["deck"], "modelName": n["model"],
                        "fields": {f: {"value": n["fields"].get(f, ""), "order": k} for k, f in enumerate(m["fields"])},
                        "type": 2 if due else 0, "queue": -1 if s.get("suspended") else (2 if due else 0), "due": int(s.get("due", i)),
                        "interval": int(s.get("due", 0)), "factor": s.get("ease", 0), "reps": 1 if due else 0, "lapses": s.get("lapses", 0),
                        "mod": 1, "_tags": n["tags"], "_flag": s.get("flag", 0)})
    return out


def match(c, term):
    if term.startswith("-"):
        return not match(c, term[1:])
    k, _, v = term.partition(":")
    v = v.casefold()
    if k == "deck":
        return c["deckName"].casefold() == v or c["deckName"].casefold().startswith(v + "::") or v == "*"
    if k == "tag":
        rx = re.compile(re.escape(v).replace(r"\*", ".*") + r"(::.*)?$")
        return any(rx.match(t.casefold()) for t in c["_tags"])
    if k == "is":
        return {"due": c["queue"] == 2 and c["due"] <= 0, "suspended": c["queue"] == -1, "new": c["type"] == 0}[v]
    if k == "flag":
        return c["_flag"] == int(v)
    raise ValueError(term)


def answer(action, p):
    cs = cards()
    if action == "version":
        return 6
    if action == "deckNames":
        return sorted({n["deck"] for n in COL["notes"]})
    if action == "getTags":
        return sorted({t for n in COL["notes"] for t in n["tags"]})
    if action == "modelNames":
        return list(COL["models"])
    if action == "modelFieldNames":
        return COL["models"][p["modelName"]]["fields"]
    if action == "modelTemplates":
        return {n: {"Front": f, "Back": b} for n, f, b in COL["models"][p["modelName"]]["templates"]}
    if action == "findCards":
        return [c["cardId"] for c in cs if all(match(c, t) for t in shlex.split(p["query"]))]
    if action == "cardsInfo":
        return [{k: v for k, v in c.items() if k[0] != "_"} for c in cs if c["cardId"] in set(p["cards"])]
    if action == "notesInfo":
        return [{"noteId": 1000 + i, "tags": n["tags"]} for i, n in enumerate(COL["notes"]) if 1000 + i in set(p["notes"])]
    if action == "retrieveMediaFile":
        return COL["media"].get(p["filename"], False)
    raise ValueError(f"unexpected action {action}")          # anything that writes fails the test


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        try:
            res = {"result": answer(req["action"], req.get("params", {})), "error": None}
        except Exception as e:  # noqa: BLE001
            res = {"result": None, "error": str(e)}
        b = json.dumps(res).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


def start():
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}"
