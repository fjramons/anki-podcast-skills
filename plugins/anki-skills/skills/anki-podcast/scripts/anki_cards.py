#!/usr/bin/env python3
"""Read cards from Anki (AnkiConnect, API v6) and write a clean cards.json. Read-only, stdlib only.

  anki_cards.py check                                   # is Anki reachable? last line STATUS ...
  anki_cards.py overview                                # decks, tags, note types and their fields (JSON)
  anki_cards.py fetch --query 'deck:X tag:Y' --dry-run  # how many, and a sample
  anki_cards.py fetch --query '...' --sort deck,-lapses --output cards.json [--media-dir assets]
  anki_cards.py from-raw raw.json --output cards.json   # [{front, back, deck, tags}] fetched by other means

Sort keys (comma separated, '-' in front = descending): deck, created, modified, due, difficulty
(lowest ease first), interval, lapses, reps, front, tag, tag:PREFIX, field:NAME, random (see --seed).
By default there is one entry per note, so reversed notes are not repeated; --per-card keeps them all.
Environment: ANKI_CONNECT_URL (default http://127.0.0.1:8765), ANKI_CONNECT_KEY.
Last line on success: RESULT_OK {json}. Exit codes: 0 ok, 1 failed, 2 usage, 5 Anki not reachable.

This file is shipped identical in every skill that needs it, so each skill can be installed alone.
"""
import argparse
import base64
import html
import json
import os
import random
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

URL = os.environ.get("ANKI_CONNECT_URL", "http://127.0.0.1:8765")
# The only actions this script may call: none of them changes the collection.
READ_ONLY = {"version", "deckNames", "getTags", "modelNames", "modelFieldNames", "modelTemplates",
             "findCards", "cardsInfo", "notesInfo", "retrieveMediaFile", "multi"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".avif"}
BLANK = "[…]"


def fail(msg, code=1):
    print(f"[anki_cards] ERROR: {msg}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def warn(msg):
    print(f"[anki_cards] WARNING: {msg}", file=sys.stderr, flush=True)


# ------------------------------------------------------------------ AnkiConnect
def call(action, **params):
    if action not in READ_ONLY:
        raise ValueError(f"action not allowed: {action}")
    body = {"action": action, "version": 6, "params": params}
    if os.environ.get("ANKI_CONNECT_KEY"):
        body["key"] = os.environ["ANKI_CONNECT_KEY"]
    req = urllib.request.Request(URL, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
    try:
        # no system proxy: AnkiConnect is local
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=120) as r:
            res = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        fail(f"cannot reach AnkiConnect at {URL} ({e}). Open Anki and check that the AnkiConnect add-on "
             "(code 2055492159) is installed.", 5)
    if res.get("error"):
        fail(f"AnkiConnect, {action}: {res['error']}")
    return res["result"]


def batches(items, size=250):
    for i in range(0, len(items), size):
        yield items[i:i + size]


# ------------------------------------------------------------------ cloze
CLOZE_OPEN = re.compile(r"\{\{c([\d,]+)::", re.I)


def cloze(src, hide, bold=True):
    """Resolve {{cN::text::hint}} (nesting allowed). `hide`: None = reveal all, 'all', or a set of numbers."""
    out, pos = [], 0
    while True:
        m = CLOZE_OPEN.search(src, pos)
        if not m:
            return "".join(out) + src[pos:]
        out.append(src[pos:m.start()])
        depth, i, start = 1, m.end(), m.end()
        braces = 0                                          # single braces inside, e.g. \frac{a}{b}
        while i < len(src) and depth:
            if CLOZE_OPEN.match(src, i):
                depth, i = depth + 1, CLOZE_OPEN.match(src, i).end()
            elif src[i] == "{":
                braces, i = braces + 1, i + 1
            elif src[i] == "}" and braces:
                braces, i = braces - 1, i + 1
            elif src.startswith("}}", i):
                depth, i = depth - 1, i + 2
            else:
                i += 1
        if depth:                                           # unbalanced: leave it as it is
            return "".join(out) + src[m.start():]
        inner = src[start:i - 2]
        text, hint = _split_hint(inner)
        numbers = {int(n) for n in m.group(1).split(",") if n}
        if hide == "all" or (hide and numbers & hide):
            out.append(f"[{hint}]" if hint else BLANK)
        else:
            shown = cloze(text, hide, bold)
            before = "".join(out)
            in_math = before.count("\\(") > before.count("\\)") or before.count("\\[") > before.count("\\]")
            mark = bold and not in_math and (hide is None or hide == "all")
            out.append(f"<b>{shown}</b>" if mark else shown)
        pos = i


def _split_hint(inner):
    """Split 'text::hint' at the last '::' that is not inside a nested cloze."""
    depth, i, cut = 0, 0, None
    while i < len(inner):
        m = CLOZE_OPEN.match(inner, i)
        if m:
            depth, i = depth + 1, m.end()
        elif inner.startswith("}}", i) and depth:
            depth, i = depth - 1, i + 2
        elif inner.startswith("::", i) and not depth:
            cut, i = i, i + 2
        else:
            i += 1
    return (inner, "") if cut is None else (inner[:cut], inner[cut + 2:])


# ------------------------------------------------------------------ HTML -> Markdown and plain text
MATH = re.compile(r"\\\((?P<i>.+?)\\\)|\\\[(?P<d>.+?)\\\]|\[\$\](?P<li>.+?)\[/\$\]|\[\$\$\](?P<ld>.+?)\[/\$\$\]"
                  r"|\[latex\](?P<l>.+?)\[/latex\]", re.S | re.I)
SOUND = re.compile(r"\[sound:([^\]]+)\]|\[anki:play:[^\]]*\]", re.I)
TOKEN = re.compile("\ue000(\\d+)\ue001")
BLOCK = {"div", "p", "section", "article", "blockquote", "center", "dl", "dt", "dd", "h1", "h2", "h3", "h4", "h5", "h6"}


def md_escape(s):
    s = re.sub(r"([\\`*\[\]<>$~^|])", r"\\\1", s)
    return re.sub(r"(?<!\w)_|_(?!\w)", r"\\_", s)            # snake_case needs no escaping


class Converter(HTMLParser):
    """One pass that produces Markdown (`md`) and speakable plain text (`text`), plus content flags."""

    def __init__(self, tokens):
        super().__init__(convert_charrefs=True)
        self.tokens = tokens                                # formulas taken out before parsing
        self.md, self.tx = [], []
        self.flags, self.images = set(), []
        self.lists, self.skip, self.pre = [], 0, None
        self.table, self.row, self.cell = None, None, None
        self.script = None

    def put(self, md, tx=None):
        self.md.append(md)
        self.tx.append(md if tx is None else tx)

    def newline(self, n=1):
        if self.cell is not None:
            self.put(" ")
        else:
            self.put("\n" * n)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("style", "script"):
            self.skip += 1
        elif tag == "br":
            if self.pre is not None:
                self.pre.append("\n")
            elif self.cell is not None:
                self.put(" ")
            else:
                self.put("\\\n", "\n")
        elif tag in ("b", "strong"):
            self.put("\ue010", "")
        elif tag in ("i", "em"):
            self.put("\ue011", "")
        elif tag == "code" and self.pre is None:
            self.put("\ue012", "")
        elif tag == "pre":
            self.pre = []
        elif tag in ("sup", "sub"):
            self.script = (tag, len(self.md), len(self.tx))
        elif tag in ("ul", "ol"):
            self.lists.append([tag, 0])
            if len(self.lists) == 1:
                self.newline(2)
        elif tag == "li":
            if not self.lists:
                self.lists.append(["ul", 0])
            self.lists[-1][1] += 1
            mark = "-" if self.lists[-1][0] == "ul" else f"{self.lists[-1][1]}\ue030"
            self.put("\n" + "    " * (len(self.lists) - 1) + mark + " ", "\n")
        elif tag == "table":
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = (len(self.md), len(self.tx))
        elif tag == "img":
            self.image(a)
        elif tag == "hr":
            self.newline(2)
        elif tag in BLOCK:
            self.newline(2 if tag != "div" else 1)

    def image(self, a):
        self.flags.add("image")
        src, alt = urllib.parse.unquote(a.get("src") or ""), (a.get("alt") or "").strip()
        if re.match(r"(?i)[a-z][a-z0-9+.-]*:", src) or not src:   # remote or embedded: never fetched
            self.put(f"({md_escape(alt or 'image')})", alt)
            return
        self.images.append(src)
        self.put(f"\ue020{len(self.images) - 1}\ue021{md_escape(alt)}\ue022", alt)

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("b", "strong"):
            self.put("\ue010", "")
        elif tag in ("i", "em"):
            self.put("\ue011", "")
        elif tag == "code" and self.pre is None:
            self.put("\ue012", "")
        elif tag == "pre" and self.pre is not None:
            code = "".join(self.pre).strip("\n")
            self.pre = None
            self.flags.add("code")
            if self.cell is not None:
                self.put(md_escape(" ".join(code.split())), code)
            else:
                fence = "`" * max(3, 1 + max((len(x) for x in re.findall(r"`+", code)), default=0))
                self.put(f"\n\n{fence}\n{code}\n{fence}\n\n", "\n" + code + "\n")
        elif tag in ("sup", "sub") and self.script and self.script[0] == tag:
            _, i, j = self.script
            md, tx = "".join(self.md[i:]).strip(), "".join(self.tx[j:]).strip()
            del self.md[i:], self.tx[j:]
            self.script = None
            if md:
                c = "^" if tag == "sup" else "~"
                spoken = tx
                if tag == "sup":
                    spoken = {"2": "²", "3": "³"}.get(tx, "^" + tx)
                    if spoken.startswith("^"):
                        self.flags.add("math")
                self.put(c + md.replace(" ", "\\ ") + c, spoken)
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
            if not self.lists:
                self.newline(2)
        elif tag in ("td", "th") and self.cell is not None:
            i, j = self.cell
            self.row.append((" ".join("".join(self.md[i:]).split()), " ".join("".join(self.tx[j:]).split())))
            del self.md[i:], self.tx[j:]
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            rows, self.table = self.table, None
            if rows:
                self.flags.add("table")
                w = max(len(r) for r in rows)
                line = [("| " + " | ".join([c[0] for c in r] + [""] * (w - len(r))) + " |") for r in rows]
                line.insert(1, "|" + " --- |" * w)
                self.put("\n\n" + "\n".join(line) + "\n\n",
                         "\n" + "\n".join(", ".join(c[1] for c in r if c[1]) + "." for r in rows) + "\n")
        elif tag in BLOCK:
            self.newline(2 if tag != "div" else 1)

    def handle_data(self, data):
        if self.skip:
            return
        if self.pre is not None:
            self.pre.append(TOKEN.sub(lambda m: self.tokens[int(m.group(1))][2], data))
            return
        if self.table is not None and self.cell is None:
            return
        pos = 0
        for m in TOKEN.finditer(data):
            self.plain(data[pos:m.start()])
            tex, display, _ = self.tokens[int(m.group(1))]
            self.flags.add("math")
            tex = " ".join(tex.split())
            self.put(f"\n\n$${tex}$$\n\n" if display and self.cell is None else f"${tex}$", f" {tex} ")
            pos = m.end()
        self.plain(data[pos:])

    def plain(self, s):
        s = re.sub(r"[ \t\r\n\xa0]+", " ", s)
        if s:
            self.put(md_escape(s), s)


def _emphasis(md):
    """Turn emphasis marks into Markdown, moving spaces out and dropping empty pairs."""
    for mark, sign in (("\ue010", "**"), ("\ue011", "_"), ("\ue012", "`")):
        def fix(m, sign=sign):
            inner = m.group(1)
            core = inner.strip()
            if not core:
                return inner
            if sign == "`":
                core = re.sub(r"\\(.)", r"\1", re.sub("[\ue010\ue011]", "", core))
                tick = "``" if "`" in core else "`"
                core = f"{tick} {core} {tick}" if tick == "``" else f"`{core}`"
            else:
                core = "\n".join(f"{sign}{x}{sign}" if x.strip() else x for x in core.split("\n")) \
                    if "\n" in core else sign + core + sign
            lead, trail = inner[:len(inner) - len(inner.lstrip())], inner[len(inner.rstrip()):]
            return lead + core + trail
        md = re.sub(f"{mark}([^{mark}]*){mark}", fix, md).replace(mark, "")
    return md


def convert(src):
    """HTML of a field -> {'md', 'text', 'flags', 'images'}."""
    tokens, sounds = [], []

    def sound(m):
        sounds.append(m.group(1) or "tts")
        return " "

    def math(m):
        d = m.groupdict()
        tex = next(v for v in d.values() if v is not None)
        tex = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "\n", tex)))
        tokens.append((tex, bool(d["d"] or d["ld"]), html.unescape(re.sub(r"<[^>]+>", "", m.group(0)))))
        return f"\ue000{len(tokens) - 1}\ue001"

    src = re.sub("[\ue000-\ue0ff]", "", src or "")
    src = MATH.sub(math, SOUND.sub(sound, src))
    p = Converter(tokens)
    p.feed(src)
    p.close()
    md = _emphasis("".join(p.md))
    # tidy up outside fenced code
    parts = re.split(r"(\n```+\n.*?\n```+\n)", md, flags=re.S)
    for i in range(0, len(parts), 2):
        s = re.sub(r"[ \t]+\n", "\n", parts[i])
        s = re.sub(r"\n[ ](?=\S)", "\n", s)
        s = re.sub(r"(?:\\\n)+(?=\n|$)", "\n", s)            # a hard break before a blank line is noise
        # text that would start a heading or a list by accident, e.g. an answer that is just "1492."
        s = re.sub(r"(?m)^(\d+)([.)])(?=\s|$)", r"\1\\\2", s)
        s = re.sub(r"(?m)^(#{1,6})(?=\s|$)", r"\\\1", s).replace("\ue030", ".")
        parts[i] = re.sub(r"\n{3,}", "\n\n", s)
    md = re.sub(r"(?:\\\n?)+$", "", re.sub(r"\n{3,}", "\n\n", "".join(parts)).strip()).strip()
    text = "\n".join(" ".join(x.split()) for x in "".join(p.tx).split("\n"))
    text = re.sub(r"\n{2,}", "\n", text).strip()
    if sounds:
        p.flags.add("sound")
    return {"md": md, "text": text, "flags": sorted(p.flags), "images": p.images}


def join_parts(parts, names=None):
    names = [n for n, p in zip(names or [""] * len(parts), parts) if p["md"]]
    parts = [p for p in parts if p["md"]]
    images, md = [], []
    for p in parts:                                          # renumber image marks
        base = len(images)
        md.append(re.sub("\ue020(\\d+)\ue021", lambda m, b=base: f"\ue020{int(m.group(1)) + b}\ue021", p["md"]))
        images += p["images"]
    return {"md": "\n\n".join(md), "text": "\n".join(p["text"] for p in parts if p["text"]),
            "parts": [{"field": n, "text": p["text"]} for n, p in zip(names, parts) if p["text"]],
            "flags": sorted({f for p in parts for f in p["flags"]}), "images": images}


# ------------------------------------------------------------------ note types
SPECIAL = {"FrontSide", "Tags", "Type", "Deck", "Subdeck", "Card", "CardFlag", "CardID"}


def template_fields(tpl, fields):
    """Fields shown by one side of a template, in order. Conditionals ({{#X}}) do not show anything."""
    seen = []
    for m in re.finditer(r"\{\{\s*([^{}]+?)\s*\}\}", re.sub(r"<!--.*?-->", "", tpl, flags=re.S)):
        tag = m.group(1)
        if tag[0] in "#^/!":
            continue
        name = tag.split(":")[-1].strip()
        if name in fields and name not in SPECIAL and name not in seen:
            seen.append(name)
    return seen


class Models:
    def __init__(self, front=None, back=None):
        self.cache, self.front, self.back = {}, front, back

    def get(self, name):
        if name not in self.cache:
            fields = call("modelFieldNames", modelName=name)
            tpls = list(call("modelTemplates", modelName=name).values())
            sides = [(template_fields(t["Front"], fields), template_fields(t["Back"], fields)) for t in tpls]
            is_cloze = any("cloze:" in t["Front"] for t in tpls)
            self.cache[name] = {"fields": fields, "sides": sides, "cloze": is_cloze}
        return self.cache[name]

    def sides(self, name, ordinal):
        m = self.get(name)
        front, back = m["sides"][0 if m["cloze"] or ordinal >= len(m["sides"]) else ordinal]
        if self.front:
            front = [f for f in self.front if f in m["fields"]] or front
        if self.back:
            back = [f for f in self.back if f in m["fields"]] or back
        return front, [f for f in back if f not in front], m["cloze"]


def build(info, models, per_card):
    values = {k: v["value"] for k, v in info["fields"].items()}
    ordinal = info.get("ord", 0)
    front, back, is_cloze = models.sides(info["modelName"], ordinal)
    if is_cloze:
        hide = {ordinal + 1} if per_card else "all"
        q = join_parts([convert(cloze(values.get(f, ""), hide)) for f in front], front)
        a = join_parts([convert(cloze(values.get(f, ""), None)) for f in front + back], front + back)
    else:
        q = join_parts([convert(values.get(f, "")) for f in front], front)
        a = join_parts([convert(values.get(f, "")) for f in back], back)
    return q, a, is_cloze


# ------------------------------------------------------------------ sorting
def natural(s):
    s = unicodedata.normalize("NFKD", s.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", s) if x]


def sort_key(key):
    def first_tag(c, prefix=""):
        t = sorted((x for x in c["tags"] if x.casefold().startswith(prefix.casefold())), key=natural)
        return (0, natural(t[0])) if t else (1, [])          # untagged last
    simple = {
        "deck": lambda c: [natural(p) for p in c["deck"].split("::")],
        "created": lambda c: c["note_id"],
        "modified": lambda c: c["stats"]["modified"],
        "difficulty": lambda c: (c["stats"]["ease"] == 0, c["stats"]["ease"]),   # never studied: last
        "interval": lambda c: c["stats"]["interval"],
        "lapses": lambda c: c["stats"]["lapses"],
        "reps": lambda c: c["stats"]["reps"],
        "front": lambda c: natural(c["front"]["text"]),
        "tag": first_tag,
        # learning (timestamps), then review (day numbers), then new (positions)
        "due": lambda c: ({1: 0, 3: 0, 2: 1}.get(c["stats"]["type"], 2), c["stats"]["due"]),
    }
    if key in simple:
        return simple[key]
    kind, _, arg = key.partition(":")
    if kind == "tag" and arg:
        return lambda c: first_tag(c, arg)
    if kind == "field" and arg:
        return lambda c: (arg not in c["_fields"],         # note types without that field: last
                          natural(convert(c["_fields"].get(arg, {}).get("value", ""))["text"]))
    fail(f"unknown sort key '{key}'. Use: {', '.join(simple)}, tag:PREFIX, field:NAME, random", 2)


def sort_cards(cards, spec, seed):
    for key in reversed([k.strip() for k in spec.split(",") if k.strip()]):
        if key == "random":
            random.Random(seed).shuffle(cards)
            continue
        cards.sort(key=sort_key(key.lstrip("-")), reverse=key.startswith("-"))
    return cards


# ------------------------------------------------------------------ media
def safe_name(name):
    base = re.split(r"[\\/]", name)[-1]
    return re.sub(r'[<>:"|?*\x00-\x1f ()\[\]#%&{}\']+', "_", base).lstrip(".") or "image"


def resolve_images(cards, media_dir, offline=False):
    """Replace image marks with Markdown images, downloading each file once."""
    done = {}
    for c in cards:
        for side in ("front", "back"):
            s = c[side]

            def repl(m, s=s):
                name, alt = s["images"][int(m.group(1))], m.group(2)
                if media_dir is None or offline or Path(name).suffix.lower() not in IMAGE_EXT:
                    return f"({alt or 'image'})"
                if name not in done:
                    data = call("retrieveMediaFile", filename=name)
                    target = safe_name(name)
                    if data and target in done.values():
                        target = f"{len(done)}_{target}"
                    done[name] = target if data else None
                    if data:
                        media_dir.mkdir(parents=True, exist_ok=True)
                        (media_dir / target).write_bytes(base64.b64decode(data))
                    else:
                        warn(f"image not found in Anki's media folder: {name}")
                if not done[name]:
                    return f"({alt or 'missing image'})"
                return f"![{alt}]({urllib.parse.quote(media_dir.name)}/{urllib.parse.quote(done[name])})"

            s["md"] = re.sub("\ue020(\\d+)\ue021([^\ue022]*)\ue022", repl, s["md"])
            s["images"] = [done[n] for n in s["images"] if done.get(n)]
    return sum(1 for v in done.values() if v)


# ------------------------------------------------------------------ commands
def cmd_check(_):
    v = call("version")
    print(f"AnkiConnect: ok (API {v}) at {URL}")
    print(f"decks: {len(call('deckNames'))}")
    print("STATUS " + ("ok" if v >= 6 else "degraded"))
    return 0 if v >= 6 else 1


def tag_families(tags, limit=25):
    """Big families (one tag per note, for example) are summarised: 'source::* (512)'."""
    families = {}
    for t in tags:
        families.setdefault(t.rpartition("::")[0], []).append(t)
    out = []
    for parent, items in families.items():
        out += [f"{parent}::* ({len(items)}, e.g. {items[0]})"] if parent and len(items) > limit else items
    return sorted(out, key=natural)


def cmd_overview(_):
    models = {}
    for name in call("modelNames"):
        m = Models().get(name)
        models[name] = {"fields": m["fields"], "cloze": m["cloze"],
                        "cards": [{"front": f, "back": [x for x in b if x not in f]} for f, b in m["sides"]]}
    print(json.dumps({"decks": sorted(call("deckNames"), key=natural), "tags": tag_families(call("getTags")),
                      "note_types": models}, ensure_ascii=False, indent=1))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def summary(cards):
    flags = {}
    for c in cards:
        for f in set(c["front"]["flags"] + c["back"]["flags"]):
            flags[f] = flags.get(f, 0) + 1
    empty = sum(not c["back"]["md"] for c in cards)
    return {"cards": len(cards), "flags": flags, "empty_back": empty,
            "characters": sum(len(c[s]["text"]) for c in cards for s in ("front", "back"))}


def finish(cards, a, meta, offline=False):
    if a.limit:
        cards = cards[:a.limit]
    if a.dry_run:
        for c in cards[:a.sample]:
            print(json.dumps({"deck": c["deck"], "tags": c["tags"], "front": c["front"]["text"][:160],
                              "back": c["back"]["text"][:160]}, ensure_ascii=False))
        print("RESULT_OK " + json.dumps(summary(cards), ensure_ascii=False))
        return
    if not a.output:
        fail("--output is required (or use --dry-run)", 2)
    out = a.output.expanduser().resolve()
    n = resolve_images(cards, a.media_dir.expanduser().resolve() if a.media_dir else None, offline)
    for c in cards:
        c.pop("_fields", None)
    write(out, {"schema": 1, **meta, "count": len(cards), "cards": cards})
    print("RESULT_OK " + json.dumps({"output": str(out), "images": n, **summary(cards)}, ensure_ascii=False))


def cmd_fetch(a):
    for k in a.sort.split(","):
        if k.strip() and k.strip() != "random":
            sort_key(k.strip().lstrip("-"))                  # fail early on a bad key
    ids = call("findCards", query=a.query)
    infos = [i for b in batches(ids) for i in call("cardsInfo", cards=b) if i]
    if not a.per_card:
        best = {}
        for i in infos:
            if i["note"] not in best or i.get("ord", 0) < best[i["note"]].get("ord", 0):
                best[i["note"]] = i
        infos = list(best.values())
    tags = {n["noteId"]: n["tags"] for b in batches(sorted({i["note"] for i in infos}))
            for n in call("notesInfo", notes=b) if n}
    models = Models(a.front, a.back)
    cards = []
    for i in infos:
        q, an, is_cloze = build(i, models, a.per_card)
        cards.append({"note_id": i["note"], "card_id": i["cardId"], "deck": i["deckName"],
                      "tags": sorted(tags.get(i["note"], []), key=natural), "note_type": i["modelName"],
                      "kind": "cloze" if is_cloze else "basic", "front": q, "back": an,
                      "stats": {"type": i.get("type", 0), "queue": i.get("queue", 0), "due": i.get("due", 0),
                                "interval": i.get("interval", 0), "ease": i.get("factor", 0),
                                "reps": i.get("reps", 0), "lapses": i.get("lapses", 0), "modified": i.get("mod", 0)},
                      "_fields": i["fields"]})
    cards.sort(key=lambda c: (c["note_id"], c["card_id"]))    # deterministic starting point
    finish(sort_cards(cards, a.sort, a.seed), a, {"query": a.query, "sort": a.sort})


def cmd_from_raw(a):
    raw = json.loads(a.input.read_text(encoding="utf-8"))
    cards = []
    for n, r in enumerate(raw if isinstance(raw, list) else raw.get("cards", [])):
        f, b = r.get("front", ""), r.get("back", "")
        is_cloze = bool(CLOZE_OPEN.search(f))
        q = join_parts([convert(cloze(f, "all"))], ["front"])
        an = join_parts([convert(cloze(f, None)), convert(b)], ["front", "back"]) if is_cloze else join_parts([convert(b)], ["back"])
        cards.append({"note_id": r.get("note_id", n + 1), "card_id": r.get("card_id", n + 1),
                      "deck": r.get("deck", ""), "tags": r.get("tags", []), "note_type": r.get("note_type", ""),
                      "kind": "cloze" if is_cloze else "basic", "front": q, "back": an, "stats": {}})
    finish(cards, a, {"query": "", "sort": "as given"}, offline=True)     # order: the one in the file


def main():
    for s in (sys.stdout, sys.stderr):                       # Windows consoles are not UTF-8 by default
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    sub.add_parser("overview").set_defaults(fn=cmd_overview)
    f = sub.add_parser("fetch")
    f.add_argument("--query", required=True, help="Anki search syntax")
    f.add_argument("--sort", default="deck,created")
    f.add_argument("--seed", type=int, default=1, help="seed for --sort random")
    f.add_argument("--per-card", action="store_true", help="one entry per card instead of per note")
    f.add_argument("--front", action="append", metavar="FIELD", help="field(s) for the question (repeatable)")
    f.add_argument("--back", action="append", metavar="FIELD", help="field(s) for the answer (repeatable)")
    f.set_defaults(fn=cmd_fetch)
    r = sub.add_parser("from-raw")
    r.add_argument("input", type=Path)
    r.set_defaults(fn=cmd_from_raw)
    for p in (f, r):
        p.add_argument("--output", type=Path)
        p.add_argument("--media-dir", type=Path, help="download the images here (next to the output)")
        p.add_argument("--limit", type=int, help="keep only the first N after sorting")
        p.add_argument("--dry-run", action="store_true", help="only count and show a sample")
        p.add_argument("--sample", type=int, default=5)
    argv = sys.argv[1:]
    for i, x in enumerate(argv[:-1]):                        # accept "--sort -lapses" as well as "--sort=-lapses"
        if x == "--sort":
            argv[i:i + 2] = [f"--sort={argv[i + 1]}"]
            break
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
