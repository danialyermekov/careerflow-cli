"""Mistakes in what the user typed, said in the language of the terminal."""


class LocalError(ValueError):
    """Reads in English for logs and the MCP server; `print_error` finds `key` in the texts of the chosen language."""

    def __init__(self, english: str, key: str, **values: object) -> None:
        super().__init__(english)
        self.key = key
        self.values = values


def local_message(message: object, cli: dict[str, str]) -> str:
    # `raise ValueError(...) from ProfessionNotFoundError` names the tool's arguments; the cause has the plain words.
    cause = getattr(message, '__cause__', None)
    known = message if isinstance(message, LocalError) else cause
    return cli[known.key].format(**known.values) if isinstance(known, LocalError) else str(message)
