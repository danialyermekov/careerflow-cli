"""What the command line prints outside its answers."""
import sys

from rich.console import Console
from rich.text import Text

from careerflow_cli.errors import local_message


def print_error(console: Console, cli: dict[str, str], message: object) -> None:
    """An error, on stderr: stdout holds only the answer, which may be piped as JSON or CSV. The message is text, not
    markup: it may quote what the user typed, brackets included."""
    out = Console(stderr=True, no_color=console.no_color) if console.file is sys.stdout else console
    out.print(Text.assemble((f"{cli['error']}:", 'bold #EF4444'), ' ', local_message(message, cli)))
