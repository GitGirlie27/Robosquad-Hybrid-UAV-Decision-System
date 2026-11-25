"""Integration arbitration - resolves contradictions between the reasoning layers.

Detects contradictions between the layers (ontology/KG, Prolog rules, Bayesian
network, fuzzy controller, planner, perception sources, human supervisor) and
resolves them with an explicit, explainable precedence policy:

  P1  regulatory / ontology hard constraints   (no-fly zones, CriticalFault recovery axioms)
  P2  safety-critical rules                    (land_now, return_home from hard thresholds)
  P3  probabilistic evidence of high risk      (BN, only when evidence is informative)
  P4  plan feasibility                         (no valid plan -> cannot continue)
  P5  open-world perception                    (any source reporting a hazard counts)
  P6  supervisor override                      (accepted only if no P1/P2 constraint is violated)
  P7  fuzzy speed                              (bounded by the cap of the chosen action)

Within the same precedence, the more conservative action wins (severity order).
Why this suits a UAV: a quadrotor has no passive safe state in the air - every
error costs energy and altitude - so contradictions must be resolved
deterministically, immediately and towards the action with the smallest
worst-case harm, and every override must be auditable.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SEVERITY = {"continue": 0, "slow_down": 1, "reroute": 2, "hold": 3, "return_home": 4, "land_now": 5}
SPEED_CAP = {"continue": 12.0, "slow_down": 5.0, "reroute": 4.0, "hold": 0.0,
             "return_home": 8.0, "land_now": 0.0}
HARD_RULES = {"r20", "r21", "r22", "r23", "r24", "r25", "r26"}   # rules from hard thresholds


def more_conservative(a: str, b: str) -> str:
    return a if SEVERITY[a] >= SEVERITY[b] else b


@dataclass
class Conflict:
    cid: str
    layers: tuple[str, str]
    description: str
    resolution: str
    precedence: str
    action_after: str

    def as_dict(self):
        return self.__dict__.copy()


@dataclass
class Resolution:
    decision: str
    speed: float
    conflicts: list[Conflict] = field(default_factory=list)
    rejected_override: str | None = None

    def as_dict(self):
        return {"decision": self.decision, "speed": self.speed,
                "conflicts": [c.as_dict() for c in self.conflicts],
                "rejected_override": self.rejected_override}


def resolve(rule_out: dict, bn: dict, fuzzy: dict, plan: dict | None, readings: dict,
            onto: dict, override: str | None = None) -> Resolution:
    decision = rule_out["decision"]
    conflicts: list[Conflict] = []
    fired = set(rule_out.get("fired_rules", []))

    def escalate(cid, layers, desc, prec, to_action, how):
        nonlocal decision
        new = more_conservative(decision, to_action)
        conflicts.append(Conflict(cid, layers, desc, how, prec, new))
        decision = new

    # C1 ontology axiom vs rules: a diagnosed fault's recovery axiom demands a stricter action
    from .knowledge import RECOVERY_TO_ACTION
    for fault in onto.get("faults", []):
        if not fault.get("recovery"):
            continue
        required = RECOVERY_TO_ACTION[fault["recovery"][0]]
        if SEVERITY[required] > SEVERITY[decision]:
            crit = " ⊑ CriticalFault" if fault.get("critical") else ""
            escalate("C1", ("ontology", "rules"),
                     f"Diagnosed fault {fault['fault']}{crit} (BN evidence: {fault['evidence']}) requires "
                     f"'{required}' by axiom {fault['axiom']}, but the rule base chose '{decision}'.",
                     "P1", required, "Ontology recovery axiom for a diagnosed fault outranks a rule-base default.")

    # C2 ontology (regulation) vs plan: plan must not enter a no-fly zone
    nofly = onto.get("nofly", set())
    if plan and plan.get("plan"):
        bad = [s for s in plan["plan"] if s.startswith("fly") and s.split()[3] in nofly]
        if bad:
            escalate("C2", ("ontology", "planner"), f"Plan enters no-fly zone: {bad}", "P1", "hold",
                     "Plan rejected; regulation outranks plan efficiency.")

    # C3 BN vs rules: probabilistic high risk while rules continue on defaults
    informative = len(bn.get("evidence", {})) >= 3
    if bn["risk"] == "high" and SEVERITY[decision] < SEVERITY["return_home"]:
        if informative:
            escalate("C3", ("bayes", "rules"),
                     f"BN gives P(FlightRisk=high)={bn['p_risk']['high']:.2f} but rules chose '{decision}'.",
                     "P3", "return_home", "High-risk posterior with >=3 observed nodes escalates to return_home.")
        else:
            conflicts.append(Conflict("C3", ("bayes", "rules"),
                f"BN high risk based on only {len(bn.get('evidence', {}))} observed nodes.",
                "Evidence too weak to override rules; rule decision kept, supervisor alerted.", "P3", decision))
    elif bn["risk"] == "low" and SEVERITY[decision] >= SEVERITY["return_home"] and not (fired & HARD_RULES):
        conflicts.append(Conflict("C3", ("bayes", "rules"),
            f"Rules chose '{decision}' while BN risk is low.", "Rules kept (safety-first).", "P2", decision))

    # C4 planner vs rules: mission plan infeasible -> cannot continue
    if plan is not None and not plan["solvable"]:
        if plan["goal"] == "full_mission" and SEVERITY[decision] < SEVERITY["return_home"]:
            escalate("C4", ("planner", "rules"),
                     f"Rules chose '{decision}' but no valid mission plan exists from {plan['start']} "
                     f"with battery level L{plan['battery_level']} (charger available: {plan['charger']}).",
                     "P4", "return_home", "Infeasible mission -> abandon tasks and return home.")
        elif plan["goal"] == "return_home":
            escalate("C4", ("planner", "rules"),
                     "No valid plan back to base with the remaining battery budget.",
                     "P4", "land_now", "Return impossible -> land at nearest safe spot.")

    # C5 perception contradiction (open-world): camera vs lidar
    lidar = readings.get("obstacle_dist")
    if readings.get("camera_obstacle") and (lidar is None or lidar >= 5.0):
        escalate("C5", ("perception:camera", "perception:lidar"),
                 f"Camera reports an obstacle but LiDAR reports {'nothing' if lidar is None else f'{lidar} m'}. "
                 "Thin objects (wires) are often missed by LiDAR.",
                 "P5", "hold", "Open-world policy: 'not detected' != 'not present'; hold and re-sense.")

    # C6 supervisor override vs safety
    rejected = None
    if override and override != decision:
        if SEVERITY[override] > SEVERITY[decision]:
            conflicts.append(Conflict("C6", ("supervisor", "system"), f"Supervisor requests '{override}'.",
                                      "Accepted: more conservative than system decision.", "P6", override))
            decision = override
        elif fired & HARD_RULES or any(c.precedence in ("P1", "P2") for c in conflicts):
            rejected = override
            conflicts.append(Conflict("C6", ("supervisor", "system"),
                f"Supervisor requests '{override}' but '{decision}' is required by a hard constraint "
                f"({', '.join(sorted(fired & HARD_RULES)) or 'ontology'}).",
                "Override rejected and logged; supervisor must confirm manually.", "P2", decision))
        else:
            conflicts.append(Conflict("C6", ("supervisor", "system"), f"Supervisor requests '{override}'.",
                                      "Accepted: only soft (default) rules were involved.", "P6", override))
            decision = override

    # C7 fuzzy vs rules on speed
    cap = SPEED_CAP[decision]
    fz = fuzzy["speed"]
    if rule_out.get("speed") == "nominal" and fz < SPEED_CAP["slow_down"] and decision == "continue":
        conflicts.append(Conflict("C7", ("fuzzy", "rules"),
            f"Rules allow nominal speed but fuzzy controller outputs {fz} m/s.",
            "Lower (fuzzy) speed used.", "P7", decision))
    elif fz > cap > 0:                     # hold / land_now have no cruise speed: not a conflict
        conflicts.append(Conflict("C7", ("fuzzy", "rules"),
            f"Fuzzy speed {fz} m/s exceeds the {cap} m/s cap for '{decision}'.",
            f"Speed capped at {cap} m/s.", "P7", decision))
    speed = round(min(fz, cap), 2)
    return Resolution(decision, speed, conflicts, rejected)
