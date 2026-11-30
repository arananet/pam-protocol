"""Alias of physical_action_mandate.core. The code lives in physical_action_mandate/core.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from physical_action_mandate import core as _module

sys.modules[__name__] = _module
