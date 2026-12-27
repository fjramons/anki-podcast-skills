#!/usr/bin/env python3
"""Generate collection.json: an invented set of notes, tagged by several criteria, used to evaluate the skills.

  python make_collection.py            # rewrites collection.json (deterministic)

Everything here is made up or general knowledge. Never add notes taken from anybody's real collection.
"""
import base64
import json
import struct
import zlib
from pathlib import Path

ROOT = "Anki Skills Eval"
notes = []


def add(deck, model, fields, tags, **state):
    notes.append({"key": f"n{len(notes) + 1:03d}", "deck": f"{ROOT}::{deck}", "model": model,
                  "fields": fields, "tags": tags.split(), "state": state})


def basic(deck, q, a, tags, model="ASE Basic", **state):
    add(deck, model, {"Question": q, "Answer": a}, tags, **state)


LEVEL = ["nivel::facil", "nivel::medio", "nivel::dificil"]
PRIO = ["prioridad::alta", "prioridad::media", "prioridad::baja"]

# --- Geography: capitals (reversed notes, Spanish) ---------------------------------------------
CAPITALS = """Francia París Europa|Portugal Lisboa Europa|Italia Roma Europa|Noruega Oslo Europa|Polonia Varsovia Europa
Grecia Atenas Europa|Irlanda Dublín Europa|Finlandia Helsinki Europa|Perú Lima América|Chile Santiago América
Cuba La_Habana América|Uruguay Montevideo América|Canadá Ottawa América|Ecuador Quito América|Japón Tokio Asia
Vietnam Hanói Asia|Mongolia Ulán_Bator Asia|Nepal Katmandú Asia|Egipto El_Cairo África|Kenia Nairobi África
Senegal Dakar África|Ghana Acra África""".replace("\n", "|").split("|")
for i, row in enumerate(CAPITALS):
    country, city, area = row.split()
    slug = {"Europa": "europa", "América": "america", "Asia": "asia", "África": "africa"}[area]
    st = {}
    if i % 5 == 0:
        st["due"] = "0"                                      # due today
    elif i % 5 == 1:
        st["due"] = "7"
    if i in (3, 9, 16):
        st["suspended"] = True
    if i in (4, 13, 19):
        st["flag"] = 1
    if i % 5 < 2:
        st["lapses"], st["ease"] = (i % 4) * 2, 2500 - 150 * (i % 6)
    basic(f"Geografía::{area}", f"¿Cuál es la capital de {country}?", city.replace("_", " ") + ".",
          f"tema::geografia::{slug} {LEVEL[i % 3]} {PRIO[i % 3 if i % 2 else 0]} idioma::es",
          "ASE Reversed" if i % 4 == 0 else "ASE Basic", **st)

# --- Biology (Spanish, with basic formatting) ---------------------------------------------------
BIO = [
    ("¿Qué orgánulo realiza la <b>fotosíntesis</b>?", "El <b>cloroplasto</b>. Contiene clorofila, que absorbe sobre todo luz roja y azul."),
    ("¿Qué función tienen las mitocondrias?", "Producen la mayor parte del ATP mediante la <i>respiración celular</i>."),
    ("¿Qué diferencia a una célula procariota de una eucariota?", "La procariota no tiene núcleo rodeado de membrana.<br>La eucariota sí, además de orgánulos membranosos."),
    ("¿Cuáles son las fases de la mitosis?", "<ol><li>Profase</li><li>Metafase</li><li>Anafase</li><li>Telofase</li></ol>"),
    ("¿Qué bases nitrogenadas hay en el ADN?", "<ul><li>Adenina</li><li>Timina</li><li>Guanina</li><li>Citosina</li></ul>"),
    ("¿Qué es la ósmosis?", "El paso de agua a través de una membrana semipermeable, desde la zona menos concentrada en solutos hacia la más concentrada."),
    ("¿Dónde se sintetizan las proteínas?", "En los ribosomas."),
    ("¿Qué es un <i>enzima</i>?", "Una molécula, casi siempre una proteína, que acelera una reacción química sin consumirse."),
    ("¿Qué gas toman las plantas para la fotosíntesis?", "Dióxido de carbono, CO<sub>2</sub>."),
    ("¿Cuántos cromosomas tiene una célula somática humana?", "46, en 23 pares."),
    ("¿Qué es la meiosis?", "Una división celular que produce gametos con la mitad de cromosomas."),
    ("¿Qué hace el sistema linfático?", "Devuelve líquido a la sangre y participa en la defensa del organismo."),
]
for i, (q, a) in enumerate(BIO):
    basic("Ciencias::Biología", q, a, f"tema::biologia {LEVEL[(i + 1) % 3]} {PRIO[i % 3]} idioma::es examen::junio",
          **({"due": "0", "lapses": i, "ease": 1500 + 50 * i} if i % 3 == 0 else {}))

# --- Cloze (Spanish) ----------------------------------------------------------------------------
CLOZE = [
    "El {{c1::Sol}} es la estrella más cercana a la {{c2::Tierra}}.",
    "La velocidad de la luz en el vacío es de unos {{c1::300 000::número}} kilómetros por segundo.",
    "El planeta más grande del sistema solar es {{c1::Júpiter}} y el más pequeño, {{c2::Mercurio}}.",
    "La luna {{c1::Europa}} de {{c2::Júpiter}} podría tener un océano bajo el hielo.",
    "Un año luz mide {{c1::distancia}}, no {{c2::tiempo}}.",
    "La {{c1::gravedad}} mantiene los planetas en órbita.",
    "La galaxia en la que vivimos se llama {{c1::Vía Láctea}}.",
    "El {{c1::perihelio}} es el punto de la órbita más cercano al Sol; el {{c2::afelio}}, el más lejano.",
    "Las estaciones se deben a la {{c1::inclinación}} del eje terrestre.",
    "La capa visible del Sol se llama {{c1::fotosfera}}.",
]
for i, t in enumerate(CLOZE):
    add("Ciencias::Astronomía", "ASE Cloze", {"Text": t, "Extra": "Repasa el tema 3." if i == 0 else ""},
        f"tema::astronomia {LEVEL[i % 3]} {PRIO[(i + 1) % 3]} idioma::es")

# --- English vocabulary: front in English, back in Spanish (custom note type) --------------------
VOCAB = """serendipity|hallazgo afortunado e inesperado|Finding that bookshop was pure serendipity.
thorough|minucioso, exhaustivo|She did a thorough review of the report.
to overlook|pasar por alto|We must not overlook the small details.
reliable|fiable|This is a reliable source of information.
eventually|finalmente, al final|They eventually found the way home.
actually|en realidad|I actually prefer the smaller one.
to achieve|lograr|You can achieve a lot with ten minutes a day.
borrow|pedir prestado|Can I borrow your umbrella?
lend|prestar|I will lend you my umbrella.
deadline|fecha límite|The deadline is next Friday.
to postpone|aplazar|They had to postpone the meeting.
stubborn|testarudo|My cat is as stubborn as a mule.
to commute|desplazarse a diario al trabajo|I commute by train every day.
sensible|sensato|Wearing a helmet is a sensible decision.
library|biblioteca|The library closes at eight.
to realize|darse cuenta|I didn't realize it was so late.
nevertheless|sin embargo|It was raining; nevertheless, we went out.
hardly ever|casi nunca|He hardly ever watches television.
to look forward to|esperar con ilusión|I look forward to seeing you.
cheerful|alegre|She is always cheerful in the morning.
to run out of|quedarse sin|We have run out of milk.
trustworthy|digno de confianza|A trustworthy friend keeps secrets.""".split("\n")
for i, row in enumerate(VOCAB):
    w, m, e = row.split("|")
    add("Idiomas::Inglés", "ASE Vocabulary", {"Word": w, "Meaning": m, "Example": e},
        f"tema::vocabulario {LEVEL[(i + 2) % 3]} {PRIO[i % 3]} idioma::mixto" + (" falso-amigo" if w in ("actually", "eventually", "sensible", "library", "to realize") else ""),
        **({"due": "0"} if i % 6 == 0 else {}))

# --- Computing, in English ----------------------------------------------------------------------
IT = [
    ("What is the difference between a process and a thread?", "A process has its own memory space. Threads live inside a process and share its memory."),
    ("What does DNS do?", "It translates domain names into IP addresses."),
    ("What is a container image?", "A read-only package with an application and everything it needs to run."),
    ("What does idempotent mean?", "Running the operation several times has the same effect as running it once."),
    ("What is a race condition?", "A bug whose outcome depends on the timing of concurrent operations."),
    ("What is the purpose of a load balancer?", "It spreads incoming requests across several servers."),
    ("What does the HTTP status code 404 mean?", "The server could not find the requested resource."),
    ("What is latency?", "The time between a request and the beginning of its response."),
    ("Which command lists the pods of a cluster?", "<code>kubectl get pods</code>"),
    ("What is a hash function?", "A function that maps data of any size to a value of fixed size."),
    ("What is the difference between TCP and UDP?", "TCP guarantees delivery and order.<br>UDP does not, but it is lighter."),
    ("What is a foreign key?", "A column that refers to the primary key of another table."),
]
for i, (q, a) in enumerate(IT):
    basic("Informática", q, a, f"tema::informatica {LEVEL[i % 3]} {PRIO[(i + 2) % 3]} idioma::en",
          **({"flag": 2} if i in (2, 6) else {}))

# --- History (Spanish, plain) -------------------------------------------------------------------
HIST = """¿En qué año cayó el Imperio romano de Occidente?|En el año 476.
¿En qué año llegó Colón a América?|En 1492.
¿Qué documento firmó Juan sin Tierra en 1215?|La Carta Magna.
¿En qué ciudad comenzó el Renacimiento?|En Florencia.
¿Quién inventó la imprenta de tipos móviles en Europa?|Johannes Gutenberg, hacia 1450.
¿En qué año comenzó la Revolución francesa?|En 1789.
¿Qué batalla puso fin al poder de Napoleón?|La batalla de Waterloo, en 1815.
¿En qué país empezó la Revolución Industrial?|En Gran Bretaña, en el siglo XVIII.
¿Qué muro cayó en 1989?|El Muro de Berlín.
¿Qué civilización construyó Machu Picchu?|La inca.
¿Quién fue la primera persona en viajar al espacio?|Yuri Gagarin, en 1961.
¿En qué año llegó el ser humano a la Luna?|En 1969.""".split("\n")
for i, row in enumerate(HIST):
    q, a = row.split("|")
    basic("Historia", q, a, f"tema::historia {LEVEL[i % 3]} {PRIO[i % 3]} idioma::es examen::junio",
          **({"due": "3"} if i % 4 == 0 else {}))

# --- Edge cases ---------------------------------------------------------------------------------
E = "Casos límite"
basic(E, "Compara el sonido en distintos medios.",
      "<table><tr><th>Medio</th><th>Velocidad</th></tr><tr><td>Aire</td><td>343 m/s</td></tr><tr><td>Agua</td><td>1480 m/s</td></tr><tr><td>Acero</td><td>5960 m/s</td></tr></table>",
      "caso::tabla tema::fisica idioma::es")
basic(E, "Enuncia el teorema de Pitágoras.", r"En un triángulo rectángulo, \(a^2 + b^2 = c^2\).", "caso::formula tema::matematicas idioma::es")
basic(E, "¿Cuál es la fórmula de la ecuación de segundo grado?", r"\[x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}\]", "caso::formula tema::matematicas idioma::es")
add(E, "ASE Cloze", {"Text": r"La derivada de \(x^2\) es \({{c1::2x}}\).", "Extra": ""}, "caso::formula caso::hueco tema::matematicas idioma::es")
basic(E, "¿Cómo se invierte una lista en Python?", "<pre><code>datos = [1, 2, 3]\nprint(datos[::-1])  # &lt;invertida&gt;</code></pre>", "caso::codigo tema::informatica idioma::es")
basic(E, "¿Qué figura es esta?<br><img src=\"ase_triangulo.png\">", "Un triángulo.", "caso::imagen tema::matematicas idioma::es")
basic(E, "¿Qué representa la imagen del reverso?", "<img src=\"ase_triangulo.png\" alt=\"Triángulo azul\">", "caso::imagen tema::matematicas idioma::es")
basic(E, "¿Cómo suena un la de 440 hercios?", "Así: [sound:ase_la440.wav]", "caso::sonido tema::musica idioma::es")
basic(E, "Ficha sin terminar: ¿qué es la entropía?", "", "caso::reverso-vacio tema::fisica idioma::es")
basic(E, "¿Qué significa * en \"5 * 3\", y qué es un nombre_con_guiones_bajos?", "El asterisco es una multiplicación; el guion bajo une palabras: mi_variable_1. Cuesta 5 $ o 4 €, #hashtag, &lt;etiqueta&gt; y C:\\temp.", "caso::simbolos tema::informatica idioma::es")
basic(E, "¿Cómo se dice «<i>break a leg</i>» en español?", "«Mucha suerte». Se dice a los actores antes de salir a escena: <i>Break a leg tonight!</i>", "caso::mezcla tema::vocabulario idioma::mixto")
basic(E, "¿Cuánto mide un campo de fútbol, más o menos?", "Unos 7000 m<sup>2</sup>, es decir, 0,7 hectáreas.", "caso::superindice tema::deporte idioma::es")
basic(E, "¿Cuántos átomos hay en un mol?", "Unos 6,022 × 10<sup>23</sup>.", "caso::superindice tema::quimica idioma::es")
basic(E, "Resume cómo se forma un río, desde su nacimiento hasta la desembocadura.",
      "".join(f"<p>{p}</p>" for p in [
          "Un río nace casi siempre en una zona elevada, donde el agua de la lluvia, del deshielo o de un manantial se junta en pequeños arroyos. En este primer tramo, llamado curso alto, la pendiente es fuerte, el agua corre deprisa y arranca piedras del fondo. Por eso los valles suelen ser estrechos y tener forma de uve.",
          "En el curso medio la pendiente se suaviza. El río recibe afluentes, lleva más caudal y empieza a transportar arena y grava. Aparecen las primeras curvas, llamadas meandros, porque el agua erosiona la orilla exterior de cada curva y deposita sedimentos en la interior.",
          "En el curso bajo el terreno es casi llano. El agua va despacio y suelta los materiales más finos, que forman llanuras fértiles a ambos lados. Muchas ciudades crecieron en estas llanuras porque ofrecían agua, comida y transporte.",
          "Al final, el río llega al mar, a un lago o a otro río. Si deposita más sedimentos de los que el mar puede retirar, se forma un delta. Si las mareas son fuertes y limpian la desembocadura, queda un estuario, ancho y profundo.",
      ]), "caso::texto-largo tema::geografia idioma::es")
basic(E, "Ficha con enlace externo y HTML sucio", "<div><span style=\"color:red\">Mira</span> <a href=\"https://example.org/x?a=1&amp;b=2\">esta página</a></div><div><br></div><div>Fin.&nbsp;</div><img src=\"https://example.org/remota.png\">", "caso::html tema::informatica idioma::es")
basic(E, "¿Quién escribió «Cien años de soledad»?", "Gabriel García Márquez.", "", suspended=False)   # no tags


# --- media --------------------------------------------------------------------------------------
def triangle(size=160):
    rows = b""
    for y in range(size):
        half = int((y - 20) * 0.55) if 20 <= y <= 140 else -1
        rows += b"\0" + b"".join(b"\x1f\x6f\xb4" if abs(x - size // 2) <= half else b"\xff\xff\xff" for x in range(size))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def tone(rate=8000, seconds=0.5, period=18):
    pcm = b"".join(struct.pack("<h", 6000 if (i % period) < period // 2 else -6000) for i in range(int(rate * seconds)))
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)


MODELS = {
    "ASE Basic": {"fields": ["Question", "Answer"], "templates": [["Card 1", "{{Question}}", "{{FrontSide}}<hr id=answer>{{Answer}}"]]},
    "ASE Reversed": {"fields": ["Question", "Answer"], "templates": [
        ["Card 1", "{{Question}}", "{{FrontSide}}<hr id=answer>{{Answer}}"],
        ["Card 2", "{{Answer}}", "{{FrontSide}}<hr id=answer>{{Question}}"]]},
    "ASE Cloze": {"fields": ["Text", "Extra"], "cloze": True, "templates": [["Cloze", "{{cloze:Text}}", "{{cloze:Text}}<br>{{Extra}}"]]},
    "ASE Vocabulary": {"fields": ["Meaning", "Word", "Example"],     # on purpose: the question is not the first field
                       "templates": [["Recognition", "{{Word}}", "{{FrontSide}}<hr>{{Meaning}}{{#Example}}<br><i>{{Example}}</i>{{/Example}}"]]},
}

if __name__ == "__main__":
    out = {"root": ROOT, "models": MODELS, "notes": notes,
           "media": {"ase_triangulo.png": base64.b64encode(triangle()).decode(), "ase_la440.wav": base64.b64encode(tone()).decode()}}
    p = Path(__file__).with_name("collection.json")
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(notes), "notes ->", p.name)
