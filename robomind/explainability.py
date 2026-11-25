"""EXTENSION - explainability module.

For EVERY decision the pipeline makes, this module produces

  1. a plain-language explanation for the human supervisor (no rule ids, no logic symbols):
       * the advice in one sentence ("Return to base at 4 m/s")
       * the numbered reasons behind it, each traced back to the layer that produced it
       * contrastive answers ("Why not continue?", "Why not land immediately?")
       * counterfactuals ("What would change the advice?")
       * the information that was missing and the safe assumption made instead
       * a confidence statement built from how far the reasoning layers agree
  2. a visual explanation: an annotated map (results/explain/<id>.png) in which every
     numbered reason is pinned to the place it refers to (the obstacle, the person,
     the no-fly zone, the drone itself, the base), plus the flown path and the advised route.

The technical trace (rule ids, probabilities, axioms, plan steps) stays available in
result["explanation"]; every plain reason keeps a `refs` list that links back to it.

Why it suits a quadrotor UAV: the supervisor watches a fast-moving aircraft from the ground
and must confirm or override within seconds. A spatial picture ("the tree HERE, the no-fly
zone THERE") is read faster than a proof tree, and the contrastive "why not continue?" answers
exactly the question an operator asks when a drone aborts a mission.
"""
from __future__ import annotations

import re
import textwrap

from .config import CELL_M, GRID_SIZE, ROOT

# ------------------------------------------------------------------ vocabulary
ACTION_PLAIN = {"continue": "continue the mission", "slow_down": "slow down and carry on",
                "reroute": "go around the hazard", "hold": "hover in place",
                "return_home": "return to base", "land_now": "land now"}
ACTION_TITLE = {"continue": "Continue the mission", "slow_down": "Slow down and carry on",
                "reroute": "Go around the hazard", "hold": "Hover in place",
                "return_home": "Return to base", "land_now": "Land now"}
FAULT_PLAIN = {"MotorOverheatFault": "an overheating motor", "MotorFault": "a motor fault",
               "GPSLossFault": "loss of the GPS signal"}
RISK_TO_ACTION = {"low": "continue", "medium": "slow_down", "high": "return_home"}
SEVERITY = ["continue", "slow_down", "reroute", "hold", "return_home", "land_now"]


def _thresholds() -> dict[str, float]:
    """Read the thresholds from the Prolog rule base so both layers use the same numbers."""
    txt = (ROOT / "prolog" / "uav_rules.pl").read_text(encoding="utf-8")
    return {k: float(v) for k, v in re.findall(r"^threshold\((\w+),\s*([\d.]+)\)", txt, re.M)}


T = _thresholds()


def _n(v: float | None, d: int = 1) -> str:
    if v is None:
        return "?"
    return f"{v:.{d}f}".rstrip("0").rstrip(".") if d else f"{v:.0f}"


def _pct(p: float) -> str:
    return f"{round(100 * p)} %"


# ------------------------------------------------------------------ reasons
def _rule_factors(r: dict) -> list[dict]:
    """Plain-language reasons for the conditions the rule base actually used."""
    rd, bn = r["readings"], r["bn"]
    fired = set(r["rules"]["fired_rules"])
    need = next((float(m) for f in r["rules"].get("facts", [])
                 for m in re.findall(r"return_need\(([\d.]+)\)", f)), None)
    out = []

    def add(rule, text, short, tag, anchor, cf, layer="rules"):
        if rule in fired:
            out.append({"text": text, "short": short, "tag": tag, "anchor": anchor,
                        "counterfactual": cf, "layer": layer, "refs": [rule]})

    w, b, d = rd.get("wind_speed"), rd.get("battery"), rd.get("obstacle_dist")
    add("r3", f"Wind is {_n(w)} m/s, above the {_n(T['high_wind'], 0)} m/s limit this drone can safely fly in.",
        "the wind is above the safe limit", f"wind {_n(w)} m/s", "uav",
        f"the wind dropped below {_n(T['high_wind'], 0)} m/s")
    add("r36", f"Wind is {_n(w)} m/s. That is moderate ({_n(T['moderate_wind'], 0)}-{_n(T['high_wind'], 0)} m/s), "
        "so the drone needs extra control margin.", "the wind is moderate", f"wind {_n(w)} m/s", "uav",
        f"the wind fell below {_n(T['moderate_wind'], 0)} m/s")
    add("r5", f"Battery is at {_n(b)} %, below the {_n(T['critical_batt'], 0)} % emergency reserve.",
        "the battery is almost empty", f"battery {_n(b)} %", "uav",
        f"the battery were above the {_n(T['critical_batt'], 0)} % emergency reserve (only a recharge can do that)")
    add("r6", f"Battery is at {_n(b)} %. Flying home needs about {_n(need)} % plus a "
        f"{_n(T['batt_reserve'], 0)} % reserve.", "the battery is only just enough to get home",
        f"battery {_n(b)} %", "base",
        f"the battery were above {_n((need or 0) + T['batt_reserve'] + 1, 0)} %")
    add("r6b", f"Battery is at {_n(b)} %, below 30 %.", "the battery is low", f"battery {_n(b)} %", "base",
        "the battery were above 30 %")
    add("r7", f"An obstacle is {_n(d)} m away, closer than the {_n(T['obstacle_near'], 0)} m the drone needs to stop.",
        "an obstacle is inside the stopping distance", f"obstacle {_n(d)} m", "obstacle",
        f"the path ahead were clear for more than {_n(T['obstacle_near'], 0)} m")
    add("r8", "The obstacle sensor (LiDAR) is not reporting. The system cannot know whether the path is "
        "clear, so it does not assume that it is.", "the obstacle sensor is offline", "LiDAR offline", "uav",
        "the LiDAR came back online")
    add("r9", f"GPS accuracy is poor (HDOP {_n(rd.get('gps_hdop'))}, limit {_n(T['poor_gps_hdop'], 0)}), "
        "so the position estimate is unreliable.", "the GPS position is unreliable",
        f"GPS HDOP {_n(rd.get('gps_hdop'))}", "uav", "GPS accuracy recovered (HDOP below 5)")
    add("r10", "GPS is not reporting, so the drone does not know exactly where it is.",
        "the GPS is offline", "GPS offline", "uav", "the GPS came back online")
    add("r39", f"Visibility is {_n(rd.get('visibility'), 0)} m, below the {_n(T['min_visibility'], 0)} m minimum.",
        "visibility is too low", f"visibility {_n(rd.get('visibility'), 0)} m", "uav",
        f"visibility rose above {_n(T['min_visibility'], 0)} m")
    add("r25", f"The drone is inside a no-fly zone ({str(rd.get('zone')).replace('zone_', '')}).",
        "the drone is inside a no-fly zone", "inside no-fly zone", "nofly", "the drone were outside the zone")
    add("r31", f"The drone is {_n(rd.get('geofence_dist'), 0)} m from a no-fly zone, inside the "
        f"{_n(T['geofence_warn'], 0)} m safety buffer.", "it is too close to a no-fly zone",
        f"no-fly zone {_n(rd.get('geofence_dist'), 0)} m", "nofly",
        f"the route kept more than {_n(T['geofence_warn'], 0)} m from the zone")
    add("r42", f"The drone is {_n(rd.get('geofence_dist'), 0)} m from a no-fly zone, so it flies more slowly.",
        "it is near a no-fly zone", f"no-fly zone {_n(rd.get('geofence_dist'), 0)} m", "nofly",
        f"the drone were more than {_n(T['geofence_warn'], 0)} m from the zone")
    add("r14", f"Motor temperature is {_n(rd.get('motor_temp'))} °C, above the {_n(T['motor_hot'], 0)} °C limit.",
        "the motor is overheating", f"motor {_n(rd.get('motor_temp'))} °C", "uav", "the motor cooled down")
    add("r37", "A person is below the flight path, so the drone keeps a lower speed.",
        "a person is below the flight path", "person below", "person", "nobody were below the path")
    add("r16", f"The risk model rates this flight as high risk ({_pct(bn['p_risk']['high'])} chance).",
        "the overall flight risk is high", f"risk high {_pct(bn['p_risk']['high'])}", "uav",
        "the symptoms (vibration, drift, battery drain) went back to normal", layer="risk model")
    add("r17", f"The risk model rates this flight as medium risk ({_pct(bn['p_risk']['high'])} chance of high risk), "
        "so the drone slows down as a precaution.", "the flight risk is raised", "risk medium", "uav",
        "the risk model rated the flight as low risk", layer="risk model")
    add("r26", "The battery reading is missing, so the remaining flight time cannot be checked.",
        "the battery reading is missing", "battery unknown", "base", "the battery reading came back")
    add("r41", "The wind sensor is not reporting, so the system assumes strong wind and slows down.",
        "the wind is unknown", "wind unknown", "uav", "the wind sensor came back online")
    add("r29", "The supervisor asked the drone to hold position.", "the supervisor asked it to hold",
        "supervisor: hold", "uav", "the supervisor withdrew the hold request", layer="supervisor")
    return out


def _conflict_factors(r: dict) -> list[dict]:
    rd, bn = r["readings"], r["bn"]
    out = []
    for c in r["resolution"]["conflicts"]:
        cid = c["cid"]
        if cid == "C1":
            f = next((f for f in r["ontology"]["faults"] if f["fault"] in c["description"]), None)
            name = f["fault"] if f else "a fault"
            p = bn["p_gps_interference"] if "GPS" in name else bn["p_motor_fault"]
            out.append({"text": f"The diagnosis points to {FAULT_PLAIN.get(name, name)} ({_pct(p)} likely). "
                                f"The safety knowledge base says this fault must be handled by the drone "
                                f"choosing to {ACTION_PLAIN[c['action_after']]}. That overrides the rule base, "
                                f"which had chosen to {ACTION_PLAIN[r['rules']['decision']]}.",
                        "short": f"the diagnosis shows {FAULT_PLAIN.get(name, name)}",
                        "tag": f"{FAULT_PLAIN.get(name, name).split(' ', 1)[1]} {_pct(p)}",
                        "anchor": "uav", "counterfactual": "the fault diagnosis cleared",
                        "layer": "ontology + risk model", "refs": ["C1"]})
        elif cid == "C2":
            out.append({"text": "The planned route crossed a no-fly zone, so it was rejected.",
                        "short": "the route crossed a no-fly zone", "tag": "route enters no-fly",
                        "anchor": "nofly", "counterfactual": "a route around the zone were found",
                        "layer": "ontology + planner", "refs": ["C2"]})
        elif cid == "C3" and c["action_after"] != r["rules"]["decision"]:
            out.append({"text": f"The risk model gives a {_pct(bn['p_risk']['high'])} chance of high risk, "
                                "which is enough to end the mission.", "short": "the flight risk is high",
                        "tag": f"risk {_pct(bn['p_risk']['high'])}", "anchor": "uav",
                        "counterfactual": "the risk dropped", "layer": "risk model", "refs": ["C3"]})
        elif cid == "C4":
            p = r.get("plan") or {}
            if p.get("goal") == "return_home":
                txt, short = "There is not enough battery left to reach base.", "base cannot be reached"
            else:
                why = " because the charging pad is unavailable" if p.get("charger") is False else ""
                txt = f"The remaining tasks cannot be finished with the battery left{why}."
                short = "the mission can no longer be finished"
            out.append({"text": txt, "short": short, "tag": "no valid plan", "anchor": "base",
                        "counterfactual": "the charging pad came back" if p.get("charger") is False
                        else "more battery were available", "layer": "planner", "refs": ["C4"]})
        elif cid == "C5":
            lidar = rd.get("obstacle_dist")
            out.append({"text": "The camera sees an obstacle (possibly wires) that the LiDAR does not "
                                f"({'no reading' if lidar is None else f'LiDAR says {_n(lidar)} m clear'}). "
                                "Thin objects are often missed by LiDAR, so the system assumes the obstacle is real.",
                        "short": "the camera sees an obstacle the LiDAR misses", "tag": "camera: obstacle",
                        "anchor": "ahead", "counterfactual": "a second look confirmed the path is clear",
                        "layer": "perception", "refs": ["C5"]})
        elif cid == "C6":
            ov = r["resolution"].get("rejected_override")
            if ov:
                out.append({"text": f"The supervisor asked the drone to {ACTION_PLAIN[ov]}. That would break a hard "
                                    "safety limit, so the request was declined and logged.",
                            "short": "the supervisor's request would break a safety limit",
                            "tag": f"override '{ov}' declined", "anchor": "uav",
                            "counterfactual": "the safety limit were no longer exceeded",
                            "layer": "supervisor", "refs": ["C6"]})
            else:
                out.append({"text": f"The supervisor asked the drone to {ACTION_PLAIN[c['action_after']]}, "
                                    "and the request was accepted.", "short": "the supervisor asked for it",
                            "tag": "supervisor request", "anchor": "uav",
                            "counterfactual": "the supervisor withdrew the request",
                            "layer": "supervisor", "refs": ["C6"]})
    return out


def _speed_sentence(r: dict) -> str:
    s, dec, fz = r["speed"], r["decision"], r["fuzzy"]
    if dec == "land_now":
        how = ("move sideways away from the person, then descend" if r.get("landing_mode") == "offset_then_descend"
               else "descend straight down")
        return f"Stop forward flight and {how}."
    if dec == "hold":
        return "Stop forward flight (0 m/s) and hover until the situation is clear."
    top = fz["fired"][0] if fz["fired"] else None
    txt = f"Recommended speed: {_n(s)} m/s"
    if top:
        words = {"wind": "the wind is", "obstacle": "obstacles are", "battery": "the battery is"}
        conds = [f"{words.get(k.strip(), k.strip() + ' is')} {t.strip()}"
                 for k, t in (c.split(" is ") for c in top["if"].split(" AND "))]
        txt += f", because {' and '.join(conds)} ({top['why']})"
    if any(c["cid"] == "C7" and "capped" in c["resolution"] for c in r["resolution"]["conflicts"]):
        txt += f"; capped at {_n(s)} m/s for this manoeuvre"
    return txt + "."


def _why_not(r: dict, reasons: list[dict]) -> list[dict]:
    dec, rd, bn = r["decision"], r["readings"], r["bn"]
    main = reasons[0]["short"] if reasons else None
    out = []
    if dec != "continue" and main:
        out.append({"q": "Why not just continue the mission?", "a": f"Because {main}."})
    if dec in ("reroute", "hold", "return_home"):
        b = rd.get("battery")
        batt = (f"the battery ({_n(b)} %) is above the {_n(T['critical_batt'], 0)} % emergency level"
                if b is not None else "the battery reading is missing but a landing is not yet required")
        out.append({"q": "Why not land immediately?",
                    "a": f"Landing is not needed yet: {batt} and a motor fault is unlikely "
                         f"({_pct(bn['p_motor_fault'])})."})
    if dec == "land_now":
        out.append({"q": "Why not fly back to base?",
                    "a": f"Because {main or 'the situation is critical'}; flying any further is riskier than "
                         "landing here."})
    if dec == "hold":
        out.append({"q": "Why not fly home?", "a": "Moving while the drone cannot see or locate itself reliably "
                                                    "is riskier than hovering until the problem clears."})
    if dec in ("continue", "slow_down"):
        out.append({"q": "Why not return to base?",
                    "a": "No safety limit is exceeded: battery, wind, obstacles, GPS and motor are all inside "
                         "their limits."})
    return out


def _confidence(r: dict) -> dict:
    dec, rd = r["decision"], r["readings"]
    votes = {"rule base": r["rules"]["decision"],
             "risk model": RISK_TO_ACTION[r["bn"]["risk"]]}
    if r["ontology"]["faults"]:
        from .knowledge import RECOVERY_TO_ACTION
        votes["knowledge base"] = RECOVERY_TO_ACTION[r["ontology"]["faults"][0]["recovery"][0]]
    p = r.get("plan")
    if p is not None:
        votes["planner"] = "plan found" if p["solvable"] else "no valid plan"
    missing = [k for k in ("battery", "wind_speed", "obstacle_dist", "gps_hdop", "motor_temp") if rd.get(k) is None]
    if missing:
        level, why = "low", ("information is missing, so the advice is a precaution, not a confirmed diagnosis")
    elif r["rules"]["decision"] != dec:
        level = "medium"
        why = (f"the rule base alone would have chosen to {ACTION_PLAIN[r['rules']['decision']]}; "
               "another layer overruled it")
    else:
        level, why = "high", "the rule base and the other layers point the same way"
    return {"level": level, "why": why, "votes": votes}


def build(r: dict) -> dict:
    """Plain-language explanation object for one pipeline result."""
    dec, rd = r["decision"], r["readings"]
    conflict = _conflict_factors(r)
    rules = _rule_factors(r) if r["rules"]["decision"] == dec or not conflict else []
    reasons = conflict + [f for f in rules if f["short"] not in {c["short"] for c in conflict}]
    if not reasons:
        reasons = [{"text": f"All readings are inside their limits: wind {_n(rd.get('wind_speed'))} m/s, battery "
                            f"{_n(rd.get('battery'))} %, nearest obstacle {_n(rd.get('obstacle_dist'))} m, GPS good, "
                            f"motor {_n(rd.get('motor_temp'))} °C.", "short": "all readings are normal",
                    "tag": "all clear", "anchor": "uav",
                    "counterfactual": f"the wind rose above {_n(T['moderate_wind'], 0)} m/s or a person appeared "
                                      "below the path (the drone would slow down)",
                    "layer": "all layers", "refs": r["rules"]["fired_rules"]}]
    if dec == "land_now" and r.get("landing_mode") == "offset_then_descend":
        reasons.append({"text": "A person is below the drone, so it will move sideways first and land beside "
                                "them, never on them.", "short": "a person is below", "tag": "person below",
                        "anchor": "person", "counterfactual": "", "layer": "rules", "refs": ["r44"]})
    for i, f in enumerate(reasons, 1):
        f["n"] = i
    missing = []
    names = {"battery": "battery level", "wind_speed": "wind speed", "obstacle_dist": "LiDAR obstacle distance",
             "gps_hdop": "GPS", "motor_temp": "motor temperature"}
    assume = {"battery": "assumed too low to continue the mission", "wind_speed": "assumed strong",
              "obstacle_dist": "path treated as possibly blocked", "gps_hdop": "position treated as unreliable",
              "motor_temp": "left out of the diagnosis"}
    for k, label in names.items():
        if rd.get(k) is None:
            missing.append(f"{label}: missing, {assume[k]}")
    cfs = [f["counterfactual"] for f in reasons if f.get("counterfactual")]
    if dec != "continue" and cfs:
        what_if = f"The drone could {ACTION_PLAIN['continue']} if " + "; and if ".join(cfs) + "."
    else:
        what_if = "The advice would change if " + "; or if ".join(cfs) + "."
    return {"headline": f"{ACTION_TITLE[dec]}" + (f" at {_n(r['speed'])} m/s" if r["speed"] else "") + ".",
            "action": dec, "reasons": reasons, "speed": _speed_sentence(r), "why_not": _why_not(r, reasons),
            "what_if": what_if, "missing": missing, "confidence": _confidence(r),
            "ask": f"Please confirm: {ACTION_PLAIN[dec]}. This is advice only; you remain in command."}


def to_text(x: dict, width: int = 0) -> str:
    """Render the explanation object as plain text (optionally wrapped)."""
    w = (lambda s, ind="   ": textwrap.fill(s, width, subsequent_indent=ind)) if width else (lambda s, ind="": s)
    lines = [x["headline"].upper(), "", "Why:"]
    lines += [w(f" {f['n']}. {f['text']}") for f in x["reasons"]]
    lines += ["", w(x["speed"], "")]
    for q in x["why_not"]:
        lines += ["", q["q"], w("   " + q["a"])]
    lines += ["", "What would change the advice:", w("   " + x["what_if"])]
    if x["missing"]:
        lines += ["", "Missing information:"] + [w("   - " + m) for m in x["missing"]]
    c = x["confidence"]
    lines += ["", w(f"Confidence: {c['level']} - {c['why']}.", ""), "", w(x["ask"], "")]
    return "\n".join(lines)


# ------------------------------------------------------------------ evaluation
JARGON = re.compile(r"\br\d+\b|\bF\d+\b|⊑|∃|P\(|\bC\d\b|_")


def plain_score(r: dict) -> tuple[float, list[str]]:
    """Checks that the plain explanation is complete, grounded on the map and free of jargon."""
    x = r["plain"]
    body = " ".join([x["headline"], x["speed"], x["what_if"]] + [f["text"] for f in x["reasons"]]
                    + [q["a"] for q in x["why_not"]])
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", body) if s]
    avg = sum(len(s.split()) for s in sentences) / max(1, len(sentences))
    checks = {
        "states the advice": bool(x["headline"]),
        "gives at least one reason": len(x["reasons"]) >= 1,
        "every reason pinned on the map": all(f.get("anchor") for f in x["reasons"]),
        "answers a 'why not'": len(x["why_not"]) >= 1,
        "gives a counterfactual": bool(x["what_if"]),
        "states confidence": bool(x["confidence"]["level"]),
        "short sentences (<= 25 words avg)": avg <= 25,
        "no technical jargon": not JARGON.search(body),
        "every reason traced to a source": all(f.get("refs") for f in x["reasons"]),
    }
    if any(r["readings"].get(k) is None for k in ("battery", "wind_speed", "obstacle_dist", "gps_hdop")):
        checks["names the missing information"] = bool(x["missing"])
    failed = [k for k, v in checks.items() if not v]
    return sum(checks.values()) / len(checks), failed


# ------------------------------------------------------------------ visual explanation
DECISION_COLOR = {"continue": "#2e7d32", "slow_down": "#f9a825", "reroute": "#ef6c00",
                  "hold": "#6a1b9a", "return_home": "#1565c0", "land_now": "#c62828"}


def anchor_xy(kind: str, r: dict, scn: dict, zones: dict, nofly: set) -> tuple[float, float]:
    """Map position (in cells) of the thing a reason refers to."""
    ux, uy = r["readings"]["position"]
    if kind == "obstacle" and scn.get("obstacles_m"):
        return min(((ox / CELL_M, oy / CELL_M) for ox, oy in scn["obstacles_m"]),
                   key=lambda p: (p[0] - ux) ** 2 + (p[1] - uy) ** 2)
    if kind == "person" and scn.get("people_m"):
        return min(((px / CELL_M, py / CELL_M) for px, py in scn["people_m"]),
                   key=lambda p: (p[0] - ux) ** 2 + (p[1] - uy) ** 2)
    if kind == "nofly" and nofly:
        return min((zones[z] for z in nofly), key=lambda p: (p[0] - ux) ** 2 + (p[1] - uy) ** 2)
    if kind == "base":
        return zones["zone_base"]
    if kind == "ahead":
        tx, ty = zones[scn["target_zone"]]
        dx, dy = tx - ux, ty - uy
        n = max(1e-9, (dx * dx + dy * dy) ** 0.5)
        return ux + 0.8 * dx / n, uy + 0.8 * dy / n
    return float(ux), float(uy)


def draw_callouts(ax, x: dict, r: dict, scn: dict, zones: dict, nofly: set) -> list[list]:
    """Draw one numbered badge + short tag per reason; returns the artists of each callout
    (so an animation can reveal them one by one)."""
    color = DECISION_COLOR[x["action"]]
    groups, placed = [], []
    for f in x["reasons"]:
        px, py = anchor_xy(f["anchor"], r, scn, zones, nofly)
        bx = px + 0.9 if px < GRID_SIZE - 3 else px - 0.9
        up = py < GRID_SIZE - 3
        by = py + 0.9 if up else py - 0.9
        while any(abs(bx - qx) < 2.2 and abs(by - qy) < 0.7 for qx, qy in placed):
            by += 0.75 if up else -0.75          # stack badges so they never overlap
        placed.append((bx, by))
        arts = [ax.annotate("", xy=(px, py), xytext=(bx, by), zorder=8,
                            arrowprops=dict(arrowstyle="-", color=color, lw=1.2)),
                ax.scatter([bx], [by], s=260, color=color, edgecolor="white", lw=1.5, zorder=9),
                ax.text(bx, by, str(f["n"]), ha="center", va="center", color="white", fontsize=9,
                        weight="bold", zorder=10),
                ax.text(bx + (0.32 if bx >= px else -0.32), by, f["tag"], ha="left" if bx >= px else "right",
                        va="center", fontsize=7.5, zorder=10,
                        bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=color, lw=0.8, alpha=0.95))]
        groups.append(arts)
    return groups


def draw_context(ax, x: dict, r: dict) -> list:
    """Extra visual cues: an 'unknown' ring when a perception sensor is missing."""
    from matplotlib import patches
    arts = []
    ux, uy = r["readings"]["position"]
    if r["readings"].get("obstacle_dist") is None or r["readings"].get("gps_hdop") is None:
        ring = patches.Circle((ux, uy), 1.0, fc="#9e9e9e", alpha=0.18, ec="#616161", ls="--", zorder=4)
        ax.add_patch(ring)
        arts += [ring, ax.text(ux, uy - 1.15, "unknown surroundings", ha="center", va="top", fontsize=6.5,
                               color="#424242", zorder=4)]
    return arts


def annotated_map(r: dict, scn: dict, out_path) -> str:
    """Write the visual explanation for one decision: annotated map + plain-language panel."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from . import knowledge as K
    from .visualize import _draw_world, _plan_route

    zones, nofly = K.zone_coordinates(), K.nofly_zones()
    x = r["plain"]
    color = DECISION_COLOR[x["action"]]
    fig = plt.figure(figsize=(14, 7.6))
    ax = fig.add_axes([0.03, 0.07, 0.48, 0.84])
    side = fig.add_axes([0.53, 0.03, 0.46, 0.9]); side.axis("off")
    _draw_world(ax, zones, nofly, scn)
    path = [tuple(p) for p in r.get("trajectory", [])]
    if path:
        xs, ys = zip(*path)
        ax.plot(xs, ys, color="#424242", lw=2, zorder=5, label="flown path")
    pos = tuple(r["readings"]["position"])
    route = _plan_route(r, zones)
    if route:
        if tuple(route[0]) != pos:
            route = [pos] + route
        for a, b in zip(route, route[1:]):
            ax.annotate("", xy=b, xytext=a, zorder=5,
                        arrowprops=dict(arrowstyle="-|>", color=color, lw=2, ls="--"))
        ax.plot([], [], color=color, ls="--", lw=2, label="advised route")
    ax.scatter(*pos, marker="X", s=170, color="#212121", zorder=7, label="drone")
    draw_context(ax, x, r)
    draw_callouts(ax, x, r, scn, zones, nofly)
    ax.legend(loc="lower right", fontsize=7, framealpha=0.9)
    fig.suptitle(f"{scn['id']}: {scn['title']}", fontsize=13, weight="bold")
    side.text(0, 1.0, x["headline"], fontsize=16, weight="bold", color=color, va="top")
    side.text(0, 0.93, panel_text(x), fontsize=8.6, va="top", linespacing=1.35)
    fig.savefig(out_path, dpi=110)
    plt.close(fig)
    return str(out_path)


def panel_text(x: dict, width: int = 78, upto: int | None = None) -> str:
    """Text for the side panel; `upto` limits the number of reasons shown (for animation)."""
    rs = x["reasons"] if upto is None else x["reasons"][:upto]
    lines = ["WHY"] + [textwrap.fill(f"({f['n']}) {f['text']}", width, subsequent_indent="     ") for f in rs]
    if upto is not None and upto < len(x["reasons"]):
        return "\n".join(lines)
    lines += ["", textwrap.fill(x["speed"], width)]
    for q in x["why_not"]:
        lines += ["", q["q"].upper(), textwrap.fill(q["a"], width)]
    lines += ["", "WHAT WOULD CHANGE THE ADVICE", textwrap.fill(x["what_if"], width)]
    if x["missing"]:
        lines += ["", "MISSING INFORMATION"] + [textwrap.fill("- " + m, width) for m in x["missing"]]
    c = x["confidence"]
    votes = ";  ".join(f"{k}: {v.replace('_', ' ')}" for k, v in c["votes"].items())
    lines += ["", f"CONFIDENCE: {c['level'].upper()}", textwrap.fill(c["why"] + ".", width),
              textwrap.fill("Layer votes - " + votes, width), "", x["ask"]]
    return "\n".join(lines)
