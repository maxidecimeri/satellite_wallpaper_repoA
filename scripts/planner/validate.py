#!/usr/bin/env python3
"""Validate lessons and any observation.json / proposal files against the schemas."""
import json, sys
from pathlib import Path
import jsonschema
ROOT = Path(__file__).resolve().parent.parent.parent
S = ROOT / "config" / "schemas"
schemas = {n: json.loads((S / f"{n}.schema.json").read_text(encoding="utf-8"))
           for n in ("observation_record", "lesson", "hourly_proposal")}
bad = 0
for f in (ROOT / "config" / "lessons").glob("*.json"):
    try: jsonschema.validate(json.loads(f.read_text(encoding="utf-8")), schemas["lesson"]); print(f"[ OK ] lesson {f.name}")
    except jsonschema.ValidationError as e: bad += 1; print(f"[FAIL] {f.name}: {e.message}")
for f in sys.argv[1:]:
    p = Path(f); kind = "hourly_proposal" if "proposal" in p.name else "observation_record"
    try: jsonschema.validate(json.loads(p.read_text(encoding="utf-8")), schemas[kind]); print(f"[ OK ] {kind} {p}")
    except jsonschema.ValidationError as e: bad += 1; print(f"[FAIL] {p}: {e.message}")
sys.exit(1 if bad else 0)
