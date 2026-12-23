from __future__ import annotations

import typer

from typos.main import typos_app


def test_every_listed_command_carries_examples() -> None:
    """Walk the command tree, so a new subcommand cannot ship without a command to copy."""
    root = typer.main.get_group(typos_app)
    help_texts = {'typos': root.help}
    help_texts.update({f'typos {name}': cmd.help for name, cmd in root.commands.items() if not cmd.hidden})

    missing = [name for name, text in help_texts.items() if 'Examples:' not in (text or '')]
    assert missing == []
