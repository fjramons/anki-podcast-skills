#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = ["numpy>=1.24,<3", "imageio-ffmpeg>=0.5,<1"]
# ///
"""Turn a cards.json (see anki_cards.py) into podcast episodes: question, pause to recall, answer.

  uv run podcast.py check                                        # engine, GPU, ffmpeg, voices
  uv run podcast.py build cards.json --output DIR --title "Biology" --dry-run   # estimate, unreadable cards
  uv run podcast.py build cards.json --output DIR --title "Biology" [--max-minutes 60|inf]
  uv run podcast.py config voice.es piper:es_ES-davefx-medium    # remember a preference ('' removes it)
  uv run podcast.py feed DIR --base-url https://example.org/p/   # feed.xml, only to upload it to a web host

Voices: LANG=SPEC with SPEC = piper:<voice>[#speaker]; --voice for everything, --answer-voice for the answers.
Engine: the media-skills `voiceover` skill when installed, else the built-in one (tts_worker.py).
Last line: RESULT_OK {json}. Exit codes: 0 ok, 1 failed, 2 usage, 3 ask the user first.
"""
import argparse
import datetime
import email.utils
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
RATE = 24000
CHARS_PER_SECOND = 14.5                                      # rough speaking rate, for estimates only
# A woman asks and a man answers: the change of voice tells the question from the answer without looking.
DEFAULT_VOICES = {"es": "piper:es_ES-sharvard-medium#1", "en": "piper:en_US-ljspeech-high"}
DEFAULT_ANSWERS = {"es": "piper:es_ES-davefx-medium", "en": "piper:en_US-norman-medium"}
CREDITS = {"es_ES-sharvard": "Voice trained on the Sharvard corpus, University of Edinburgh, CC BY 3.0"}
WORDS = {"es": {"blank": "hueco", "complete": "Completa la frase.", "2": " al cuadrado", "3": " al cubo", "episode": "Episodio", "cards": "fichas"},
         "en": {"blank": "blank", "complete": "Complete the sentence.", "2": " squared", "3": " cubed", "episode": "Episode", "cards": "cards"}}
# Units are read as words: a voice says "m/s" letter by letter, slash included. (singular, plural) per language.
UNITS = {
    "es": {"km": "kilómetro", "hm": "hectómetro", "m": "metro", "dm": "decímetro", "cm": "centímetro", "mm": "milímetro", "µm": "micrómetro",
           "nm": "nanómetro", "kg": "kilogramo", "g": "gramo", "mg": "miligramo", "µg": "microgramo", "l": "litro", "L": "litro", "dl": "decilitro",
           "cl": "centilitro", "ml": "mililitro", "mL": "mililitro", "h": "hora", "min": "minuto", "s": "segundo", "ms": "milisegundo",
           "Hz": "hercio", "kHz": "kilohercio", "MHz": "megahercio", "GHz": "gigahercio", "W": ("vatio", "vatios"), "kW": "kilovatio",
           "MW": "megavatio", "kWh": "kilovatio hora", "V": "voltio", "J": "julio", "kJ": "kilojulio", "cal": "caloría", "kcal": "kilocaloría",
           "Pa": "pascal", "hPa": "hectopascal", "mol": "mol", "°C": ("grado Celsius", "grados Celsius"), "ºC": ("grado Celsius", "grados Celsius"),
           "kB": "kilobyte", "MB": "megabyte", "GB": "gigabyte", "TB": "terabyte", "hab": "habitante"},
    "en": {"km": "kilometer", "m": "meter", "dm": "decimeter", "cm": "centimeter", "mm": "millimeter", "µm": "micrometer", "nm": "nanometer",
           "kg": "kilogram", "g": "gram", "mg": "milligram", "µg": "microgram", "l": "liter", "L": "liter", "ml": "milliliter", "mL": "milliliter",
           "h": "hour", "min": "minute", "s": "second", "ms": "millisecond", "ft": ("foot", "feet"), "mi": "mile", "lb": "pound", "oz": "ounce",
           "Hz": ("hertz", "hertz"), "kHz": ("kilohertz", "kilohertz"), "MHz": ("megahertz", "megahertz"), "GHz": ("gigahertz", "gigahertz"),
           "W": "watt", "kW": "kilowatt", "MW": "megawatt", "kWh": "kilowatt hour", "V": "volt", "J": "joule", "kJ": "kilojoule",
           "cal": "calorie", "kcal": "kilocalorie", "Pa": "pascal", "hPa": "hectopascal", "mol": "mole", "°C": ("degree Celsius", "degrees Celsius"),
           "°F": ("degree Fahrenheit", "degrees Fahrenheit"), "kB": "kilobyte", "MB": "megabyte", "GB": "gigabyte", "TB": "terabyte"}}
IRREGULAR = {"kilovatio hora": "kilovatios hora", "mol": "moles", "pascal": "pascales", "hectopascal": "hectopascales"}
UNREADABLE = {"math", "code", "image", "sound"}
CUDA_SIZE = "about 2.3 GB on disk"


def fail(msg, code=1):
    print(f"[podcast] ERROR: {msg}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def log(msg):
    print(f"[podcast] {msg}", file=sys.stderr, flush=True)


# ------------------------------------------------------------------ user folders and preferences
def user_dir(kind):
    """Per-user folders of each system. Nothing personal is ever written in the skill folder."""
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA" if kind == "cache" else "APPDATA") or home / "AppData" / ("Local" if kind == "cache" else "Roaming"))
    elif kind == "cache":
        base = Path(os.environ.get("XDG_CACHE_HOME") or (home / "Library/Caches" if sys.platform == "darwin" else home / ".cache"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return base / "anki-skills"


CONFIG = user_dir("config") / "podcast.json"
KEYS = r"(answer-)?voice\.[a-z]{2,3}|max-minutes|recall-pause|card-pause|speed|engine|device|voiceover-script"


def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------ tools
def ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        enc = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, text=True, errors="replace").stdout
        if " libmp3lame " in enc:
            return exe
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def uv():
    return shutil.which("uv") or os.environ.get("UV") or fail("uv not found")


def find_voiceover(cfg):
    """Path of voiceover.py from the media-skills plugin, or None."""
    for p in (os.environ.get("ANKI_VOICEOVER_SCRIPT"), cfg.get("voiceover-script")):
        if p and Path(p).expanduser().is_file():
            return Path(p).expanduser()
    if sys.platform == "win32":                              # media-skills does not support Windows
        return None
    roots = []
    claude = shutil.which("claude")
    if claude:
        try:
            r = subprocess.run([claude, "plugin", "list", "--json"], capture_output=True, text=True, timeout=30)
            items = json.loads(r.stdout)
            items = items if isinstance(items, list) else items.get("installed", [])
            roots = [x.get(k) for x in items if str(x.get("id", "")).startswith("media-skills@") and x.get("enabled", True)
                     for k in ("readFromFolder", "installPath")]
        except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
            pass
    for root in filter(None, roots):
        p = Path(root) / "skills" / "voiceover" / "scripts" / "voiceover.py"
        if p.is_file():
            return p
    return None


def has_nvidia():
    exe = shutil.which("nvidia-smi")
    try:
        return bool(exe) and subprocess.run([exe, "-L"], capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def gpu_workers():
    """A single process does not fill the GPU with such short texts; each one takes about 1 GB of its memory."""
    try:
        r = subprocess.run([shutil.which("nvidia-smi") or "nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=15)
        return max(1, min(5, int(r.stdout.split()[0]) // 1200))
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 2


def cuda_ready():
    return (user_dir("cache") / "cuda_installed").exists()


def piper_dir():
    return Path(os.environ.get("PIPER_VOICES") or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "piper-voices")


def cpu_workers():
    n = os.cpu_count() or 2
    try:
        n = len(os.sched_getaffinity(0))
    except AttributeError:
        pass
    n = max(1, min(12, round(n * 0.6)))                      # beyond ~60 % of the threads nothing is gained
    try:                                                     # ~350 MB per process; keep half of the free memory
        free = os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        n = max(1, min(n, int(free * 0.5 / 350e6)))
    except (ValueError, OSError, AttributeError):
        n = min(n, 6)
    return n


# ------------------------------------------------------------------ language
ES = set("el la los las un una unos unas de del que qué y o en por para con sin se es son era fue no sí su sus al lo como cómo más pero "
         "cuál cuáles dónde cuándo quién hay entre sobre cada muy a hacia".split())
EN = set("the a an of to and or in on at for with without is are was were be been it its this that these those what which who how when "
         "where why does do did not from by as has have had we you they he she i my your can will must between into than".split())


def score_language(t):
    """> 0 Spanish, < 0 English, 0 no idea."""
    t = re.sub(r"\S*[\d_@/\\]\S*", " ", t.lower())
    words = re.findall(r"[a-záéíóúüñ']+", t)
    s = 3 * len(re.findall(r"[áéíóúñ¿¡]", t))
    for w in words:
        s += 2 * (w in ES) - 2 * (w in EN)
        if len(w) > 3:
            s += bool(re.search(r"(ción|dad|mente|ando|iendo|[aeiou]r|[^aeiou][ao]s?)$", w)) * 0.6
            s -= bool(re.search(r"(ing|ly|ness|tion|ght|ed|[^aeiouslrndz]|ll|ss|ee|y)$", w)) * 0.8
            s -= bool(re.search(r"(th|sh|wh|w|k|oo|ck|ph|ee)", w)) * 0.8
    return s


def assign_languages(lines, forced, by_field, default):
    """Each line is read in its own language. Lines that give no clue follow the rest of their field."""
    totals, weight, cards = {}, {}, {}
    for ln in lines:
        ln["score"] = score_language(ln["text"])
        v = max(-3, min(3, ln["score"]))
        totals[ln["key"]] = totals.get(ln["key"], 0) + v
        weight[ln["key"]] = weight.get(ln["key"], 0) + abs(v)
        cards[ln["card"]] = cards.get(ln["card"], 0) + v
    overall = default or ("es" if sum(totals.values()) >= 0 else "en")
    for ln in lines:
        field, s, t, c = ln["key"][1], ln["score"], totals[ln["key"]], cards[ln["card"]]
        if forced:
            ln["lang"] = forced
        elif field.casefold() in by_field:
            ln["lang"] = by_field[field.casefold()]
        elif abs(s) >= 2:
            ln["lang"] = "es" if s > 0 else "en"
        elif abs(t) < 0.8 * weight[ln["key"]] and abs(c) >= 1.5:    # a field used for both: follow the card
            ln["lang"] = "es" if c > 0 else "en"
        elif abs(t) >= 1.5:
            ln["lang"] = "es" if t > 0 else "en"
        else:
            ln["lang"] = overall


def unit_name(symbol, power, one, lang):
    name = UNITS[lang][symbol]
    single, many = name if isinstance(name, tuple) else (name, IRREGULAR.get(name, name + "s") if lang == "es" else name + "s")
    out = single if one else many
    if power and lang == "es":
        fem = single.endswith("a")
        word = {"²": "cuadrad", "³": "cúbic"}[power] + ("a" if fem else "o") + ("" if one else "s")
        return f"{out} al {'cuadrado' if power == '²' else 'cubo'}" if single in ("segundo", "minuto", "hora") else f"{out} {word}"
    if power:
        return f"{out} {'squared' if power == '²' else 'cubed'}" if single in ("second", "minute", "hour") \
            else f"{'square' if power == '²' else 'cubic'} {out}"
    return out


def read_units(t, lang):
    """'343 m/s' -> '343 metros por segundo', '9.8 m/s²' -> '... per second squared', '1 km' -> '1 kilómetro'."""
    if lang not in UNITS:
        return t
    unit = "(" + "|".join(sorted(map(re.escape, UNITS[lang]), key=len, reverse=True)) + ")([²³]?)"
    per = " por " if lang == "es" else " per "
    number = r"(?:(?<![\w.,])(\d[\d.,\u00a0\u202f ]*?)[ \u00a0\u202f]?)"

    def one(n):
        return bool(n) and n.strip() == "1"
    # with a slash it is a unit even without a number ("en m/s"); a lone symbol needs one ("5 m", never "la m")
    t = re.sub(rf"{number}?(?<![^\W\d]){unit}/{unit}(?![\w/])",
               lambda m: (m[1] + " " if m[1] else "") + unit_name(m[2], m[3], one(m[1]), lang) + per + unit_name(m[4], m[5], True, lang), t)
    return re.sub(rf"{number}{unit}(?![\w/])", lambda m: f"{m[1]} {unit_name(m[2], m[3], one(m[1]), lang)}", t)


def speakable(t, lang):
    w = WORDS.get(lang, WORDS["en"])
    if "[…]" in t:                                           # only when nobody rewrote the card as a question
        t = re.sub(r"\s*\[…\]\s*[.]?$", "…", t)               # a gap at the end needs no word: the voice trails off
        t = f"{w['complete']} " + t.replace("[…]", w["blank"])
    # "300 000", "300.000" (es) and "300,000" (en) are one number
    t = re.sub(r"(?<![\d.,])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)", lambda m: re.sub(r"\D", "", m[0]), t)
    sep = r"\." if lang == "es" else ","
    t = re.sub(rf"(?<![\d.,])\d{{1,3}}(?:{sep}\d{{3}})+(?![\d]|[.,]\d)", lambda m: re.sub(r"\D", "", m[0]), t)
    t = re.sub(r"\[([^\]]+)\]", r", \1,", t)                 # cloze hints
    t = re.sub(r"https?://\S+", " ", t)
    t = read_units(t, lang)
    # any other slash between words would be read as "slash": a short pause between words, nothing in acronyms
    t = re.sub(r"(?<=[^\W\d]{4})/(?=[^\W\d]{4})", ", ", t)
    t = re.sub(r"(?<=[^\W\d])/(?=[^\W\d])", " ", t)
    t = re.sub(r"(?<=\w)²", w["2"], t)
    t = re.sub(r"(?<=\w)³", w["3"], t)
    t = re.sub(r"(?<=\w)_(?=\w)", " ", t)
    t = re.sub("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200b-\u200d*_#|<>\\\\]+", " ", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\s*,(\s*,)+", ",", t)
    t = re.sub(r",\s*([.;:!?])", r"\1", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t).strip(" ,;")
    return t if re.search(r"\w", t) else ""


# ------------------------------------------------------------------ script: cards -> lines
def make_script(data, a, cfg):
    spoken = json.loads(a.spoken.read_text(encoding="utf-8")) if a.spoken else {}
    entries, lines, skipped, blanks = [], [], [], []
    for n, c in enumerate(data["cards"], 1):
        sub = spoken.get(str(c["card_id"]), spoken.get(str(c["note_id"]), {}))
        e = {"card": c, "front": [], "back": []}
        why = []
        for side in ("front", "back"):
            s = c[side]
            if side in sub:
                parts = [{"field": "", "text": sub[side]}]
            else:
                bad = sorted(UNREADABLE & set(s["flags"]))
                if bad:
                    why += [f"{side}: {x}" for x in bad]
                elif not s["text"].strip():
                    why.append(f"{side}: empty")
                parts = s.get("parts") or [{"field": side, "text": s["text"]}]
            for p in parts:
                for t in p["text"].split("\n"):
                    if t.strip():
                        ln = {"key": (c["note_type"], p["field"] or side), "text": t.strip(), "side": side, "card": n}
                        e[side].append(ln)
        if sub.get("skip"):
            skipped.append({"n": n, "card_id": c["card_id"], "why": ["left out with --spoken"], "front": c["front"]["text"][:200],
                            "back": c["back"]["text"][:400]})
            continue
        if why:
            skipped.append({"n": n, "card_id": c["card_id"], "why": why, "front": c["front"]["text"][:200],
                            "back": c["back"]["text"][:400]})
            if not a.read_anyway:
                continue
        if "front" not in sub and c["kind"] == "cloze":
            blanks.append({"n": n, "card_id": c["card_id"], "front": c["front"]["text"][:200], "back": c["back"]["text"][:200]})
        entries.append(e)
        lines += e["front"] + e["back"]
    by_field = {k.casefold(): v for k, v in (x.split("=", 1) for x in a.field_language)}
    assign_languages(lines, a.language, by_field, a.default_language)
    voices, answers = choose_voices(cfg, pairs(a.voice), pairs(a.answer_voice))
    out = []
    for e in entries:
        for side in ("front", "back"):
            for ln in e[side]:
                ln["say"] = speakable(ln["text"], ln["lang"])
                ln["voice"] = (answers.get(ln["lang"]) if side == "back" else None) or voices.get(ln["lang"])
                if not ln["voice"]:
                    fail(f"no voice for language '{ln['lang']}': pass --voice {ln['lang']}=piper:<voice>", 2)
            e[side] = [ln for ln in e[side] if ln["say"]]
        if e["front"] or e["back"]:
            out.append(e)
    return out, skipped, blanks


def chapter_name(entry):
    """The question as it is heard, so that a rewritten cloze or formula does not show its gaps or LaTeX."""
    return (" ".join(ln["text"] for ln in entry["front"]) or entry["card"]["front"]["text"].replace("\n", " "))[:80]


def choose_voices(cfg, asked, asked_answers):
    """(question voices, answer voices): request > user's settings > defaults. At each level, a voice chosen
    without an answer voice is for the whole card, so the default answer voice does not get mixed in."""
    voices, answers = dict(DEFAULT_VOICES), dict(DEFAULT_ANSWERS)
    saved = {k[6:]: v for k, v in cfg.items() if k.startswith("voice.")}
    saved_answers = {k[13:]: v for k, v in cfg.items() if k.startswith("answer-voice.")}
    for v, w in ((saved, saved_answers), (asked, asked_answers)):
        voices.update(v)
        answers = {**{k: x for k, x in answers.items() if k not in v}, **w}
    return voices, answers


def pairs(items):
    d = {}
    for x in items or []:
        k, _, v = x.partition("=")
        if not v:
            fail(f"use LANG=VOICE, not '{x}'", 2)
        d[k.lower()] = v if ":" in v else f"piper:{v}"
    return d


# ------------------------------------------------------------------ speech
def cache_key(engine, voice, speed, text):
    return hashlib.sha256(json.dumps([2, engine, voice, speed, text], ensure_ascii=False).encode()).hexdigest()[:40]


def read_wav(p):
    import numpy as np
    with wave.open(str(p), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16), w.getframerate()


def write_wav(p, a, rate):
    tmp = p.with_suffix(".part")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(a.tobytes())
    os.replace(tmp, p)


def synth_builtin(todo, a, cfg):
    for t in todo:
        if not t["voice"].startswith("piper:"):
            fail(f"the built-in engine only knows piper: voices, not '{t['voice']}'", 2)
    device = a.device
    if device == "auto":
        device = "cuda" if cuda_ready() and has_nvidia() else "cpu"
    if device == "cuda" and not cuda_ready() and not a.install_cuda:
        fail(f"using the NVIDIA GPU needs its libraries, {CUDA_SIZE}. It is about 1.5 times as fast as a good CPU. "
             "Ask the user and repeat with --install-cuda.", 3)
    job = {"device": device, "workers": a.workers or cpu_workers(), "gpu_workers": gpu_workers(), "voices_dir": str(piper_dir()),
           "jobs": [{"voice": t["voice"][6:], "text": t["say"], "out": str(t["wav"]), "speed": a.speed} for t in todo]}
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "jobs.json"

        def run(dev):
            job["device"] = dev
            f.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
            extra = ["--with", "onnxruntime-gpu[cuda,cudnn]"] if dev == "cuda" else []
            r = subprocess.run([uv(), "run", *extra, "--script", str(HERE / "tts_worker.py"), str(f)],
                               stdout=subprocess.PIPE, text=True, encoding="utf-8")
            line = next((x for x in r.stdout.splitlines() if x.startswith("RESULT_OK ")), None)
            return json.loads(line[10:]) if r.returncode == 0 and line else None
        res = run(device)
        if res and device == "cuda":
            mark = user_dir("cache") / "cuda_installed"
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.touch()
        if not res and device == "cuda":
            log("WARNING: the GPU could not be used; continuing on the CPU")
            res = run("cpu")
        if not res:
            fail("speech synthesis failed (see the messages above)")
    return {"engine": "builtin", **res}


def synth_voiceover(todo, script, a):
    """voiceover reads many lines in one go (one paragraph each); its sentence timings tell where to cut."""
    groups = {}
    for t in todo:
        groups.setdefault((t["lang"], t["voice"]), []).append(t)
    workers = a.workers or cpu_workers()
    chunks = []
    for (lang, voice), items in groups.items():
        size = max(8, min(60, -(-len(items) // workers)))
        size = len(items) if voice.startswith("drama:") else size          # one session: the model is huge
        chunks += [(lang, voice, items[i:i + size]) for i in range(0, len(items), size)]
    if any(not v.startswith("piper:") for _, v, _ in chunks):
        workers = 1                                          # GPU models: one at a time

    def norm(s):
        return re.sub(r"\s+", "", s)

    def run(chunk, retry=True):
        lang, voice, items = chunk
        with tempfile.TemporaryDirectory() as td:
            src, out = Path(td) / "lines.txt", Path(td) / "lines.wav"
            src.write_text("\n\n".join(t["say"] for t in items) + "\n", encoding="utf-8")
            cmd = [uv(), "run", str(script), str(src), "--output", str(out), "--format", "wav", "--language", lang,
                   "--voice", voice, "--speed", str(a.speed)]
            env = dict(os.environ)
            if workers > 1 and voice.startswith("piper:"):
                env["PYTHONPATH"] = str(HERE / "one_thread")
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
            if r.returncode:
                fail("voiceover: " + "\n".join(r.stderr.strip().splitlines()[-3:]), 3 if r.returncode == 3 else 1)
            sentences = json.loads(out.with_suffix(".sentences.json").read_text(encoding="utf-8"))["sentences"]
            audio, rate = read_wav(out)
        k, cuts = 0, []
        for t in items:                                      # sentences come in order: hand them out to their line
            want, got, start = norm(t["say"]), "", k
            while k < len(sentences) and len(got) < len(want):
                got += norm(sentences[k]["text"])
                k += 1
            if got not in (want, want + "."):
                cuts = None
                break
            cuts.append((sentences[start]["start"], sentences[k - 1]["end"]))
        if cuts is None or k != len(sentences):
            if len(items) == 1:                              # alone, the whole audio is that line
                cuts = [(0, len(audio) / rate)]
            elif retry:
                log(f"WARNING: could not match {len(items)} lines with their audio; voicing them one by one")
                for t in items:
                    run((lang, voice, [t]), False)
                return
        for t, (s, e) in zip(items, cuts):
            write_wav(t["wav"], audio[int(s * rate): int(e * rate)], rate)
    t0 = time.time()
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(run, chunks))
    return {"engine": "voiceover", "jobs": len(todo), "workers": workers, "seconds": round(time.time() - t0, 1)}


def prune_cache(folder, limit=3e9):
    files = sorted(((f.stat().st_mtime, f.stat().st_size, f) for f in folder.glob("*.wav")), reverse=True)
    total = 0
    for _, size, f in files:
        total += size
        if total > limit:
            f.unlink(missing_ok=True)


# ------------------------------------------------------------------ episodes
def level(audio):
    """Bring every line to the same loudness, whatever its voice (speech RMS around -20 dBFS)."""
    import numpy as np
    x = audio.astype(np.float32)
    n = 480
    if len(x) < n:
        return audio
    frames = np.sqrt((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(1))
    speech = frames[frames > max(80.0, frames.max() * 0.1)]
    if not speech.size:
        return audio
    gain = min(3277.0 / float(np.sqrt((speech ** 2).mean())), 29000.0 / max(1.0, float(np.abs(x).max())) * 1.6, 8.0)
    y = x * gain
    knee = 22000.0                                           # soft limit instead of clipping
    over = np.abs(y) > knee
    y[over] = np.sign(y[over]) * (knee + 8000 * np.tanh((np.abs(y[over]) - knee) / 8000))
    return y.astype(np.int16)


def resample(audio, rate):
    import numpy as np
    if rate == RATE:
        return audio
    if rate > RATE and rate % RATE == 0:                     # 48 kHz -> 24 kHz: low-pass, then decimate
        k = rate // RATE
        taps = np.sinc(np.arange(-24, 25) / k) * np.hamming(49)
        y = np.convolve(audio.astype(np.float32), taps / taps.sum(), "same")[::k]
        return np.clip(y, -32768, 32767).astype(np.int16)
    x = np.arange(int(len(audio) * RATE / rate)) * rate / RATE
    return np.interp(x, np.arange(len(audio)), audio).astype(np.int16)


def card_audio(e, a):
    import numpy as np

    def side(lines):
        out = []
        for ln in lines:
            if out:
                out.append(np.zeros(int(a.line_pause * RATE), np.int16))
            out.append(level(resample(*read_wav(ln["wav"]))))
        return out
    q, an = side(e["front"]), side(e["back"])
    gap = a.recall_pause if a.mode == "recall" else a.line_pause * 1.5
    mid = [np.zeros(int(gap * RATE), np.int16)] if q and an else []
    return np.concatenate(q + mid + an)


def pack(durations, limit, gap):
    """Greedy: consecutive cards until the limit. A card longer than the limit gets its own episode."""
    episodes, cur, total = [], [], 0.0
    for i, d in enumerate(durations):
        extra = d + (gap if cur else 0)
        if cur and total + extra > limit:
            episodes.append(cur)
            cur, total, extra = [], 0.0, d
        cur.append(i)
        total += extra
    return episodes + ([cur] if cur else [])


def slug(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", s)
    return re.sub(r"\s+", " ", s).strip(" .")[:80] or "podcast"


def meta_escape(s):
    return re.sub(r"([=;#\\\n])", r"\\\1", s)


def gain_for(audio, exe, target=-16.0):
    """dB needed to reach the usual podcast loudness, measured on the first five minutes."""
    r = subprocess.run([exe, "-hide_banner", "-nostats", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0", "-af", "ebur128",
                        "-f", "null", "-"], input=audio[: RATE * 300].tobytes(), capture_output=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr.decode(errors="replace"))
    return max(-6.0, min(8.0, target - float(m[-1]))) if m else 3.0


def encode(path, audio, title, album, track, total, chapters, exe, bitrate, cover, credits=""):
    meta = [";FFMETADATA1", f"title={meta_escape(title)}", f"album={meta_escape(album)}", f"artist={meta_escape(album)}",
            f"track={track}/{total}", "genre=Podcast"]
    if credits:
        meta.append(f"comment={meta_escape(credits)}")
    for start, end, name in chapters:
        meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}", f"END={int(end * 1000)}", f"title={meta_escape(name)}"]
    with tempfile.TemporaryDirectory() as td:
        m = Path(td) / "meta.txt"
        m.write_text("\n".join(meta) + "\n", encoding="utf-8")
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0",
               "-i", str(m), "-i", str(cover), "-map", "0:a", "-map", "2:v", "-map_metadata", "1", "-map_chapters", "1",
               "-c:v", "copy", "-disposition:v", "attached_pic", "-af", f"volume={gain_for(audio, exe):.1f}dB,alimiter=limit=0.8:level=false", "-c:a", "libmp3lame", "-b:a", bitrate,
               "-id3v2_version", "3", str(path)]
        r = subprocess.run(cmd, input=audio.tobytes(), capture_output=True)
        if r.returncode:
            fail(f"ffmpeg: {r.stderr.decode(errors='replace')[-400:]}")


def parse_minutes(v):
    s = str(v).strip().lower()
    if s in ("inf", "infinite", "unlimited", "none", "infinito", "infinita", "indefinido", "indefinida", "∞"):
        return float("inf")
    try:
        m = float(s.replace(",", "."))
    except ValueError:
        m = 0
    if m <= 0:
        fail("--max-minutes must be a positive number of minutes or 'inf'", 2)
    return m


def cmd_build(a):
    import numpy as np
    cfg = load_config()
    for k in ("max_minutes", "recall_pause", "card_pause", "speed", "engine", "device"):
        if getattr(a, k) is None:
            d = {"max_minutes": 60, "recall_pause": 4.0, "card_pause": 1.5, "speed": 1.0, "engine": "auto", "device": "auto"}[k]
            setattr(a, k, type(d)(cfg.get(k.replace("_", "-"), d)) if k != "max_minutes" else cfg.get("max-minutes", d))
    limit = parse_minutes(a.max_minutes) * 60
    data = json.loads(a.cards.read_text(encoding="utf-8"))
    entries, skipped, blanks = make_script(data, a, cfg)
    if not entries:
        fail(f"no readable cards ({len(skipped)} skipped)")
    gap = a.recall_pause if a.mode == "recall" else a.line_pause * 1.5
    est = []
    for e in entries:
        n = len(e["front"]) + len(e["back"])
        est.append(sum(len(x["say"]) for x in e["front"] + e["back"]) / CHARS_PER_SECOND / a.speed + gap
                   + a.line_pause * max(0, n - 2) + a.card_pause)
    report = {"cards": len(entries), "skipped": len(skipped), "voices": sorted({x["voice"] for e in entries for x in e["front"] + e["back"]}),
              "languages": sorted({x["lang"] for e in entries for x in e["front"] + e["back"]})}
    if a.dry_run:
        for s in skipped:
            print("UNREADABLE " + json.dumps(s, ensure_ascii=False))
        for s in blanks:
            print("CLOZE " + json.dumps(s, ensure_ascii=False))
        for e in entries[:: max(1, len(entries) // 6)][:6]:
            print("SAMPLE " + " | ".join(f"[{x['lang']}] {x['say'][:90]}" for x in e["front"] + e["back"]))
        print("RESULT_OK " + json.dumps({**report, "cloze_not_rewritten": len(blanks), "estimated_minutes": round(sum(est) / 60, 1),
                                         "estimated_episodes": len(pack(est, limit, 0))}, ensure_ascii=False))
        return
    out = a.output.expanduser().resolve()
    if (out / "podcast.json").exists() and not a.force:
        fail(f"{out} already holds a podcast. Use another folder or --force to replace its episodes.", 3)
    script = find_voiceover(cfg) if a.engine in ("auto", "voiceover") else None
    if a.engine == "voiceover" and not script:
        fail("the media-skills voiceover skill was not found")
    engine = "voiceover" if script else "builtin"
    cache = user_dir("cache") / "speech"
    cache.mkdir(parents=True, exist_ok=True)
    todo = {}
    # the user's pronunciation dictionary changes what voiceover says
    pron = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "claude-media-skills" / "pronunciations.json"
    salt = engine + (hashlib.sha256(pron.read_bytes()).hexdigest()[:8] if script and pron.is_file() else "")
    for e in entries:
        for ln in e["front"] + e["back"]:
            ln["wav"] = cache / (cache_key(salt, ln["voice"], a.speed, ln["say"]) + ".wav")
            if ln["wav"].exists():
                os.utime(ln["wav"])
            else:
                todo.setdefault(ln["wav"], ln)
    t0 = time.time()
    stats = {"engine": engine, "jobs": 0}
    if todo:
        log(f"{len(entries)} cards, {len(todo)} lines to voice with {engine}")
        stats = synth_voiceover(list(todo.values()), script, a) if script else synth_builtin(list(todo.values()), a, cfg)
    with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as ex:
        audios = list(ex.map(lambda e: card_audio(e, a), entries))
    durations = [len(x) / RATE for x in audios]
    plan = pack(durations, limit, a.card_pause)
    too_long = [entries[p[0]]["card"]["card_id"] for p in plan if len(p) == 1 and durations[p[0]] > limit]
    for c in too_long:
        log(f"WARNING: card {c} alone is longer than the maximum; it gets its own episode")
    out.mkdir(parents=True, exist_ok=True)
    if a.force and (out / "podcast.json").exists():          # remove only the episodes this script wrote before
        for ep in json.loads((out / "podcast.json").read_text(encoding="utf-8")).get("episodes", []):
            (out / Path(ep["file"]).name).unlink(missing_ok=True)
    shutil.copyfile(HERE.parent / "assets" / "cover.jpg", out / "cover.jpg")
    exe, lang = ffmpeg(), a.language or a.default_language or max(report["languages"], key=lambda L: sum(x["lang"] == L for e in entries for x in e["front"]))
    w = WORDS.get(lang, WORDS["en"])
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    width = max(2, len(str(len(plan))))
    credits = ". ".join(c for k, c in CREDITS.items() if any(k in v for v in report["voices"]))

    def make(job):
        k, idx = job
        title = a.title if len(plan) == 1 else f"{a.title} · {w['episode']} {k}/{len(plan)}"
        parts, chapters, t = [], [], 0.0
        for j, i in enumerate(idx):
            if j:
                parts.append(np.zeros(int(a.card_pause * RATE), np.int16))
                t += int(a.card_pause * RATE) / RATE
            end = t + durations[i]
            chapters.append((t, end + (a.card_pause if j < len(idx) - 1 else 0), chapter_name(entries[i])))
            parts.append(audios[i])
            t = end
        name = f"{slug(a.title)}{'' if len(plan) == 1 else f' {k:0{width}d}'}.mp3"
        encode(out / name, np.concatenate(parts), title, a.title, k, len(plan), chapters, exe, a.bitrate, out / "cover.jpg", credits)
        size = (out / name).stat().st_size
        return {"file": name, "title": title, "number": k, "seconds": round(t, 1), "bytes": size, "cards": len(idx),
                "description": f"{len(idx)} {w['cards']}: " + "; ".join(c[2] for c in chapters[:5]) + ("…" if len(idx) > 5 else ""),
                "date": (now + datetime.timedelta(seconds=k)).isoformat(),
                "guid": hashlib.sha256((name + title + str(size) + str(now)).encode()).hexdigest()[:32]}
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as ex:
        episodes = list(ex.map(make, enumerate(plan, 1)))
    (out / "podcast.json").write_text(json.dumps({"schema": 1, "title": a.title, "language": lang, "credits": credits, "episodes": episodes},
                                                 ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    prune_cache(cache)
    print("RESULT_OK " + json.dumps({"output": str(out), **report, "minutes": round(sum(e["seconds"] for e in episodes) / 60, 1),
                                     "episodes": [{"file": e["file"], "minutes": round(e["seconds"] / 60, 1), "cards": e["cards"]} for e in episodes],
                                     "longer_than_max": too_long, "skipped_cards": [s["card_id"] for s in skipped],
                                     "speech": stats, "seconds": round(time.time() - t0, 1)}, ensure_ascii=False))


# ------------------------------------------------------------------ feed
def feed_xml(podcast, base_url):
    """RSS for podcast apps. The address is only known when serving or publishing, so it is never stored."""
    base = base_url.rstrip("/") + "/"
    t = escape(podcast["title"])
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom">',
         f"<channel><title>{t}</title><link>{escape(base)}</link><description>{t} (Anki). {escape(podcast.get('credits', ''))}</description>",
         f'<atom:link href="{escape(base)}feed.xml" rel="self" type="application/rss+xml"/>',
         f"<language>{escape(podcast['language'])}</language><itunes:author>Anki</itunes:author><itunes:explicit>false</itunes:explicit>",
         f'<itunes:block>Yes</itunes:block><itunes:type>serial</itunes:type><itunes:category text="Education"/><itunes:image href="{escape(base)}cover.jpg"/>',
         f"<image><url>{escape(base)}cover.jpg</url><title>{t}</title><link>{escape(base)}</link></image>"]
    for e in podcast["episodes"]:
        date = email.utils.format_datetime(datetime.datetime.fromisoformat(e["date"]))
        x.append(f"<item><title>{escape(e['title'])}</title><description>{escape(e['description'])}</description>"
                 f'<enclosure url="{escape(base + quote(e["file"]))}" length="{e["bytes"]}" type="audio/mpeg"/>'
                 f'<guid isPermaLink="false">{e["guid"]}</guid><pubDate>{date}</pubDate>'
                 f"<itunes:duration>{round(e['seconds'])}</itunes:duration><itunes:episode>{e['number']}</itunes:episode></item>")
    return "\n".join(x + ["</channel></rss>", ""])


def cmd_feed(a):
    d = a.folder.expanduser().resolve()
    p = json.loads((d / "podcast.json").read_text(encoding="utf-8"))
    (d / "feed.xml").write_text(feed_xml(p, a.base_url), encoding="utf-8")
    print("RESULT_OK " + json.dumps({"feed": str(d / "feed.xml"), "url": a.base_url.rstrip("/") + "/feed.xml"}, ensure_ascii=False))


# ------------------------------------------------------------------ check, config
def cmd_check(_):
    cfg = load_config()
    vo = find_voiceover(cfg)
    print(f"engine: {'voiceover (media-skills)' if vo else 'builtin (Piper)'}")
    exe = ffmpeg()
    print(f"ffmpeg: {'system' if exe == shutil.which('ffmpeg') else 'bundled with the skill (imageio-ffmpeg)'}")
    nv = has_nvidia()
    print(f"nvidia gpu: {'yes' if nv else 'no'}" + ("" if not nv else ", libraries installed" if cuda_ready() else
          f", not used by the built-in engine until --install-cuda ({CUDA_SIZE})"))
    print(f"cpu processes: {cpu_workers()}")
    voices, answers = choose_voices(cfg, {}, {})
    for lang in voices:
        print(f"voices {lang}: question {voices[lang]}, answer {answers.get(lang, voices[lang])}")
    print("piper voices downloaded: " + (", ".join(sorted(p.stem for p in piper_dir().glob("*.onnx"))) or "none (60-120 MB each, on first use)"))
    print(f"preferences: {CONFIG}{'' if CONFIG.exists() else ' (none yet)'}")
    print("STATUS ok")


def cmd_config(a):
    cfg = load_config()
    if a.key:
        if not re.fullmatch(KEYS, a.key):
            fail(f"unknown key '{a.key}'. Keys: voice.LANG, answer-voice.LANG, max-minutes, recall-pause, card-pause, speed, engine, device, voiceover-script", 2)
        if a.value is not None:
            if a.value == "":
                cfg.pop(a.key, None)
            else:
                cfg[a.key] = str(a.value)
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("RESULT_OK " + json.dumps(cfg, ensure_ascii=False))


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    b = sub.add_parser("build")
    b.add_argument("cards", type=Path)
    b.add_argument("--output", type=Path, required=True, help="folder for this podcast")
    b.add_argument("--title", required=True)
    b.add_argument("--max-minutes", help="maximum length of an episode, or 'inf' (default 60)")
    b.add_argument("--mode", choices=("recall", "continuous"), default="recall", help="recall: silence before the answer")
    b.add_argument("--recall-pause", type=float, help="seconds to think before the answer (default 4)")
    b.add_argument("--card-pause", type=float, help="seconds between cards (default 1.5)")
    b.add_argument("--line-pause", type=float, default=0.5)
    b.add_argument("--speed", type=float)
    b.add_argument("--voice", action="append", metavar="LANG=VOICE")
    b.add_argument("--answer-voice", action="append", metavar="LANG=VOICE")
    b.add_argument("--language", help="read everything in this language")
    b.add_argument("--default-language", help="for lines that give no clue")
    b.add_argument("--field-language", action="append", default=[], metavar="FIELD=LANG")
    b.add_argument("--spoken", type=Path, help='JSON with texts to say instead: {"<card_id>": {"front": "...", "back": "..."}} or {"skip": true}')
    b.add_argument("--read-anyway", action="store_true", help="read formulas, code... as they are instead of skipping the card")
    b.add_argument("--engine", choices=("auto", "voiceover", "builtin"))
    b.add_argument("--device", choices=("auto", "cpu", "cuda"), help="built-in engine only")
    b.add_argument("--install-cuda", action="store_true", help=f"allow downloading the NVIDIA libraries ({CUDA_SIZE})")
    b.add_argument("--workers", type=int)
    b.add_argument("--bitrate", default="64k")
    b.add_argument("--dry-run", action="store_true")
    b.add_argument("--force", action="store_true")
    b.set_defaults(fn=cmd_build)
    f = sub.add_parser("feed")
    f.add_argument("folder", type=Path)
    f.add_argument("--base-url", required=True)
    f.set_defaults(fn=cmd_feed)
    c = sub.add_parser("config")
    c.add_argument("key", nargs="?")
    c.add_argument("value", nargs="?")
    c.set_defaults(fn=cmd_config)
    a = ap.parse_args()
    if getattr(a, "install_cuda", False):
        a.device = "cuda"
    a.fn(a)


if __name__ == "__main__":
    main()
