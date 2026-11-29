"""Entrypoint for `python -m sprout` invocation."""

import sys
from sprout.cli import main

if __name__ == "__main__":
    sys.exit(main())
