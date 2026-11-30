"""Alias of physical_action_mandate.ed25519. The code lives in physical_action_mandate/ed25519.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from physical_action_mandate import ed25519 as _module

sys.modules[__name__] = _module
