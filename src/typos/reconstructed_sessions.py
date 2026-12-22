"""The session files of a window, read through `storage` and reconstructed by `analyzer`.

Every command that analyzes typing starts here, so all of them read a window the same way.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from typos.analyzer import Reconstruction
from typos.analyzer import WindowReconstruction
from typos.analyzer import reconstruct
from typos.storage import files_between
from typos.storage import iter_events
from typos.storage import list_session_files


def read_sessions(since: dt.date | None, until: dt.date | None) -> dict[Path, Reconstruction]:
    """Each session file dated in `[since, until)`, read and reconstructed once, keyed by its path."""
    return {path: reconstruct(iter_events(path)) for path in list_session_files(since=since, until=until)}


def window_between(reconstructed: dict[Path, Reconstruction], since: dt.date | None, until: dt.date | None) -> WindowReconstruction:
    """The sessions among `reconstructed` whose files are dated in `[since, until)`."""
    return WindowReconstruction([reconstructed[path] for path in files_between(reconstructed, since, until)])
