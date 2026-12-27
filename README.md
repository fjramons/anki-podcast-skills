# anki-podcast-skills

[Español](README.es.md)

Skills that let an agent (Claude Code, Codex or any other that supports the standard skill format) take your [Anki](https://apps.ankiweb.net) cards to other media, with the filters and the order you ask for:

| Skill | What it does | Example |
|---|---|---|
| **anki-export** | Markdown, Word or PDF documents: cards, a quiz with the answers at the end, or a table. | "A PDF with the 30 biology cards I fail the most" |
| **anki-podcast** | MP3 episodes that read the question, leave a pause to recall and give the answer. Download them to your phone with a QR code. | "A podcast with what I have to review, in 20-minute episodes" |

Everything runs on your computer: the voices are local and no speech or conversion service receives your cards. Your agent does see the samples and the cards it needs to read to do what you ask. The skills only read your collection; they never change it.

## Requirements

| Requirement | Linux | Windows | macOS |
|---|---|---|---|
| Anki, open | Official package or Flatpak | Official installer | Official installer |
| AnkiConnect | Tools → Add-ons → Get Add-ons → code `2055492159`, then restart Anki | Same | Same |
| [uv](https://docs.astral.sh/uv/) | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | `winget install astral-sh.uv` | `brew install uv` |
| Python ≥ 3.10 | Included in most distributions | `winget install Python.Python.3.13` | `brew install python` |

The rest (Pandoc, Typst, ffmpeg and the voices) is downloaded the first time it is needed. Developed on Linux with Claude Code and also used on Windows with Codex; macOS is covered only by the automated tests.

## Install

**The easy way**: give your agent this link and ask it to install the skills. This is how they were installed in Codex on Windows:

```text
Install the skills from https://github.com/fjramons/anki-podcast-skills and check that everything they need is in place.
```

**Claude Code**, as a plugin:

```text
/plugin marketplace add fjramons/anki-podcast-skills
/plugin install anki-skills@anki-podcast-skills
```

**Codex**, as a plugin (these two commands have not been tested):

```sh
codex plugin marketplace add fjramons/anki-podcast-skills
codex plugin add anki-skills@anki-podcast-skills
```

**Any agent**: copy the folder of the skill you want, from `plugins/anki-skills/skills/`, to your agent's skills folder (`.agents/skills/` in Codex). Each one works on its own.

## Podcast

- **Length**: episodes of 60 minutes at most, or whatever you ask for; "no limit" gives a single episode. No card is cut in half.
- **Voices**: Spanish and English, also mixed in the same card; a woman asks and a man answers. You can choose other [Piper](https://rhasspy.github.io/piper-samples/) voices.
- **Engine**: the `voiceover` skill of [claude-media-skills](https://github.com/fjramons/claude-media-skills) if you have it, otherwise a built-in one.
- **Speed**: parallel on the CPU, around a minute per hour of audio on a recent laptop. About 1.5 times as fast with an NVIDIA GPU and an optional 2.3 GB download.
- **Phone**: the computer serves a page on your Wi-Fi with a QR code. On Android you subscribe with AntennaPod; on an iPhone, with Apple Podcasts, and you can also play or download single episodes. It uses plain HTTP inside your network: do not start it on public networks.

## Anki MCP server (optional, for development)

The skills need no MCP server. The project declares the community server [`@ankimcp/anki-mcp-server`](https://github.com/ankimcp/anki-mcp-server) in `.mcp.json`, read-only (it needs Node.js ≥ 22.12). To keep it declared but off, create `.claude/settings.local.json` with `{ "disabledMcpjsonServers": ["anki"] }` and turn it on with `/mcp`.

## Development

Rules and tests are in [AGENTS.md](AGENTS.md). [MIT](LICENSE) license; third-party components in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
