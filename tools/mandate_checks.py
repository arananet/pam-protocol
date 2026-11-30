"""Alias of physical_action_mandate.mandate_checks. The code lives in physical_action_mandate/mandate_checks.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from physical_action_mandate import mandate_checks as _module

sys.modules[__name__] = _module
