"""Alias of pam_protocol.ed25519. The code lives in pam_protocol/ed25519.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pam_protocol import ed25519 as _module

sys.modules[__name__] = _module
