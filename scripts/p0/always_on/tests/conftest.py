"""pytest configuration for always_on tests.

Inserts the repo root onto sys.path so that ``scripts.p0.always_on.*``
imports resolve without per-test-file path manipulation.
"""
import sys
from pathlib import Path

# scripts/p0/always_on/tests/ -> repo root is four levels up
_REPO_ROOT = Path(__file__).parent.parent.parent.parent.resolve()
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
