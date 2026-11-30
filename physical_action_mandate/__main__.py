"""Command line for the PAM reference verifier.

    python -m physical_action_mandate verify bundle.json context.json
    python -m physical_action_mandate vectors path/to/conformance/vectors [-v]

verify prints the failure codes of SPEC.md section 9 and exits 0 only
when there are none, which is the only result that permits movement.
"""
import json, sys

from . import __version__, core, vectors

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 3 and args[0] == "verify":
        with open(args[1]) as f:
            bundle = json.load(f)
        with open(args[2]) as f:
            context = json.load(f)
        codes = core.edge_verify(bundle, context)
        print(json.dumps({"allowed": not codes, "codes": codes}))
        return 0 if not codes else 1
    if len(args) >= 2 and args[0] == "vectors":
        passed, total = vectors.run(args[1], verbose="-v" in args)
        print(f"physical-action-mandate {__version__}: {passed}/{total} conformance vectors passed")
        return 0 if passed == total else 1
    print(__doc__.strip(), file=sys.stderr)
    return 2

if __name__ == "__main__":
    sys.exit(main())
