# AGENTS.md

Skills de Anki para agentes (Claude Code, Codex y otros compatibles con el formato estándar de skills), pensadas para compartirse y funcionar en Linux, Windows y macOS.

## Reglas para las skills

- Formato estándar de skill (frontmatter `name` y `description`), sin dependencias de un agente concreto.
- No nombrar herramientas MCP concretas (`mcp__anki__addNote`…): el prefijo depende del nombre que cada usuario dé al servidor y la lista de herramientas, de la implementación (AnkiConnect + `@ankimcp/anki-mcp-server`, add-on AnkiMCP, servidores Python). Describir la operación («lista los mazos», «añade una nota con estos campos») y dejar que el agente elija la herramienta disponible.
- El MCP sirve para explorar (mazos, etiquetas, tipos de nota). Las fichas se extraen con el script de la skill (`anki_cards.py`), que habla con AnkiConnect por HTTP (`http://127.0.0.1:8765`, API versión 6) solo con la biblioteca estándar de Python: así no pasan miles de fichas por el contexto del modelo. Si solo se llega a Anki por MCP, el agente guarda las fichas en JSON y las convierte con `anki_cards.py from-raw`.
- Cada skill es autocontenida: debe funcionar copiada sola a otra carpeta. `anki_cards.py` y `references/search.md` van repetidos en las dos; al cambiar uno, copiarlo a la otra (un test lo comprueba).
- Scripts en Python con `uv run`, sin bash y sin variables propias de un agente (`${CLAUDE_…}`).
- No suponer nombres de tipos de nota ni de campos: Anki los traduce («Básico» con «Anverso»/«Reverso» en español, «Basic» con «Front»/«Back» en inglés). Consultarlos antes (tipos de nota y sus campos) o crear un tipo de nota propio de la skill.
- Sin rutas, nombres de mazos ni datos personales fijados en el código: todo eso es configuración del usuario.
- Antes de borrar, sincronizar o modificar en bloque, pedir confirmación al usuario.

## Entorno de desarrollo

- El MCP `anki` está en `.mcp.json`, en modo solo lectura (opción `--read-only`; la variable `READ_ONLY` no la respeta en la 0.28.1) y sin `sync`, `deleteNotes` ni `gui*` (`DISABLED_TOOLS`) y desactivado por defecto en `.claude/settings.local.json`. Se activa con `/mcp`.
- Desarrollar contra un perfil de Anki de pruebas, nunca contra la colección real.

## Privacidad

- El repositorio es público: ni rutas locales, ni nombres de usuario o de equipo, ni direcciones IP, ni fichas reales. Tampoco en ejemplos, tests, evaluaciones o mensajes de commit.
- La configuración, la caché y las rutas que genera el uso van en la carpeta de configuración del usuario, nunca en la de la skill.
- Los patrones personales que hay que vigilar se escriben en `.privacy-patterns`, que git ignora.
- Antes de cada commit: `python tests/privacy_scan.py`.

## Pruebas

- `python -m unittest discover -s tests`: usa un AnkiConnect simulado, no necesita Anki.
- `python tests/collection/load_collection.py --profile <perfil de pruebas>`: carga en Anki la colección de prueba, que se genera con `make_collection.py`. Con `--remove` la borra.
- `claude plugin validate . --strict`.
- Al cambiar algo que note el usuario, subir la versión en los dos `plugin.json` y anotarlo en `CHANGELOG.md`.
