"""Monthly expenses analyzer."""

import sys
from pathlib import Path


def main() -> None:
    """Start the Streamlit UI (``uv run expenses``)."""
    from streamlit.web import cli

    sys.argv = ["streamlit", "run", str(Path(__file__).with_name("app.py")), *sys.argv[1:]]
    sys.exit(cli.main())
