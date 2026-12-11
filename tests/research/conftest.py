"""Research-path tests need the ``research`` extra (scikit-learn, scipy, pandas).

Without it these files are not collected at all, so ``pytest`` on a deploy-only
environment (the CI matrix, a user's install) does not fail at import time.
"""

from __future__ import annotations

import importlib.util

_NEEDED = ("pandas", "sklearn", "scipy")
collect_ignore_glob = (
    [] if all(importlib.util.find_spec(name) for name in _NEEDED) else ["test_*.py"]
)
