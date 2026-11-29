#!/usr/bin/env python3
"""Validate every PAM example against its JSON Schema (Draft 2020-12).

Mapping is explicit: each example file names the schema that governs it.
Exit code 0 means every example is valid.
"""
import json, sys
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
MAP = {
    "operator-profile.json": "operator-profile.schema.json",
    "robot-spot.json": "robot.schema.json",
    "robot-unitree.json": "robot.schema.json",
    "capability-spot.json": "capability.schema.json",
    "capability-unitree.json": "capability.schema.json",
    "skill-inspect-asset.json": "skill.schema.json",
    "model-manifest-gauge-vlm.json": "model-manifest.schema.json",
    "mandate-inspect-pump.json": "mandate.schema.json",
    "mission-inspect-pump.json": "mission.schema.json",
    "evidence-inspect-pump.json": "evidence.schema.json",
    "policy-decision-inspect-pump.json": "policy-decision.schema.json",
}

def main():
    failures = 0
    for ex_name, sch_name in MAP.items():
        schema = json.loads((ROOT / "schemas" / sch_name).read_text())
        Draft202012Validator.check_schema(schema)
        doc = json.loads((ROOT / "examples" / ex_name).read_text())
        errors = sorted(Draft202012Validator(schema).iter_errors(doc),
                        key=lambda e: e.path)
        if errors:
            failures += 1
            print(f"FAIL {ex_name} against {sch_name}")
            for e in errors:
                print("   ", list(e.path), e.message)
        else:
            print(f"OK   {ex_name} against {sch_name}")
    print(f"\n{len(MAP) - failures}/{len(MAP)} examples valid")

    sys.path.insert(0, str(ROOT / "tools"))
    from mandate_checks import semantic_errors
    mandate = json.loads((ROOT / "examples" / "mandate-inspect-pump.json").read_text())
    errs = semantic_errors(mandate)
    if errs:
        failures += 1
        print("FAIL mandate-inspect-pump.json semantic checks")
        for e in errs:
            print("   ", e)
    else:
        print("OK   mandate-inspect-pump.json semantic checks")
    return 1 if failures else 0

if __name__ == "__main__":
    sys.exit(main())
