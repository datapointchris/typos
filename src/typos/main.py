from __future__ import annotations

import datetime as dt
from collections import Counter
from collections.abc import Iterable
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

from typos import installed_commit
from typos import tool_version
from typos.analyzer import WordMisstats
from typos.analyzer import damage_deltas
from typos.analyzer import damage_scores
from typos.analyzer import display_bigram
from typos.analyzer import variance_ns_to_ms
from typos.cached_session_totals import totals_between
from typos.config import data_dir
from typos.reconstructed_sessions import read_sessions
from typos.reconstructed_sessions import window_between
from typos.storage import days_active
from typos.storage import last_written
from typos.storage import list_session_files
from typos.window import Since
from typos.window import Until
from typos.window import comparison_openings
from typos.window import described
from typos.window import resolved


def format_wpm(wpm: float | None) -> str:
    """One decimal place, or `—` where nothing was measured."""
    return '—' if wpm is None else f'{wpm:.1f}'


def format_iki_variance(current_ns2: float | None, prior_ns2: float | None) -> str:
    """This week's variance in ms², with last week's beside it where both were measured."""
    if current_ns2 is None:
        return '—'
    current = variance_ns_to_ms(current_ns2)
    if prior_ns2 is None:
        return f'{current:.0f}ms²'
    prior = variance_ns_to_ms(prior_ns2)
    direction = 'down' if current < prior else 'up'
    return f'{current:.0f}ms²  ({direction} from {prior:.0f}ms² last week)'


def mistyped_words_table(words: Iterable[WordMisstats]) -> Table:
    """One row for each word, in the order given.

    A cell of typed text folds inside its column, so a long URL prints whole. It is a `Text`,
    so the brackets of a markdown link print as typed rather than being read as a style.
    """
    table = Table(show_header=True, header_style='bold')
    table.add_column('word', overflow='fold')
    table.add_column('typed', justify='right')
    table.add_column('corrections', justify='right')
    table.add_column('rate', justify='right')
    for w in words:
        table.add_row(Text(w.word), str(w.typed), str(w.corrections), f'{w.rate * 100:.0f}%')
    return table


ROOT_HELP = """Passive typing analysis from your real prose.

Start with `typos status` to confirm capture is writing sessions, then read `typos report`.

`report` and `problems` both list mistyped words. `report` is the weekly read: totals,
the bigrams costing you the most time, and the top words beneath them. Reach for
`problems --raw` when a word there needs the exact wrong-for-right keys behind it.

Examples:

```text
typos status               confirm capture is writing sessions
typos report               the weekly read
typos report --since 30d   the same read over a month
typos problems --raw       the wrong-for-right keys behind each word
```
"""

typos_app = typer.Typer(no_args_is_help=True, help=ROOT_HELP, rich_markup_mode='markdown')
console = Console()
# Empty states and other diagnostics, so stdout carries only what a command reports.
stderr_console = Console(stderr=True)

# Help sections, named for what their commands are for.
CHECK_CAPTURE_PANEL = 'Check capture'
READ_TYPING_PANEL = 'Read your typing'

Top = Annotated[int, typer.Option('--top', min=0, help='Rows to show in each list.')]


def version_callback(asked: bool) -> None:
    """Print `typos <version>`, with the commit after it for a git install, and exit."""
    if not asked:
        return
    commit = installed_commit()
    typer.echo(f'typos {tool_version()}' + (f' @ {commit[:8]}' if commit else ''))
    raise typer.Exit()


@typos_app.callback()
def root(
    version: bool | None = typer.Option(
        None, '--version', callback=version_callback, is_eager=True, help='Show the installed version and exit.'
    ),
) -> None:
    """Host the options that come before any command."""


@typos_app.command('status', rich_help_panel=CHECK_CAPTURE_PANEL)
def status_cmd() -> None:
    """Show data location, session count, and when a key was last written.

    Type in a buffer under watch_dirs, then run this. A last write from that moment means capture is
    working. The file is named for the day Neovim was opened, so an older date in its name is no fault.

    Examples:

    ```text
    typos status    confirm capture is writing sessions, and where they live
    ```
    """
    sessions = list_session_files()
    console.print(f'data dir: {data_dir()}')
    console.print(f'sessions: {len(sessions)}')
    if latest := last_written(sessions):
        path, at = latest
        console.print(f'latest:   {path.name}, last written {at:%Y-%m-%d %H:%M %Z}')


@typos_app.command('report', rich_help_panel=READ_TYPING_PANEL)
def report_cmd(
    top: Top = 10,
    since: Since = None,
    until: Until = None,
) -> None:
    """Show typing report — totals and top damaging bigrams.

    A bigram is two keys typed one after the other, and `median ms` is its median interval
    between them. Its damage is how often you typed it, times the share of that interval spent
    over your own median across every bigram. A bigram at or under your median scores zero. IKI
    variance is the spread of the inter-key intervals over the last 7 days, beside the 7 before.
    A lower number is a steadier rhythm.

    The 7-day and 30-day WPM, the variance and the weekly deltas end where `--until` does.

    Examples:

    ```text
    typos report                          today and the 7 days before it
    typos report --since 30d --top 20     a month, with longer lists
    typos report --since 15d --until 8d   the 8 days before those, to compare
    ```
    """
    cutoff, until_cutoff = resolved(since, until, dt.datetime.now().astimezone())
    sessions = list_session_files(since=cutoff, until=until_cutoff)
    if not sessions:
        stderr_console.print(
            f'[yellow]no sessions in window ({described(cutoff, until_cutoff)}); '
            'widen --since, or run `typos status` to see where the CLI reads[/yellow]'
        )
        return

    # Every window below but the month ends by until_cutoff and opens no earlier than
    # read_from. So each file in that span is read and reconstructed once, and each window
    # selects its sessions from that read. The month needs only its WPM, so the files older
    # than read_from come in as totals.
    opens = comparison_openings(until_cutoff)
    read_from = None if cutoff is None else min(cutoff, opens.prior_week)
    reconstructed = read_sessions(read_from, until_cutoff)
    window = window_between(reconstructed, cutoff, until_cutoff)
    stats = window.bigram_stats()
    scores = damage_scores(stats)

    current_week = window_between(reconstructed, opens.week, until_cutoff)
    prior_week = window_between(reconstructed, opens.prior_week, opens.week)
    month = window_between(reconstructed, opens.month, until_cutoff).totals()
    if read_from is not None:
        month += totals_between(opens.month, read_from)
    var_current = current_week.iki_variance()
    var_prior = prior_week.iki_variance()

    console.print(f'[bold]typos report — {described(cutoff, until_cutoff)}[/bold]')
    console.print(f'  sessions:     {len(sessions)}')
    console.print(f'  days active:  {days_active(sessions)}')
    console.print(f'  total chars:  {window.chars:,}')
    console.print(f'  bigrams:      {len(stats):,}')
    console.print(f'  corrections:  {len(window.corrections)}')
    console.print(f'  WPM (7d):     {format_wpm(current_week.wpm())}')
    console.print(f'  WPM (30d):    {format_wpm(month.wpm())}')
    console.print(f'  IKI variance: {format_iki_variance(var_current, var_prior)}')
    console.print()

    if not scores:
        stderr_console.print('[yellow]no bigrams yet; type more in a buffer under watch_dirs, or widen --since[/yellow]')
        return

    console.print(f'[bold]top {top} damaging bigrams[/bold]')
    table = Table(show_header=True, header_style='bold')
    table.add_column('bigram')
    table.add_column('count', justify='right')
    table.add_column('median ms', justify='right')
    table.add_column('damage', justify='right')
    for s in scores[:top]:
        table.add_row(
            display_bigram(s.bigram),
            str(s.count),
            f'{s.median_iki_ns / 1_000_000:.0f}',
            f'{s.score:.1f}',
        )
    console.print(table)

    words = window.mistyped_words()
    if words:
        console.print()
        console.print(f'[bold]top {top} mistyped words[/bold]')
        console.print(mistyped_words_table(words[:top]))

    # Damage grows with how often a bigram is typed, so the deltas compare two
    # weeks of equal length whatever --since says. Scoring the whole window
    # against one week would report every bigram as worse on a 30-day report.
    if prior_week.sessions:
        prior_scores = damage_scores(prior_week.bigram_stats())
        current_scores = damage_scores(current_week.bigram_stats())
        improved, worsened = damage_deltas(prior_scores, current_scores)
        if improved:
            console.print()
            console.print('[bold]recently improved (damage down >20% week-over-week)[/bold]')
            for d in improved[:top]:
                console.print(f'  {display_bigram(d.bigram):<6}  {d.prior_score:.1f} → {d.current_score:.1f}')
        if worsened:
            console.print()
            console.print('[bold]recently worsened (damage up >20% week-over-week)[/bold]')
            for d in worsened[:top]:
                console.print(f'  {display_bigram(d.bigram):<6}  {d.prior_score:.1f} → {d.current_score:.1f}')


@typos_app.command('problems', rich_help_panel=READ_TYPING_PANEL)
def problems_cmd(
    top: Top = 10,
    since: Since = None,
    until: Until = None,
    raw: bool = typer.Option(False, '--raw', help='Show the keys deleted and retyped in each word, not its rate.'),
) -> None:
    """Show your most-mistyped words (or raw correction pairs with `--raw`).

    A word's rate is the share of the times you typed it that you then corrected.

    Examples:

    ```text
    typos problems               the words you correct most often this week
    typos problems --raw         the wrong-for-right keys behind those words
    typos problems --since 30d   a month of words, for a steadier ranking
    ```
    """
    cutoff, until_cutoff = resolved(since, until, dt.datetime.now().astimezone())
    window = window_between(read_sessions(cutoff, until_cutoff), cutoff, until_cutoff)
    corrections = window.corrections
    if not corrections:
        stderr_console.print(
            f'[yellow]no corrections in window ({described(cutoff, until_cutoff)}); '
            'widen --since, or run `typos status` to confirm capture is writing[/yellow]'
        )
        return

    if raw:
        counts = Counter((c.word_context, c.wrong, c.right) for c in corrections)
        console.print(f'[bold]top {top} correction pairs[/bold]')
        table = Table(show_header=True, header_style='bold')
        table.add_column('word', overflow='fold')
        table.add_column('wrong', overflow='fold')
        table.add_column('right', overflow='fold')
        table.add_column('count', justify='right')
        for (word, wrong, right), count in counts.most_common(top):
            table.add_row(
                Text(word or '(empty)'),
                Text(display_bigram(wrong) or '(empty)'),
                Text(display_bigram(right) or '(empty)'),
                str(count),
            )
        console.print(table)
        return

    words = window.mistyped_words()
    console.print(f'[bold]top {top} mistyped words[/bold]')
    console.print(mistyped_words_table(words[:top]))
