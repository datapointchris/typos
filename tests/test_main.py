from __future__ import annotations

import click
import typer

from typos.main import typos_app


def test_every_listed_command_carries_examples() -> None:
    """Walk the command tree, so a new subcommand cannot ship without a command to copy."""
    root = typer.main.get_command(typos_app)
    assert isinstance(root, click.Group)
    commands: dict[str, click.Command] = {'typos': root}
    commands.update({f'typos {name}': cmd for name, cmd in root.commands.items() if not cmd.hidden})

    missing = [name for name, cmd in commands.items() if 'Examples:' not in (cmd.help or '')]
    assert missing == []
