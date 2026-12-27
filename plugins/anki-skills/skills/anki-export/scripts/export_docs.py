#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = ["pypandoc-binary>=1.15,<2", "typst>=0.13,<0.16", "python-docx>=1.1,<2"]
# ///
"""Turn a cards.json (see anki_cards.py) into Markdown, Word and/or PDF. Nothing else to install.

  uv run export_docs.py cards.json --output "Biology" --formats md,docx,pdf --title "Biology"

Layouts: cards (question as a heading, answer below), quiz (all questions, then all answers),
table (two columns, for short cards). Groups: auto (by deck when sorted by deck), deck, tag:PREFIX, none.
The order of the cards is the one in cards.json. Last line: RESULT_OK {json}.
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

LABELS = {"es": {"q": "Pregunta", "a": "Respuesta", "answers": "Respuestas", "questions": "Preguntas", "tags": "Etiquetas", "deck": "Mazo", "lapses": "Fallos", "interval": "Intervalo (días)",
                 "other": "Sin etiqueta", "empty": "(sin respuesta)", "name": "Nombre", "date": "Fecha"},
          "en": {"q": "Question", "a": "Answer", "answers": "Answers", "questions": "Questions", "tags": "Tags", "deck": "Deck", "lapses": "Lapses", "interval": "Interval (days)",
                 "other": "Untagged", "empty": "(no answer)", "name": "Name", "date": "Date"}}
# Card text is data: raw HTML, TeX or attributes in it must never reach the document writers.
READER = ("markdown-raw_html-raw_tex-raw_attribute-native_divs-native_spans-citations-example_lists-smart"
          "-yaml_metadata_block-pandoc_title_block-implicit_figures-header_attributes-fenced_code_attributes"
          "-link_attributes-bracketed_spans-fenced_divs-inline_notes-footnotes-definition_lists-line_blocks"
          "-table_captions+lists_without_preceding_blankline")
IMG = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")


def fail(msg, code=1):
    print(f"[export_docs] ERROR: {msg}", file=sys.stderr)
    raise SystemExit(code)


# ------------------------------------------------------------------ Markdown
def quote(md):
    return "\n".join("> " + x if x.strip() else ">" for x in md.split("\n"))


def heading(level, number, md):
    """First line of the question as heading (headings stay with the next paragraph), the rest below."""
    first, sep, rest = md.partition("\n")
    first = re.sub(r"\\$", "", first).strip()
    if re.match(r"(\$\$|```|\||!\[|> |- |\d+\. )", first):
        first, rest = "", md
    return f"{'#' * level} {number}. {first}".rstrip() + (f"\n\n{rest.strip()}" if rest.strip() else "")


def cell(md):
    md = re.sub(r"\n*```+\n(.*?)\n```+\n*", lambda m: " ".join(f"`{x.strip()}`" for x in m.group(1).split("\n") if x.strip()), md, flags=re.S)
    md = re.sub(r"\$\$(.+?)\$\$", r"$\1$", md, flags=re.S)
    md = re.sub(r"(?m)^\| *(--- *\| *)+$\n?", "", md)
    md = re.sub(r"(?m)^\| (.*) \|$", lambda m: m.group(1).replace(" | ", ", ") + ";", md)
    md = re.sub(r"\\\n(?=!\[)", " ", md)
    return re.sub(r"\s*\n\s*", " ", re.sub(r"\\\n", " / ", md)).strip()


def group_cards(cards, by):
    if by == "none":
        return [("", cards)]
    groups = {}
    for c in cards:
        if by == "deck":
            name = c["deck"].replace("::", " › ")
        else:
            prefix = by[4:].rstrip(":").casefold()
            t = next((t for t in c["tags"] if t.casefold() == prefix or t.casefold().startswith(prefix + "::")), "")
            name = t[len(prefix):].strip(":").replace("::", " › ").replace("_", " ") or t
        groups.setdefault(name, []).append(c)
    if by == "deck":                                         # drop the part every deck shares
        parts = [n.split(" › ") for n in groups]
        k = 0
        while len(parts) > 1 and all(len(p) > k + 1 for p in parts) and len({p[k] for p in parts}) == 1:
            k += 1
        return [(" › ".join(n.split(" › ")[k:]), v) for n, v in groups.items()]
    return list(groups.items())


def details(c, show, L):
    """One line under the answer with what was asked for: deck, tags, tags:PREFIX, lapses, interval."""
    out = []
    for key in show:
        if key == "deck":
            out.append(f"{L['deck']}: {c['deck'].replace('::', ' › ')}")
        elif key in ("lapses", "interval"):
            if key in c["stats"]:
                out.append(f"{L[key]}: {c['stats'][key]}")
        else:
            prefix = key[5:].rstrip(":").casefold()
            tags = [t for t in c["tags"] if not prefix or t.casefold() == prefix or t.casefold().startswith(prefix + "::")]
            if prefix:                                       # "topic::history::rome" -> "history › rome"
                out += [t[len(prefix):].strip(":").replace("::", " › ").replace("_", " ") or t for t in tags]
            elif tags:
                out.append(f"{L['tags']}: " + ", ".join(tags))
    return "_" + re.sub(r"([\\*_`\[\]<>$~^|])", r"\\\1", " · ".join(out)) + "_" if out else ""


def render(cards, a, L):
    out, n, answers = [f"# {a.title}"], 0, []
    groups = group_cards(cards, a.group_by)
    titled = len(groups) > 1
    level = 3 if titled else 2
    if a.layout == "quiz":
        if a.answer_lines:                                   # a test on paper
            out.append(f"{L['name']}: " + r"\_" * 34 + f"  {L['date']}: " + r"\_" * 14)
        out.append(f"## {L['questions']}")
        answers.append(f"## {L['answers']}")
        level = 4 if titled else 3
    for name, items in groups:
        if titled:
            h = "#" * (level - 1) + " " + (name or L["other"])
            out.append(h)
            answers.append(h)
        rows = []
        for c in items:
            n += 1
            q, an = c["front"]["md"] or L["empty"], c["back"]["md"] or L["empty"]
            if extra := details(c, a.show, L):
                an += "\n\n" + extra
            if a.layout == "table":
                rows.append(f"| {n} | {cell(q)} | {cell(an)} |")
            elif a.layout == "quiz":
                out.append(heading(level, n, q) + "\n\n" + "\n\n".join([r"\_" * 60] * a.answer_lines))
                answers.append(heading(level, n, q) + "\n\n" + quote(an))      # with the question: the page stands on its own
            else:
                out.append(heading(level, n, q) + "\n\n" + quote(an))
        if rows:
            out.append("\n".join([f"| N.º | {L['q']} | {L['a']} |" if a.language == "es" else f"| No. | {L['q']} | {L['a']} |",
                                  "|----|:------------------------|:------------------------|", *rows]))
    return "\n\n".join(out + (answers if a.layout == "quiz" else [])) + "\n"


def portable(md):
    """Sub/superscripts as HTML, which every Markdown viewer understands (Pandoc's ~x~ and ^x^ are not common)."""
    parts = re.split(r"(```+\n.*?\n```+|\$\$.+?\$\$|(?<!\\)\$[^$\n]+\$|`[^`\n]+`)", md, flags=re.S)
    for i in range(0, len(parts), 2):
        for ch, tag in (("^", "sup"), ("~", "sub")):
            parts[i] = re.sub(rf"(?<!\\)\{ch}((?:\\.|[^\{ch}\s\\])+)(?<!\\)\{ch}",
                              lambda m, t=tag: f"<{t}>" + m.group(1).replace("\\ ", " ") + f"</{t}>", parts[i])
    return "".join(parts)


# ------------------------------------------------------------------ Word
PAPERS = {"a3": (297, 420), "a4": (210, 297), "a5": (148, 210), "us-letter": (215.9, 279.4), "us-legal": (215.9, 355.6)}  # mm


def to_docx(md, work, target, a):
    import docx
    import pypandoc
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor
    raw = work / "out.docx"
    pypandoc.convert_text(md, "docx", format=READER, outputfile=str(raw), extra_args=[f"--resource-path={work}"])
    d = docx.Document(str(raw))
    for part in d.part.package.iter_parts():                 # Pandoc asks for Aptos, which many computers do not have
        if str(part.partname).startswith("/word/theme/"):
            part._blob = re.sub(rb'(<a:latin typeface=")Aptos[^"]*"', rb'\1Calibri"', part.blob)
    for t in d.tables:                                       # Pandoc's tables have no lines
        pr = t._tbl.tblPr
        b = OxmlElement("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            e = OxmlElement(f"w:{side}")
            for k, v in (("val", "single"), ("sz", "4"), ("space", "0"), ("color", "BFBFBF")):
                e.set(qn(f"w:{k}"), v)
            b.append(e)
        pr.append(b)
    page = d.sections[0]
    page.page_width, page.page_height = (Mm(x) for x in PAPERS[a.paper])
    page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = Mm(22)
    d.styles["Normal"].font.size = Pt(11.5)
    for name, size in (("Title", 20), ("Heading 1", 20), ("Heading 2", 14), ("Heading 3", 12), ("Heading 4", 11.5)):
        if name in [s.name for s in d.styles]:
            f = d.styles[name].font
            f.color.rgb, f.size, f.bold = RGBColor(0x1F, 0x3A, 0x5F), Pt(size), True
    for x in d.paragraphs:                                   # lines to write on: across the whole page
        if re.fullmatch(r"_{20,}", x.text):
            x.text = "\t"
            x.paragraph_format.tab_stops.add_tab_stop(page.page_width - page.left_margin - page.right_margin,
                                                      WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.LINES)
    if a.layout == "quiz":                                   # the answers can be cut off or handed in apart
        last = [x for x in d.paragraphs if x.style.name == "Heading 2" and x.text == a.labels["answers"]]
        if last:
            last[-1].paragraph_format.page_break_before = True
    rpr = d.styles.element.find(qn("w:docDefaults")).find(qn("w:rPrDefault")).find(qn("w:rPr"))
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:val"), {"es": "es-ES", "en": "en-US"}.get(a.language, a.language))
    p = d.core_properties
    p.title, p.author, p.last_modified_by, p.comments = a.title, "", "", ""
    d.save(str(target))


# ------------------------------------------------------------------ PDF
TYPST = """#set document(title: %(title)s)
#set page(paper: %(paper)s, margin: (x: 2.2cm, y: 2.2cm), numbering: "1")
#set text(lang: %(lang)s, size: 11pt)
#set par(justify: false)
#set table(stroke: 0.5pt + luma(190), inset: 6pt)
#show table.cell.where(y: 0): strong
#show figure: set block(breakable: true)
#show heading.where(level: 1): set text(size: 20pt, fill: rgb("#1f3a5f"))
#show heading.where(level: 2): set text(size: 14pt, fill: rgb("#1f3a5f"))
#show heading.where(level: 3): set text(size: 11.5pt, fill: rgb("#1f3a5f"))
#show heading: set block(above: 1.4em, below: 0.7em)
#show raw.where(block: true): it => block(fill: luma(245), inset: 8pt, radius: 3pt, width: 100%%, it)
#show quote.where(block: true): it => block(above: 0.8em, below: 1.1em, inset: (left: 10pt, y: 2pt), stroke: (left: 2pt + luma(200)), width: 100%%, it.body)
#let horizontalrule = line(length: 100%%, stroke: 0.5pt + luma(180))
"""


def to_pdf(md, work, target, a):
    import pypandoc
    import typst
    body = pypandoc.convert_text(md, "typst", format=READER, extra_args=["--wrap=none"])
    if a.layout == "quiz":
        before, sep, after = body.rpartition(f"\n== {a.labels['answers']}\n")
        body = before + ("\n#pagebreak(weak: true)" if sep else "") + sep + after
    head = TYPST % {"title": json.dumps(a.title, ensure_ascii=False), "paper": json.dumps(a.paper),
                    "lang": json.dumps(a.language)}
    src = work / "doc.typ"
    src.write_text(head + body, encoding="utf-8")
    typst.compile(str(src), output=str(target), root=str(work))


# ------------------------------------------------------------------ main
def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cards", type=Path)
    ap.add_argument("--output", type=Path, required=True, help="output path without extension")
    ap.add_argument("--formats", default="md", help="md, docx, pdf (comma separated)")
    ap.add_argument("--title", required=True)
    ap.add_argument("--layout", choices=("cards", "quiz", "table"), default="cards")
    ap.add_argument("--group-by", default="auto", help="auto, deck, tag:PREFIX or none")
    ap.add_argument("--show", default="", help="details under each answer: deck, tags, tags:PREFIX, lapses, interval (comma separated)")
    ap.add_argument("--answer-lines", type=int, default=0, help="quiz layout: blank lines to write on under each question")
    ap.add_argument("--language", default="en", help="language of the labels and of the document (es, en...)")
    ap.add_argument("--paper", default="a4", choices=list(PAPERS))
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    a = ap.parse_args()
    formats = [f.strip().lower().replace("word", "docx").replace("markdown", "md") for f in a.formats.split(",") if f.strip()]
    if not formats or set(formats) - {"md", "docx", "pdf"}:
        fail("--formats accepts md, docx and pdf", 2)
    if a.group_by not in ("auto", "deck", "none") and not a.group_by.startswith("tag:"):
        fail("--group-by accepts auto, deck, tag:PREFIX or none", 2)
    a.show = [k.strip() for k in a.show.split(",") if k.strip()]
    if any(k not in ("deck", "tags", "lapses", "interval") and not k.startswith("tags:") for k in a.show):
        fail("--show accepts deck, tags, tags:PREFIX, lapses and interval", 2)
    data = json.loads(a.cards.read_text(encoding="utf-8"))
    cards = data["cards"]
    if not cards:
        fail("cards.json has no cards")
    if a.group_by == "auto":
        a.group_by = "deck" if data.get("sort", "").split(",")[0].strip() in ("deck", "-deck") else "none"
    a.title = " ".join(a.title.split())
    base = a.output.expanduser().resolve()
    if base.suffix.lower() in (".md", ".docx", ".pdf"):
        base = base.with_suffix("")
    targets = {f: base.with_name(f"{base.name}.{f}") for f in formats}
    if not a.force and (old := [str(t) for t in targets.values() if t.exists()]):
        fail("already exists: " + ", ".join(old) + ". Use another name or --force.", 3)
    base.parent.mkdir(parents=True, exist_ok=True)

    a.labels = LABELS.get(a.language, LABELS["en"])
    md = render(cards, a, a.labels)
    src_dir = a.cards.resolve().parent
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        from urllib.parse import unquote
        images = sorted({unquote(m.group(2)) for m in IMG.finditer(md)})
        for rel in images:
            f = (src_dir / rel).resolve()
            if not f.is_relative_to(src_dir) or not f.is_file():
                fail(f"image not found: {rel} (fetch the cards with --media-dir next to cards.json)")
            for dest in [work / rel] + ([base.parent / rel] if "md" in formats and base.parent != src_dir else []):
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, dest)
        if "md" in formats:
            targets["md"].write_text(portable(md), encoding="utf-8")
        if "docx" in formats:
            to_docx(md, work, targets["docx"], a)
        if "pdf" in formats:
            to_pdf(md, work, targets["pdf"], a)
    print("RESULT_OK " + json.dumps({"files": [str(t) for t in targets.values()], "cards": len(cards), "images": len(images)},
                                    ensure_ascii=False))


if __name__ == "__main__":
    main()
