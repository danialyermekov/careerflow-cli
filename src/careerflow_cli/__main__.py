"""`python -m careerflow_cli`, which is also how a self-update restarts when `careerflow` is not on PATH."""
from careerflow_cli.cli import cli

raise SystemExit(cli())
