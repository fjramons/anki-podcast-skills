# anki-podcast-skills

[English](README.md)

Skills para que un agente (Claude Code, Codex u otro compatible con el formato estándar) saque tus fichas de [Anki](https://apps.ankiweb.net) a otros medios, con los filtros y el orden que le pidas:

| Skill | Qué hace | Ejemplo |
|---|---|---|
| **anki-export** | Documentos Markdown, Word o PDF: fichas, cuestionario con respuestas al final o tabla. | «Sácame en PDF las 30 fichas de biología que más fallo» |
| **anki-podcast** | Episodios MP3 que leen la pregunta, dejan una pausa para recordar y dan la respuesta. Se descargan en el móvil con un QR. | «Un podcast con lo que me toca repasar, en episodios de 20 minutos» |

Todo ocurre en tu ordenador: las voces son locales y las fichas no se envían a ningún servicio de voz ni de conversión. El agente sí ve las muestras y las fichas que necesite leer para atender tu petición. Las skills solo leen la colección, nunca la modifican.

## Requisitos

| Requisito | Linux | Windows | macOS |
|---|---|---|---|
| Anki, abierto | Paquete oficial o Flatpak | Instalador oficial | Instalador oficial |
| AnkiConnect | Herramientas → Complementos → Obtener complementos → código `2055492159`, y reiniciar Anki | Igual | Igual |
| [uv](https://docs.astral.sh/uv/) | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `winget install astral-sh.uv` | `brew install uv` |
| Python ≥ 3.10 | Incluido en casi todas las distribuciones | `winget install Python.Python.3.13` | `brew install python` |

Lo demás (Pandoc, Typst, ffmpeg y las voces) se descarga solo la primera vez. Desarrollado en Linux con Claude Code y usado también en Windows con Codex; en macOS solo lo cubren las pruebas automáticas.

## Instalación

**Lo más fácil**: pasa este enlace a tu agente y pídele que instale las skills. Así se instalaron en Codex en Windows:

```text
Instala las skills de https://github.com/fjramons/anki-podcast-skills y comprueba que no falta nada de lo que necesitan.
```

**Claude Code**, con el plugin:

```text
/plugin marketplace add fjramons/anki-podcast-skills
/plugin install anki-skills@anki-podcast-skills
```

**Codex**, con el plugin (estas dos órdenes no se han probado):

```sh
codex plugin marketplace add fjramons/anki-podcast-skills
codex plugin add anki-skills@anki-podcast-skills
```

**Cualquier agente**: copia la carpeta de la skill que quieras, de `plugins/anki-skills/skills/`, a la carpeta de skills de tu agente (en Codex, `.agents/skills/`). Cada una funciona por separado.

## Podcast

- **Duración**: 60 minutos por episodio como máximo, o la que pidas; con «sin límite», un único episodio. Ninguna ficha se corta por la mitad.
- **Voces**: español e inglés, también mezclados en la misma ficha; una voz de mujer pregunta y una de hombre responde. Puedes elegir otras voces de [Piper](https://rhasspy.github.io/piper-samples/).
- **Motor**: si tienes la skill `voiceover` de [claude-media-skills](https://github.com/fjramons/claude-media-skills), se usa; si no, uno incluido.
- **Velocidad**: en paralelo en la CPU, alrededor de un minuto por hora de audio en un portátil reciente. Con GPU NVIDIA y una descarga opcional de 2,3 GB, unas 1,5 veces más rápido.
- **Móvil**: el ordenador sirve una página en tu Wi-Fi con un QR. En Android te suscribes con AntennaPod; en iPhone, con Apple Podcasts, y también puedes oír o descargar episodios sueltos. Usa HTTP sin cifrar dentro de tu red: no lo actives en redes públicas.

## MCP de Anki (opcional, para desarrollo)

Las skills no necesitan ningún MCP. El proyecto declara en `.mcp.json` el servidor comunitario [`@ankimcp/anki-mcp-server`](https://github.com/ankimcp/anki-mcp-server), en modo solo lectura (requiere Node.js ≥ 22.12). Claude Code pide aprobación la primera vez que abres el proyecto. Para tenerlo declarado pero apagado, crea `.claude/settings.local.json` con:

```json
{ "disabledMcpjsonServers": ["anki"] }
```

y actívalo cuando lo necesites con `/mcp`.

## Desarrollo

Reglas y pruebas, en [AGENTS.md](AGENTS.md). Licencia [MIT](LICENSE); componentes de terceros, en [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
