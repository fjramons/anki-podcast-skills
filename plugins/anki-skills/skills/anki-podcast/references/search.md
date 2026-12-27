# Anki search syntax for this skill

Terms separated by spaces must all match. Put a whole term in quotes when it has spaces: `"deck:Class notes"`. In a
shell, wrap the query in single quotes (in Windows PowerShell too; in `cmd`, use double quotes outside and `\"` inside).

| Request | Query |
|---|---|
| A deck and its subdecks | `"deck:Biology"`; without subdecks, add `"-deck:Biology::*"` |
| A tag and its children | `tag:exam` also finds `exam::june`; prefix: `tag:exam*`; no tags: `tag:none` |
| Either / not | `(tag:a OR tag:b)`, `-tag:c` |
| Text anywhere / whole word / in a field | `dog`, `w:dog`, `Front:*dog*` |
| Ignoring accents | `nc:cancion` |
| Due now (includes overdue) | `is:due`; due within 7 days: `prop:due<=7`; overdue only: `prop:due<0` |
| New, learning, in review | `is:new`, `is:learn`, `is:review` |
| Suspended, buried; leave them out | `is:suspended`, `is:buried`; `-is:suspended -is:buried` |
| Forgotten often | `prop:lapses>=4`; Anki's own mark: `tag:leech` |
| Difficult | `prop:ease<2` (classic scheduler) or `prop:d>0.7` (FSRS) |
| Well known | `prop:ivl>=60` |
| Failed today / this week | `rated:1:1`, `rated:7:1` |
| Studied / added / edited in the last N days | `rated:N`, `added:N`, `edited:N` |
| Flags | `flag:1` red, `2` orange, `3` green, `4` blue, `5` pink, `6` turquoise, `7` purple; any: `-flag:0` |
| Note type, card number | `"note:Basic"`, `card:1` |
| With an image or a sound | `Front:*<img*`, `*[sound:*` |

Hints:

- "The ones I find hardest" is an order plus a limit rather than a filter: `--sort=-lapses,difficulty --limit N`.
- "What I have to review" usually excludes new cards: `is:due`. If the user says "today's cards", ask or say which you took.
- Suspended cards match every search. Leave them out only if the user talks about what they are studying now.
- `difficulty` sorts by ease, lowest first; cards never studied go last.
- A tag criterion such as "by topic" needs the prefix that the user's tags really have (`overview` shows them): group with
  `--group-by tag:PREFIX` and sort with `--sort tag:PREFIX`, both with the same prefix.
- "Failed most" is `lapses`: Anki counts only the times that a card already learned was forgotten, not the failures while
  learning it. Say so when it matters.
- `random` gives the same order every time; change `--seed` for another one.
- In `cards.json` each card has `front` and `back` as objects: `md` (Markdown), `text` (plain), `parts` (text of each
  field), `flags` (`math`, `code`, `image`, `sound`, `table`); and `deck`, `tags`, `stats`.
