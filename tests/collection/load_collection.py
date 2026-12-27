#!/usr/bin/env python3
"""Load collection.json into a TEST profile of Anki through AnkiConnect.

  python load_collection.py --profile "Test"             # adds the notes that are missing
  python load_collection.py --profile "Test" --volume 400  # plus 400 generated notes, for long episodes
  python load_collection.py --profile "Test" --remove    # deletes only the notes of this collection

It writes only if the named profile is the one open in Anki, and only in the deck "Anki Skills Eval",
with notes tagged ase-eval and note types that start with "ASE ".
"""
import argparse
import json
import urllib.request
from pathlib import Path

TAG = "ase-eval"


def call(action, **params):
    req = urllib.request.Request("http://127.0.0.1:8765", json.dumps({"action": action, "version": 6, "params": params}).encode())
    r = json.load(urllib.request.urlopen(req, timeout=120))
    if r["error"]:
        raise SystemExit(f"{action}: {r['error']}")
    return r["result"]


def volume(root, n):
    """Plain arithmetic notes with some text, only to have hours of audio."""
    for i in range(n):
        a, b = 12 + i, 3 + i % 17
        yield {"key": f"v{i + 1:04d}", "deck": f"{root}::Volumen", "model": "ASE Basic", "state": {},
               "fields": {"Question": f"Ejercicio {i + 1}. Un almacén recibe {a} cajas y cada caja contiene {b} piezas. ¿Cuántas piezas hay en total?",
                          "Answer": f"Hay {a * b} piezas. Se obtiene multiplicando {a} cajas por {b} piezas de cada caja."},
               "tags": ["volumen", "idioma::es"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--volume", type=int, default=0)
    ap.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    active = call("getActiveProfile")
    if active != a.profile:
        raise SystemExit("The profile open in Anki is not the one given with --profile: nothing was changed.")
    col = json.loads(Path(__file__).with_name("collection.json").read_text(encoding="utf-8"))
    mine = f'tag:{TAG} "deck:{col["root"]}"'
    if a.remove:
        ids = call("findNotes", query=mine)
        call("deleteNotes", notes=ids)
        print("removed", len(ids))
        return
    have = set(call("modelNames"))
    for name, m in col["models"].items():
        if name not in have:
            call("createModel", modelName=name, inOrderFields=m["fields"], isCloze=m.get("cloze", False),
                 cardTemplates=[{"Name": n, "Front": f, "Back": b} for n, f, b in m["templates"]])
    for name, data in col["media"].items():
        call("storeMediaFile", filename=name, data=data)
    todo = col["notes"] + list(volume(col["root"], a.volume))
    present = {t for n in call("notesInfo", notes=call("findNotes", query=mine)) for t in n["tags"] if t.startswith("ase-id::")}
    todo = [n for n in todo if f"ase-id::{n['key']}" not in present]
    for d in sorted({n["deck"] for n in todo}):
        call("createDeck", deck=d)
    ids = []
    for i in range(0, len(todo), 100):
        ids += call("addNotes", notes=[{"deckName": n["deck"], "modelName": n["model"], "fields": n["fields"],
                                        "tags": n["tags"] + [TAG, f"ase-id::{n['key']}"], "options": {"allowDuplicate": True}}
                                       for n in todo[i:i + 100]])
    for n, nid in zip(todo, ids):
        s = n["state"]
        if not nid or not any(s.values()):
            continue
        cards = call("findCards", query=f"nid:{nid}")
        if "due" in s:
            call("setDueDate", cards=cards, days=s["due"])
        for c in cards:
            vals = {k2: s[k] for k, k2 in (("flag", "flags"), ("lapses", "lapses"), ("ease", "factor")) if k in s}
            if vals:
                call("setSpecificValueOfCard", card=c, keys=list(vals), newValues=list(vals.values()), warning_check=True)
        if s.get("suspended"):
            call("suspend", cards=cards)
    print("added", sum(1 for i in ids if i), "of", len(todo))


if __name__ == "__main__":
    main()
