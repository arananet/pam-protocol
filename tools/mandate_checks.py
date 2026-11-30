"""Alias of pam_protocol.mandate_checks. The code lives in pam_protocol/mandate_checks.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pam_protocol import mandate_checks as _module

sys.modules[__name__] = _module
