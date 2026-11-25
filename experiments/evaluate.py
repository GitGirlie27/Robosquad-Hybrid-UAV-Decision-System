"""Evaluate the pipeline on all scenarios against guideline-derived expected labels.

Decision accuracy  : final decision == expected (and landing mode where labelled).
Explanation quality: share of five evidence types the explanation cites
  (rule id, probability, fuzzy rule, ontology axiom/class when relevant, plan when relevant)
  plus whether missing data and conflicts are stated when they occur.
Plain-language score (EXTENSION - explainability module): share of ten checks on the
  supervisor-facing explanation (advice stated, reasons given, each reason located on the
  map, a "why not" answer, a counterfactual, a confidence level, short sentences, no
  jargon, traceable to the reasoning layers, missing data named) + an annotated map exists.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
import warnings
warnings.filterwarnings("ignore")

from robomind import explainability as X
from robomind.config import RESULTS
from robomind.pipeline import load_scenarios, run_scenario


def explanation_score(r: dict) -> tuple[float, list[str]]:
    e = r["explanation"]
    checks = {
        "names rule ids": bool(re.search(r"\br\d+\b", e)),
        "states probabilities": "P(FlightRisk)" in e,
        "names fuzzy rule": bool(re.search(r"\bF\d+\b", e)),
    }
    if r["ontology"]["faults"] or r["readings"].get("zone") in r["ontology"]["nofly"]:
        checks["cites ontology axiom"] = "⊑" in e
    if r.get("final_plan") or r.get("plan"):
        checks["shows plan / infeasibility"] = "Planner" in e
    if any(r["readings"].get(k) is None for k in ("battery", "wind_speed", "obstacle_dist", "gps_hdop")):
        checks["flags missing data"] = "MISSING DATA" in e
    if r["resolution"]["conflicts"]:
        checks["explains conflicts"] = "CONFLICT" in e
    failed = [k for k, v in checks.items() if not v]
    return sum(checks.values()) / len(checks), failed


def main():
    rows, correct, scores, plain = [], 0, [], []
    (RESULTS / "explain").mkdir(parents=True, exist_ok=True)
    for scn in load_scenarios():
        r = run_scenario(scn)
        ok = r["decision"] == scn["expected"]
        if "expected_landing_mode" in scn:
            ok = ok and r["landing_mode"] == scn["expected_landing_mode"]
        s, failed = explanation_score(r)
        ps, _ = X.plain_score(r)
        png = Path(X.annotated_map(r, scn, RESULTS / "explain" / f"{scn['id']}.png"))
        ps = ps if png.exists() else 0.0
        correct += ok; scores.append(s); plain.append(ps)
        rows.append({"id": scn["id"], "scenario": scn["title"], "expected": scn["expected"],
                     "system": r["decision"], "speed": r["speed"], "rule_layer": r["rules"]["decision"],
                     "conflicts": ",".join(c["cid"] for c in r["resolution"]["conflicts"]) or "-",
                     "correct": "yes" if ok else "NO", "expl_score": f"{s:.2f}", "plain_score": f"{ps:.2f}",
                     "guideline": scn["guideline"]})
        (RESULTS / f"{scn['id']}.json").write_text(json.dumps(r, indent=2, default=str), encoding="utf-8")
    n = len(rows)
    rule_only = sum(r["rule_layer"] == r["expected"] for r in rows)
    md = ["# Scenario evaluation\n",
          f"Decision accuracy (hybrid system): **{correct}/{n} = {correct / n:.0%}**  ",
          f"Rule layer alone (no BN/ontology/planner/conflict resolution): {rule_only}/{n} = {rule_only / n:.0%}  ",
          f"Mean explanation-quality score: **{sum(scores) / n:.2f}** (1.00 = every applicable evidence type cited)  ",
          f"Mean plain-language explanation score (extension): **{sum(plain) / n:.2f}** "
          "(1.00 = all ten checks passed and an annotated map was produced)\n",
          "Expected labels are derived by the team from the cited guidelines (column 'guideline'); "
          "they should be reviewed by a domain expert before being reported as expert labels.\n",
          "| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
    md += ["| " + " | ".join(str(v) for v in r.values()) + " |" for r in rows]
    (RESULTS / "evaluation.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Evaluation: accuracy {correct}/{n}, rule-only {rule_only}/{n}, "
          f"explanation {sum(scores) / n:.2f}, plain-language {sum(plain) / n:.2f} -> {RESULTS / 'evaluation.md'}")
    return rows


if __name__ == "__main__":
    main()
