#!/usr/bin/env python3
"""Whole path with the simulated Anki: each skill is copied alone to an empty folder with spaces and accents, then
documents, speech (downloads two voices), episodes and server are checked. Needs uv and a network connection.
With --voices DIR it uses the Piper voices already in that folder instead of downloading them."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import fake_anki  # noqa: E402

SKILLS = Path(__file__).resolve().parent.parent / "plugins" / "anki-skills" / "skills"


def run(*cmd, env):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", env=env)
    if r.returncode:
        raise SystemExit(f"FAILED {cmd}\n{r.stdout}\n{r.stderr}")
    return json.loads(next(x for x in r.stdout.splitlines() if x.startswith("RESULT_OK "))[10:])


def main():
    srv, url = fake_anki.start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp = Path(td).resolve() / "carpeta con ñ"
        for s in ("anki-export", "anki-podcast"):
            shutil.copytree(SKILLS / s, tmp / s, ignore=shutil.ignore_patterns("__pycache__"))
        env = {**os.environ, "ANKI_CONNECT_URL": url, "PIPER_VOICES": sys.argv[2] if sys.argv[1:2] == ["--voices"] else str(tmp / "voices"), "XDG_CONFIG_HOME": str(tmp / "cfg"),
               "APPDATA": str(tmp / "cfg"), "XDG_CACHE_HOME": str(tmp / "cache"), "LOCALAPPDATA": str(tmp / "cache")}
        uv = shutil.which("uv")
        if uv:                                               # keep uv's own folders where they are
            env["UV_CACHE_DIR"] = subprocess.run([uv, "cache", "dir"], capture_output=True, text=True).stdout.strip()
        ex, po = tmp / "anki-export" / "scripts", tmp / "anki-podcast" / "scripts"
        cards = tmp / "cards.json"
        r = run(sys.executable, ex / "anki_cards.py", "fetch", "--query", '"deck:Anki Skills Eval"', "--sort", "tag:tema::,front",
                "--output", cards, "--media-dir", tmp / "assets", env=env)
        assert r["cards"] == 106, r
        for layout in ("cards", "quiz", "table"):
            run(uv, "run", ex / "export_docs.py", cards, "--output", tmp / layout, "--formats", "md,docx,pdf", "--title", "Prueba ñ",
                "--layout", layout, "--group-by", "tag:tema", "--language", "es", "--show", "deck,tags:tema,lapses", "--answer-lines", "1", env=env)
            assert (tmp / f"{layout}.pdf").read_bytes()[:5] == b"%PDF-"
            with zipfile.ZipFile(tmp / f"{layout}.docx") as z:
                assert "París" in z.read("word/document.xml").decode("utf-8")
                assert '<w:pgSz w:w="11906" w:h="16838"/>' in z.read("word/document.xml").decode("utf-8")
                assert b"Aptos" not in z.read("word/theme/theme1.xml")
                assert "<dc:creator></dc:creator>" in z.read("docProps/core.xml").decode("utf-8")
        print("documents ok")
        few = tmp / "few.json"
        run(sys.executable, po / "anki_cards.py", "fetch", "--query", "tag:falso-amigo", "--output", few, env=env)
        r = run(uv, "run", po / "podcast.py", "build", few, "--output", tmp / "pod", "--title", "Vocabulario", "--max-minutes", "0.5",
                "--engine", "builtin", env=env)
        assert r["cards"] == 5 and r["languages"] == ["en", "es"] and len(r["episodes"]) >= 2, r
        assert all(e["minutes"] <= 0.55 for e in r["episodes"]), r
        print("podcast ok", r["episodes"], r["speech"])
        p = subprocess.Popen([uv, "run", str(po / "serve.py"), str(tmp / "pod"), "--host", "127.0.0.1", "--port", "0", "--minutes", "0.1"],
                             stdout=subprocess.PIPE, text=True, encoding="utf-8", env=env)
        page = json.loads(p.stdout.readline().split(" ", 1)[1])["page"]
        assert "Vocabulario" in urllib.request.urlopen(page, timeout=20).read().decode("utf-8")
        assert b"<enclosure" in urllib.request.urlopen(page + "p/feed.xml", timeout=20).read()
        p.wait(60)
        print("server ok")
    srv.shutdown()
    print("END_TO_END_OK")


if __name__ == "__main__":
    main()
