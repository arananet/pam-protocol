"""Alias of pam_protocol.core. The code lives in pam_protocol/core.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pam_protocol import core as _module

sys.modules[__name__] = _module
