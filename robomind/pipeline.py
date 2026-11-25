"""RoboMind-UAV integration pipeline.

simulator -> sensor readings -> BN diagnosis -> ontology fault/zone knowledge
          -> fuzzy speed -> Prolog decision -> PDDL plan -> integration arbitration
          -> final advisory decision -> EXPLAINABILITY MODULE (extension): plain-language
             explanation + annotated map for every decision (advisory to a human supervisor)
"""
from __future__ import annotations

import json
from functools import lru_cache

from . import explainability as X
from . import knowledge as K
from .bayes import Diagnoser
from .config import RESULTS, SCENARIOS, SEED
from .conflict import resolve
from .fuzzy_control import FuzzySpeedController
from .planner import nearest_zone, plan_for_state, return_need_pct
from .rules import build_facts, decide
from .simulator import run_simulation

MISSION_ACTIONS = {"continue", "slow_down", "reroute"}


@lru_cache(maxsize=1)
def _components():
    return Diagnoser(), FuzzySpeedController()


def diagnose_faults(bn: dict, readings: dict) -> list[dict]:
    """Map BN posteriors + readings to ontology fault classes and their recovery axioms."""
    faults = []
    if bn["p_motor_fault"] >= 0.5:
        hot = readings.get("motor_temp") is not None and readings["motor_temp"] > 75
        cls = "MotorOverheatFault" if hot else "MotorFault"
        faults.append({**K.fault_recovery(cls), "evidence": f"P(MotorFault)={bn['p_motor_fault']:.2f}"})
    if bn["p_gps_interference"] >= 0.5:
        faults.append({**K.fault_recovery("GPSLossFault"),
                       "evidence": f"P(GPSInterference)={bn['p_gps_interference']:.2f}"})
    return faults


def run_scenario(scn: dict, seed: int = SEED) -> dict:
    diag, fc = _components()
    zones, nofly = K.zone_coordinates(), K.nofly_zones()
    edges = K.flyable_edges()
    flyable = {a for a, _ in edges} | {b for _, b in edges}

    # 1. simulation & sensing
    readings, sim = run_simulation(scn, zones, nofly, seed=seed)

    # 2. Bayesian diagnosis (missing readings are marginalised)
    bn = diag.diagnose(readings)

    # 3. ontology knowledge for this situation
    faults = diagnose_faults(bn, readings)
    onto = {"nofly": nofly, "faults": faults,
            "zone_hazards": K.zone_hazards(readings["zone"]) if readings.get("zone") else []}

    # 4. fuzzy safe speed (missing inputs replaced by worst case)
    fz = fc.compute(readings.get("wind_speed"), readings.get("battery"), readings.get("obstacle_dist"))

    # 5. rule-based decision
    here = readings["zone"] if readings.get("zone") in flyable else nearest_zone(readings["position"], zones, flyable)
    need = return_need_pct(here, edges)
    override = scn.get("supervisor_override")
    facts = build_facts(readings, bn, nofly, override if override == "hold" else None, need)
    rule_out = decide(facts)

    # 6. planning for the rule decision
    charger = scn.get("charger_available", True)
    gusty = {"zone_windfarm"} if (readings.get("wind_speed") or 0) >= 6 else set()
    plan = None
    if rule_out["decision"] in MISSION_ACTIONS:
        plan = plan_for_state(f"{scn['id']}_mission", readings, "full_mission", charger, gusty)
    elif rule_out["decision"] == "return_home":
        plan = plan_for_state(f"{scn['id']}_rth", readings, "return_home", charger, gusty)

    # 7. integration arbitration between layers (precedence P1-P7)
    res = resolve(rule_out, bn, fz, plan, readings, onto, override)
    final_plan = plan
    if res.decision == "return_home" and (plan is None or plan["goal"] != "return_home"):
        final_plan = plan_for_state(f"{scn['id']}_rth", readings, "return_home", charger, gusty)
    elif res.decision in ("land_now", "hold"):
        final_plan = None

    result = {
        "id": scn["id"], "title": scn["title"], "expected": scn.get("expected"),
        "readings": readings, "bn": bn, "ontology": {"faults": faults, "zone_hazards": onto["zone_hazards"],
                                                      "nofly": sorted(nofly)},
        "fuzzy": fz, "rules": {k: v for k, v in rule_out.items() if k != "explanation"},
        "rule_explanation": rule_out["explanation"], "plan": plan, "final_plan": final_plan,
        "resolution": res.as_dict(), "decision": res.decision, "speed": res.speed,
        "landing_mode": rule_out.get("landing_mode"),
        "trajectory": [list(p) for p in sim.path],
    }
    result["explanation"] = explain(result)          # technical trace (for engineers)
    # 8. explainability module (extension): plain language + visual explanation
    result["plain"] = X.build(result)
    result["plain_text"] = X.to_text(result["plain"])
    return result


def explain(r: dict) -> str:
    rd = r["readings"]
    lines = [f"DECISION: {r['decision'].upper()} at {r['speed']} m/s  (advisory - supervisor confirms)"]
    if r["decision"] == "land_now":
        lines.append(f"  landing mode: {r['landing_mode']}")
    missing = [k for k in ("battery", "wind_speed", "obstacle_dist", "gps_hdop", "motor_temp") if rd.get(k) is None]
    if missing:
        lines.append(f"  MISSING DATA: {', '.join(missing)} -> safe fallbacks applied "
                     "(rules r2/r8/r10/r18/r19, BN marginalisation, fuzzy worst-case)")
    rules = r["rules"]
    lines.append(f"- Rule base: decision '{rules['decision']}' via rules {', '.join(rules['fired_rules'])}; "
                 f"all recommendations {rules['recommendations']}; speed {rules['speed']}"
                 + (f" (exceptions: {', '.join(rules['speed_exceptions'])})" if rules["speed_exceptions"] else ""))
    bn = r["bn"]
    lines.append(f"- Bayesian net: P(FlightRisk)= low {bn['p_risk']['low']:.2f} / medium {bn['p_risk']['medium']:.2f} "
                 f"/ high {bn['p_risk']['high']:.2f} -> risk '{bn['risk']}'; P(MotorFault)={bn['p_motor_fault']:.2f}; "
                 f"evidence {bn['evidence']}" + (f"; unobserved {bn['unobserved']}" if bn["unobserved"] else ""))
    for f in r["ontology"]["faults"]:
        lines.append(f"- Ontology: diagnosed {f['fault']} -> axiom {f['axiom']}"
                     + (" (CriticalFault)" if f["critical"] else ""))
    if rd.get("zone") in r["ontology"]["nofly"]:
        lines.append(f"- Ontology: {rd['zone']} is inferred NoFlyZone (Zone ⊓ ∃hasRegulation.FlightProhibition)")
    fz = r["fuzzy"]
    top = fz["fired"][0] if fz["fired"] else None
    lines.append(f"- Fuzzy: {fz['speed']} m/s" + (f"; strongest rule {top['rule']} (IF {top['if']} THEN {top['then']}, "
                                                    f"strength {top['strength']})" if top else "")
                 + (f"; worst-case substituted for {fz['substituted']}" if fz["substituted"] else ""))
    p = r["final_plan"]
    if p:
        lines.append(f"- Planner ({p['goal']}): " + (f"{p['length']}-step plan: {'; '.join(p['plan'])}"
                                                    if p["solvable"] else "NO VALID PLAN"))
    elif r["plan"] and not r["plan"]["solvable"]:
        lines.append(f"- Planner ({r['plan']['goal']}): NO VALID PLAN")
    elif r["plan"]:
        lines.append(f"- Planner ({r['plan']['goal']}): {r['plan']['length']}-step plan computed for the rule "
                     f"decision, discarded because the final action is '{r['decision']}'")
    for c in r["resolution"]["conflicts"]:
        lines.append(f"- CONFLICT {c['cid']} [{c['layers'][0]} vs {c['layers'][1]}, {c['precedence']}]: "
                     f"{c['description']} => {c['resolution']}")
    return "\n".join(lines)


def load_scenarios() -> list[dict]:
    return json.loads(SCENARIOS.read_text(encoding="utf-8"))


def main(ids: list[str] | None = None) -> list[dict]:
    RESULTS.mkdir(exist_ok=True)
    out = []
    for scn in load_scenarios():
        if ids and scn["id"] not in ids:
            continue
        r = run_scenario(scn)
        out.append(r)
        print(f"\n=== {scn['id']}: {scn['title']} ===\n{r['plain_text']}")
        (RESULTS / "explain").mkdir(exist_ok=True)
        X.annotated_map(r, scn, RESULTS / "explain" / f"{scn['id']}.png")
        (RESULTS / f"{scn['id']}.json").write_text(json.dumps(r, indent=2, default=str), encoding="utf-8")
    return out


if __name__ == "__main__":
    import sys
    main(sys.argv[1:] or None)
