#!/usr/bin/env python3
"""Run the conformance vectors against the Python reference library."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from physical_action_mandate import vectors

def main():
    passed, total = vectors.run(ROOT / "conformance" / "vectors", verbose="-v" in sys.argv)
    print(f"python reference: {passed}/{total} conformance vectors passed")
    return 0 if passed == total else 1

if __name__ == "__main__":
    sys.exit(main())
