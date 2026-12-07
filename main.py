"""Convenience launcher for Binary Bot.

The canonical entry points are the installed ``binary-bot`` console script and
``python -m binary_bot.main``. This module only exists so the project can also
be started from a source checkout with ``python main.py``.
"""

from __future__ import annotations

import os
import sys

_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from binary_bot.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
