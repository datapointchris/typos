# typos

## Purpose

`typos` is a passive typing analyzer. It captures keystrokes while you write real prose in
Neovim (auto-on inside the configured `watch_dirs`, which have no default) and surfaces
patterns: damaging bigrams, mistyped words, typing rhythm consistency over time.

The system is explicitly NOT a typing trainer. It instruments the typing you already do.
Practice generation, when implemented, pulls from real captured patterns and your own
prose corpus — never canned word lists.

## Two layers, and storage is the boundary

The capture layer is `lua/typos/init.lua`: a `vim.on_key()` hook that writes append-only JSONL
while the buffer is under a configured `watch_dirs` entry, overridden per session by `:TyposOn`,
`:TyposOff` and `:TyposAuto`. There is no daemon. The analysis layer is `src/typos/`. The CLI
in `main.py` gets a window's sessions from `reconstructed_sessions.py`, which reads each file
through `storage.py` and passes its events to `analyzer.py`. A new command that analyzes typing
starts from the same module. The exception is a window that needs only its WPM, as the days behind
the report's 30-day line do. `cached_session_totals.py` answers that from the character count and
active time it keeps for each file. The analyzer imports neither `storage` nor `config` and reads no
file, and `storage.py` holds no analysis logic. Storage is the boundary: it is the only module in
`src/typos/` that opens a session file, so anything there that needs raw events goes through it.

## The log

README § "The log — append-only JSONL, and the only thing the two halves share" holds the
locations, the event schema, the session-totals cache and why the log is JSONL rather than
SQLite. What an editor needs beyond it:

- `ts_ns` restarts at each boot, so intervals are computed within one session file and never
  across two.
- The format only grows. A new field is optional, and readers ignore keys they do not know. The
  log carries no version field. A change that old readers cannot ignore goes under a new path,
  such as `sessions/v2/`, and the analyzer reads both.
- A session-totals cache entry counts only while its file's content hash matches, because capture
  may still append to an old file. The whole cache is dropped when the code that computes the
  totals changes.

## Why the override and the directory list

README § "The `:Typos` commands" gives the reasons capture follows the buffer's path, and why the
session override is never persisted and has no toggle. The comment below `local state` in
`lua/typos/init.lua` states them where the override lives.

## Damage scoring

Damage is timing alone; no error count enters it. The weight (Amphetype-style) is frequency
times relative slowdown, computed in `analyzer.damage_scores`; README's `typos` section gives
the formula and what each term means.

Reports rank bigrams by damage. Corrections rank words separately, in the mistyped-words
table.

## Anti-features

README § "No dashboard, no live WPM, no keyboard detection" lists what the tool leaves out on
purpose, and why.
