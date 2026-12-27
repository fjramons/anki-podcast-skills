# Voices

By default a woman reads the question and a man the answer: `es_ES-sharvard-medium#1` and `es_ES-davefx-medium` in
Spanish, `en_US-ljspeech-high` and `en_US-norman-medium` in English.

Voices are chosen in this order: `--voice` / `--answer-voice`, the user's settings (`podcast.py config voice.es ...` and
`answer-voice.es`), the defaults of the skill. At each level, a voice without an answer voice is for the whole card. `podcast.py check` shows the ones in use and the ones already downloaded.

A voice is `piper:<name>`, or `piper:<name>#<speaker>` when the model has several speakers. It is downloaded the first
time (60-120 MB). All of them can be heard at https://rhasspy.github.io/piper-samples/.

| Voice | | Licence of its recordings |
|---|---|---|
| `piper:es_ES-davefx-medium` | Spanish (Spain), male | CC0 |
| `piper:es_ES-sharvard-medium#1` | Spanish (Spain), female | CC BY 3.0: if you share the audio, credit the Sharvard corpus, University of Edinburgh (the MP3 files and the feed already do) |
| `piper:en_US-joe-medium` | English (US), male | CC0 |
| `piper:en_US-norman-medium` | English (US), male | public domain |
| `piper:en_US-ljspeech-high` | English (US), female | public domain |
| `piper:en_US-kristin-medium` | English (US), female | public domain |

Studying at home raises no licence question. It matters when the user publishes the audio: other voices may forbid
commercial use, so read their model card at https://huggingface.co/rhasspy/piper-voices first.

- **A single voice**: `--voice es=piper:es_ES-davefx-medium`. **Swapped**: add `--answer-voice es=piper:es_ES-sharvard-medium#1`.
- **Another language**: give its voice and say which fields use it, since only Spanish and English are detected:
  `--voice fr=piper:fr_FR-siwis-medium --field-language Mot=fr`, or `--language fr` for all.
- **To choose by ear**, make a short podcast (`fetch --limit 3`) with each candidate and let the user listen.
- **With the voiceover skill** its other voices work too: `kokoro:<voice>`, `drama:<saved voice>`. They are heavier; see that
  skill. It also fixes words that a voice says badly (`--remember-pronunciation`).
- **Without it**, a word that sounds wrong can be respelled for one card in `spoken.json`.
