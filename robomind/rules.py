"""Bridge to the SWI-Prolog rule base (prolog/uav_rules.pl).

Facts are written to a temporary Prolog file and `report_json/0` is called in a
fresh swipl process, so every decision is reproducible and side-effect free.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from .config import PROLOG_RULES, swipl_path

NUMERIC_SENSORS = ["battery", "wind_speed", "obstacle_dist", "gps_hdop", "visibility",
                   "geofence_dist", "motor_temp"]


def _atom(s: str) -> str:
    return s if s.replace("_", "").isalnum() and s[0].islower() else f"'{s}'"


def build_facts(readings: dict, bn: dict | None = None, nofly: set[str] | None = None,
                supervisor_override: str | None = None, return_need: float | None = None) -> list[str]:
    facts = []
    for s in NUMERIC_SENSORS:
        v = readings.get(s)
        if v is not None:
            facts.append(f"reading({s}, {float(v)})")
    if readings.get("person_detected"):
        facts.append("person_detected")
    if readings.get("zone"):
        facts.append(f"in_zone({_atom(readings['zone'])})")
    for z in sorted(nofly or []):
        facts.append(f"nofly_zone({_atom(z)})")
    if bn:
        facts.append(f"bn_risk({bn['risk']})")
        facts.append(f"bn_motor_fault({bn['p_motor_fault']})")
    if supervisor_override:
        facts.append(f"supervisor_override({_atom(supervisor_override)})")
    if return_need is not None:
        facts.append(f"return_need({float(return_need)})")
    return facts


def decide(facts: list[str], query: str = "uav_rules:report_json") -> dict:
    body = ":- use_module('{}').\n".format(PROLOG_RULES.as_posix())
    body += "".join(f"uav_rules:{f}.\n" for f in facts)
    with tempfile.TemporaryDirectory() as d:
        fp = Path(d) / "facts.pl"
        fp.write_text(body, encoding="utf-8")
        proc = subprocess.run([swipl_path(), "-q", "-g", query, "-t", "halt", str(fp)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"Prolog failed:\n{proc.stderr}\n{proc.stdout}")
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    out["facts"] = facts
    return out


def run_goal(facts: list[str], goal: str) -> str:
    """Run an arbitrary goal (e.g. a why/how query or a trace) and return its printed output."""
    body = ":- use_module('{}').\n".format(PROLOG_RULES.as_posix())
    body += "".join(f"uav_rules:{f}.\n" for f in facts)
    with tempfile.TemporaryDirectory() as d:
        fp = Path(d) / "facts.pl"
        fp.write_text(body, encoding="utf-8")
        proc = subprocess.run([swipl_path(), "-q", "-g", goal, "-t", "halt", str(fp)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
    return proc.stdout + proc.stderr
