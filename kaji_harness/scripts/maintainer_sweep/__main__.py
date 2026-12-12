"""``python -m kaji_harness.scripts.maintainer_sweep`` entry point."""

from __future__ import annotations

import sys

from kaji_harness.scripts.maintainer_sweep.cli import main

if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
