"""Selection, order, conversion and packaging. Standard library only: python -m unittest discover -s tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "plugins" / "anki-skills" / "skills"
SCRIPT = SKILLS / "anki-export" / "scripts" / "anki_cards.py"
sys.path[:0] = [str(Path(__file__).parent), str(SCRIPT.parent), str(SKILLS / "anki-podcast" / "scripts")]
sys.dont_write_bytecode = True
import anki_cards as ac  # noqa: E402
import fake_anki  # noqa: E402
import podcast as pc  # noqa: E402

D = '"deck:Anki Skills Eval" '


class Fetch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv, cls.url = fake_anki.start()
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    def run_script(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "ANKI_CONNECT_URL": self.url})
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def fetch(self, query, *extra):
        out = Path(self.tmp.name) / "out dir ñ" / "cards.json"
        self.run_script("fetch", "--query", query, "--output", str(out), *extra)
        return json.loads(out.read_text(encoding="utf-8"))["cards"]

    def test_filters(self):
        for q, n in (("", 106), ("tag:prioridad::alta tag:tema::geografia", 15), ("is:due", 13), ("is:suspended", 3), ("flag:1", 3), ("tag:nada", 0)):
            self.assertEqual(len(self.fetch(D + q)), n, q)

    def test_reversed_notes_once_unless_per_card(self):
        q = D + "tag:tema::geografia::europa"
        self.assertEqual(len(self.fetch(q)), 8)
        self.assertEqual(len(self.fetch(q, "--per-card")), 10)

    def test_orders(self):
        fronts = [c["front"]["text"] for c in self.fetch(D + "tag:tema::historia", "--sort", "front")]
        self.assertEqual(fronts, sorted(fronts, key=ac.natural))
        lapses = [c["stats"]["lapses"] for c in self.fetch(D, "--sort", "-lapses,front")]
        self.assertEqual(lapses, sorted(lapses, reverse=True))
        ease = [c["stats"]["ease"] for c in self.fetch(D, "--sort", "difficulty")]
        studied = [e for e in ease if e]
        self.assertEqual(ease[:len(studied)], sorted(studied))
        tags = [next(t for t in c["tags"] if t.startswith("nivel::")) for c in self.fetch(D + "tag:nivel::*", "--sort", "tag:nivel::")]
        self.assertEqual(tags, sorted(tags))
        a, b, c = (self.fetch(D, "--sort", "random", "--seed", s) for s in "112")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        words = [c["front"]["text"] for c in self.fetch(D + "tag:tema::vocabulario", "--sort", "field:Word", "--limit", "3")]
        self.assertEqual(words, ["actually", "borrow", "cheerful"])

    def test_custom_note_type_uses_its_template(self):
        c = next(c for c in self.fetch(D + "tag:falso-amigo") if c["front"]["text"] == "library")
        self.assertEqual([p["field"] for p in c["back"]["parts"]], ["Meaning", "Example"])

    def test_images_downloaded_once_and_remote_ones_never(self):
        cards = self.fetch(D + "tag:caso", "--media-dir", str(Path(self.tmp.name) / "out dir ñ" / "assets"))
        self.assertEqual([p.name for p in (Path(self.tmp.name) / "out dir ñ" / "assets").iterdir()], ["ase_triangulo.png"])
        self.assertNotIn("example.org", json.dumps(cards))

    def test_big_tag_families_are_summarised(self):
        tags = [f"id::{i}" for i in range(40)] + ["a::b", "c"]
        self.assertEqual(ac.tag_families(tags), ["a::b", "c", "id::* (40, e.g. id::0)"])

    def test_errors(self):
        self.assertEqual(self.run_script("fetch", "--query", D, "--sort", "nope", "--dry-run", ok=False).returncode, 2)
        r = subprocess.run([sys.executable, str(SCRIPT), "check"], capture_output=True, text=True, env={**os.environ, "ANKI_CONNECT_URL": "http://127.0.0.1:9"})
        self.assertEqual(r.returncode, 5)
        self.assertRaises(ValueError, ac.call, "deleteNotes")


class Convert(unittest.TestCase):
    def md(self, src):
        return ac.convert(src)["md"]

    def test_markdown(self):
        for src, want in {
            "a<b> b </b>c": "a **b** c", "x<br>y": "x\\\ny", "<div>x</div><div><br></div><div>y</div>": "x\n\ny",
            "<ul><li>a<ul><li>b</li></ul></li><li>c</li></ul>": "- a\n    - b\n- c", "1492.": "1492\\.", "# no": "\\# no",
            "<script>x</script>ok": "ok", "a_b _c_": "a_b \\_c\\_", "H<sub>2</sub>O": "H~2~O", "2 &lt; 3": "2 \\< 3",
            "[$]x_1[/$]": "$x_1$", "<ol><li>a</li><li>b</li></ol>": "1. a\n2. b",
        }.items():
            self.assertEqual(self.md(src), want, src)

    def test_cloze(self):
        t = "{{c1::a {{c2::b}}::pista}} y {{c2::c}}"
        self.assertEqual(ac.cloze(t, "all"), "[pista] y […]")
        self.assertEqual(ac.cloze(t, {2}), "a […] y […]")
        self.assertEqual(ac.cloze(t, None, bold=False), "a b y c")
        self.assertEqual(ac.cloze(r"\({{c1::\frac{a}{b}}}\)", None), r"\(\frac{a}{b}\)")
        self.assertEqual(ac.cloze("{{c1::sin cerrar", "all"), "{{c1::sin cerrar")

    def test_flags(self):
        self.assertEqual(ac.convert("<pre>a&lt;b\n c</pre> [sound:x.mp3] <img src=y.png>")["flags"], ["code", "image", "sound"])


class Podcast(unittest.TestCase):
    def test_pack(self):
        self.assertEqual(pc.pack([30, 30, 30], 61, 1), [[0, 1], [2]])
        self.assertEqual(pc.pack([30, 30, 30], 60, 1), [[0], [1], [2]])
        self.assertEqual(pc.pack([10, 100, 10], 60, 1), [[0], [1], [2]])
        self.assertEqual(pc.pack([1000] * 50, pc.parse_minutes("infinita"), 1), [list(range(50))])
        self.assertEqual(pc.parse_minutes("7,5"), 7.5)
        for bad in ("0", "-3", "x"):
            self.assertRaises(SystemExit, pc.parse_minutes, bad)

    def test_languages(self):
        lines = [{"key": ("V", "Word"), "text": w, "card": i} for i, w in enumerate(("library", "thorough", "lend", "to achieve", "the deadline"))]
        lines += [{"key": ("V", "Meaning"), "text": w, "card": i} for i, w in enumerate(("biblioteca", "minucioso", "prestar", "lograr algo", "la fecha límite"))]
        pc.assign_languages(lines, None, {}, None)
        self.assertEqual([x["lang"] for x in lines], ["en"] * 5 + ["es"] * 5)
        pc.assign_languages(lines, None, {"word": "fr"}, None)
        self.assertEqual({x["lang"] for x in lines[:5]}, {"fr"})

    def test_voices(self):
        es, joe = "piper:es_ES-davefx-medium", "piper:en_US-joe-medium"
        v, w = pc.choose_voices({}, {}, {})
        self.assertNotEqual(v["es"], w["es"])
        v, w = pc.choose_voices({}, {"es": es}, {})          # one voice for the whole card
        self.assertEqual((v["es"], w.get("es")), (es, None))
        self.assertIn("en", w)                               # the other language keeps its two voices
        v, w = pc.choose_voices({"voice.en": joe, "answer-voice.en": es}, {}, {"es": joe})
        self.assertEqual((v["en"], w["en"], w["es"]), (joe, es, joe))

    def test_speakable(self):
        self.assertEqual(pc.speakable("El […] mide 3 m²; x².", "es"), "Completa la frase. El hueco mide 3 metros cuadrados; x al cuadrado.")
        self.assertEqual(pc.speakable("The capital is […].", "en"), "Complete the sentence. The capital is…")
        self.assertEqual(pc.speakable("🙂 …", "es"), "")
        self.assertEqual(pc.chapter_name({"front": [{"text": "¿Qué estrella?"}], "card": {"front": {"text": "El […]"}}}), "¿Qué estrella?")
        self.assertEqual(pc.chapter_name({"front": [], "card": {"front": {"text": "a\nb"}}}), "a b")

    def test_units_and_slashes(self):
        for lang, src, want in (
            ("es", "Aire, 343 m/s.", "Aire, 343 metros por segundo."), ("es", "9,8 m/s²", "9,8 metros por segundo al cuadrado"),
            ("es", "Va a 120km/h y pesa 1 kg", "Va a 120 kilómetros por hora y pesa 1 kilogramo"),
            ("es", "300 000 km/s", "300000 kilómetros por segundo"), ("es", "1.250.000 y 3,5 y 2.5", "1250000 y 3,5 y 2.5"),
            ("en", "1,250,000 or 3.5, in 1990, 200 people", "1250000 or 3.5, in 1990, 200 people"), ("es", "La velocidad se mide en m/s", "La velocidad se mide en metros por segundo"),
            ("es", "80 hab/km² y 5 m³", "80 habitantes por kilómetro cuadrado y 5 metros cúbicos"), ("es", "La letra m y la s", "La letra m y la s"),
            ("es", "y/o, blanco/negro, TCP/IP, 3/4", "y o, blanco, negro, TCP IP, 3/4"), ("es", "25 °C a 440 Hz", "25 grados Celsius a 440 hercios"),
            ("en", "Sound travels at 343 m/s, 1 m or 6 ft", "Sound travels at 343 meters per second, 1 meter or 6 feet"),
            ("en", "9.8 m/s² and 20 m²", "9.8 meters per second squared and 20 square meters"),
        ):
            self.assertEqual(pc.speakable(src, lang), want)

    def test_feed_has_no_address_until_served(self):
        ep = {"file": "a ñ&.mp3", "title": "A <b>", "number": 1, "seconds": 61.2, "bytes": 5, "description": "d", "date": "2030-01-01T00:00:00+00:00", "guid": "g"}
        x = pc.feed_xml({"title": "T & U", "language": "es", "episodes": [ep]}, "https://h/p")
        import xml.etree.ElementTree as ET
        item = ET.fromstring(x).find("channel/item")
        self.assertEqual(item.find("enclosure").get("url"), "https://h/p/a%20%C3%B1%26.mp3")
        self.assertEqual(item.find("title").text, "A <b>")


class Packaging(unittest.TestCase):
    def test_shared_script_is_identical(self):
        self.assertEqual(SCRIPT.read_bytes(), (SKILLS / "anki-podcast" / "scripts" / "anki_cards.py").read_bytes())
        a, b = (SKILLS / k / "references" / "search.md" for k in ("anki-export", "anki-podcast"))
        self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_skills_are_self_contained_and_portable(self):
        for md in SKILLS.glob("*/SKILL.md"):
            text = md.read_text(encoding="utf-8")
            self.assertTrue(text.startswith(f"---\nname: {md.parent.name}\n"), md)
            for bad in ("CLAUDE_", "mcp__", "../"):
                self.assertNotIn(bad, text, md)
        self.assertEqual(len(list(SKILLS.glob("*/SKILL.md"))), 2)

    def test_versions_match(self):
        p = ROOT / "plugins" / "anki-skills"
        v = {json.loads((p / d / "plugin.json").read_text(encoding="utf-8"))["version"] for d in (".claude-plugin", ".codex-plugin")}
        self.assertEqual(len(v), 1)
        self.assertIn(f"## {v.pop()}", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
