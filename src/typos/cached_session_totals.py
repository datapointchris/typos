"""The typing totals of whole session files, kept between runs so an unchanged file is parsed once.

A window that needs only its WPM starts here rather than from `reconstructed_sessions`. The cache
holds two numbers for each session file and none of the typed text.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import tempfile
from importlib import resources
from pathlib import Path
from typing import Any

import typer

from typos.analyzer import TypingTotals
from typos.analyzer import WindowReconstruction
from typos.analyzer import reconstruct
from typos.config import cache_dir
from typos.config import sessions_dir
from typos.storage import events_in
from typos.storage import list_session_files
from typos.storage import read_content

# The modules that decide what a session file totals to, and how the cache lays that out.
DERIVING_MODULES = ('storage.py', 'analyzer.py', 'cached_session_totals.py')


def deriving_code() -> str:
    """A hash of the code behind every total.

    The version number cannot stand in for it, because an editable install keeps one version
    across edits.
    """
    package = resources.files('typos')
    return hashlib.sha256(b''.join(package.joinpath(name).read_bytes() for name in DERIVING_MODULES)).hexdigest()


def cache_file() -> Path:
    return cache_dir() / 'session-totals.json'


def stored_by(code: str) -> dict[str, dict[str, Any]]:
    """What the cache holds, by sessions directory and then file name. Empty unless `code` wrote it."""
    try:
        document = json.loads(cache_file().read_bytes())
    except (OSError, ValueError):
        return {}
    if not isinstance(document, dict) or document.get('code') != code:
        return {}
    return document['directories']


def store(code: str, directories: dict[str, dict[str, Any]]) -> None:
    """Replace the cache in one step, so a report running beside this one never reads half of it."""
    target = cache_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=target.parent, prefix=f'{target.name}.')
    partial = Path(name)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as f:
            json.dump({'code': code, 'directories': directories}, f)
        partial.replace(target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def totals_between(since: dt.date, until: dt.date) -> TypingTotals:
    """The totals of every session file dated in `[since, until)`.

    A stored total counts only while the file's content hashes to what it was computed from. Capture
    may still be appending to a file dated weeks ago, so neither the date nor the name can say that.
    """
    total = TypingTotals(chars=0, active_ns=0)
    files = list_session_files(since=since, until=until)
    if not files:
        return total

    code = deriving_code()
    directories = stored_by(code)
    directory = str(sessions_dir().resolve())
    stored = directories.get(directory, {})
    computed: dict[str, Any] = {}
    for path in files:
        content = read_content(path)
        digest = hashlib.sha256(content).hexdigest()
        entry = stored.get(path.name)
        if entry is None or entry['content'] != digest:
            session = WindowReconstruction([reconstruct(events_in(io.BytesIO(content)))]).totals()
            entry = {'content': digest, 'chars': session.chars, 'active_ns': session.active_ns}
            computed[path.name] = entry
        total += TypingTotals(chars=entry['chars'], active_ns=entry['active_ns'])

    if computed:
        present = {path.name for path in list_session_files()}
        directories[directory] = {name: entry for name, entry in (stored | computed).items() if name in present}
        try:
            store(code, directories)
        except OSError as fault:
            typer.echo(f'could not write {cache_file()} ({fault.strerror}), so the next report parses those days again', err=True)
    return total
