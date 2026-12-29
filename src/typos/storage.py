from __future__ import annotations

import datetime as dt
import io
import json
import re
from collections.abc import Iterable
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from typing import BinaryIO

from typos.config import sessions_dir

# Applied with `fullmatch` to the whole name, so a renamed copy such as
# `backup-2026-04-26.jsonl` carries no date, and `$` cannot admit a trailing newline.
DATE_FROM_FILENAME = re.compile(r'(\d{4}-\d{2}-\d{2})\.jsonl')

# Returns the JSON value that opens a string and the index where it ends. A read decodes
# one line per keystroke. `json.loads` would scan each stripped line for whitespace around
# the value, and those calls are a large share of what reading a file costs.
decode_leading_json = json.JSONDecoder().raw_decode


def parse_session_date(path: Path) -> dt.date | None:
    m = DATE_FROM_FILENAME.fullmatch(path.name)
    if m is None:
        return None
    return dt.date.fromisoformat(m.group(1))


def list_session_files(since: dt.date | None = None, until: dt.date | None = None) -> list[Path]:
    sd = sessions_dir()
    if not sd.exists():
        return []
    return files_between(sorted(sd.glob('*.jsonl')), since, until)


def files_between(files: Iterable[Path], since: dt.date | None, until: dt.date | None) -> list[Path]:
    """The session files dated in `[since, until)`, in the order given.

    With neither bound every file is in, one whose name carries no date included.
    """
    if since is None and until is None:
        return list(files)
    out: list[Path] = []
    for f in files:
        d = parse_session_date(f)
        if d is None:
            continue
        if since is not None and d < since:
            continue
        if until is not None and d >= until:
            continue
        out.append(f)
    return out


def last_written(files: Iterable[Path]) -> tuple[Path, dt.datetime] | None:
    """The session file written most recently and when, on this machine's clock, or None with no files.

    The plugin names a file for the day Neovim loaded it and appends every key to that file. So a
    file dated days ago may be the one capture is writing now, and only its write time says so.
    """
    written = [(path.stat().st_mtime, path) for path in files]
    if not written:
        return None
    at, path = max(written)
    return path, dt.datetime.fromtimestamp(at).astimezone()


def read_content(path: Path) -> bytes:
    """A session file whole, for a caller that must identify the same bytes it parses with `events_in`."""
    return path.read_bytes()


def iter_events(path: Path) -> Iterator[dict[str, Any]]:
    with path.open('rb') as f:
        yield from events_in(f)


def events_in(session: BinaryIO) -> Iterator[dict[str, Any]]:
    # errors='replace' keeps one malformed byte from ending the read. The plugin
    # writes only valid UTF-8, but a file edited by hand or written by another
    # tool makes no such promise. A line that is not valid JSON is skipped.
    with io.TextIOWrapper(session, encoding='utf-8', errors='replace') as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            try:
                event, end = decode_leading_json(line)
            except json.JSONDecodeError:
                continue
            if end == len(line):
                yield event


def days_active(files: Iterable[Path]) -> int:
    """The distinct days among `files`, leaving out a file whose name carries no date."""
    return len({d for f in files if (d := parse_session_date(f)) is not None})


def append_event(event: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as f:
        f.write(json.dumps(event))
        f.write('\n')
