"""PDDL mission planning layer.

Problem files are generated from the knowledge graph (zones, flyable edges -
no-fly zones are excluded by competency query CQ5) and from the current state
(position, battery).  They are solved with pyperplan (A* + FF heuristic).  Any
PDDL planner (e.g. Fast Downward) can solve the same files.
"""
from __future__ import annotations

import math
from collections import deque

from .config import BATTERY_LEVELS, PDDL_DOMAIN, PDDL_OUT
from . import knowledge as K

PCT_PER_LEVEL = 100.0 / BATTERY_LEVELS

TARGETS = {"turbine_07": "zone_windfarm", "panel_row_3": "zone_solar"}
POD = ("pod_A", "zone_base")
BASE = "zone_base"


def battery_to_level(pct: float) -> int:
    return max(0, min(BATTERY_LEVELS, int(math.floor(pct / PCT_PER_LEVEL))))


def nearest_zone(pos: tuple[int, int], zones: dict[str, tuple[int, int]], allowed: set[str]) -> str:
    return min(allowed, key=lambda z: math.dist(pos, zones[z]))


def hops_to_base(start: str, edges: list[tuple[str, str]]) -> int | None:
    adj: dict[str, list[str]] = {}
    for a, b in edges:
        adj.setdefault(a, []).append(b)
    q, seen = deque([(start, 0)]), {start}
    while q:
        z, d = q.popleft()
        if z == BASE:
            return d
        for n in adj.get(z, []):
            if n not in seen:
                seen.add(n); q.append((n, d + 1))
    return None


def return_need_pct(start: str, edges) -> float | None:
    h = hops_to_base(start, edges)
    return None if h is None else round(h * PCT_PER_LEVEL, 1)


def make_problem(name: str, start: str, battery_pct: float, goal: str = "full_mission",
                 charger: bool = True, gripper: bool = True, gusty: set[str] | None = None,
                 done_targets: set[str] | None = None) -> str:
    zones = K.zone_coordinates()
    edges = K.flyable_edges()
    flyable = {a for a, _ in edges} | {b for _, b in edges}
    gusty = (gusty or set()) & flyable
    done_targets = done_targets or set()
    lvl = battery_to_level(battery_pct)
    levels = [f"L{i}" for i in range(BATTERY_LEVELS + 1)]

    init = [f"(at uav1 {start})", f"(battery uav1 L{lvl})", f"(full L{BATTERY_LEVELS})",
            "(charger-free)", f"(pod-at {POD[0]} {POD[1]})", f"(operator-at {BASE})"]
    if gripper:
        init.append("(gripper-free uav1)")
    if charger:
        init.append(f"(charger-at {BASE})")
    init += [f"(next L{i} L{i-1})" for i in range(1, BATTERY_LEVELS + 1)]
    init += [f"(connected {a} {b})" for a, b in edges]
    init += [f"(open {w})" for w in sorted(flyable - gusty)]
    init += [f"(gusty {w})" for w in sorted(gusty)]
    init += [f"(target-at {t} {w})" for t, w in TARGETS.items()]
    init += [f"(inspected {t})" for t in sorted(done_targets)]

    if goal == "full_mission":
        g = [f"(data-delivered {t})" for t in TARGETS if t not in done_targets]
        g += [f"(pod-at {POD[0]} zone_windfarm)", f"(at uav1 {BASE})"]
    elif goal == "return_home":
        g = [f"(at uav1 {BASE})"]
    else:
        raise ValueError(goal)

    objs = (f"    uav1 - uav\n    {' '.join(sorted(zones))} - waypoint\n"
            f"    {' '.join(levels)} - level\n    {POD[0]} - pod\n    {' '.join(TARGETS)} - target")
    return (f"(define (problem {name})\n  (:domain robomind-uav)\n  (:objects\n{objs})\n"
            f"  (:init\n    " + "\n    ".join(init) + ")\n"
            f"  (:goal (and " + " ".join(g) + ")))\n")


def solve(problem_text: str, name: str, search: str = "astar", heuristic: str = "hff") -> dict:
    from pyperplan.planner import HEURISTICS, SEARCHES, search_plan
    PDDL_OUT.mkdir(parents=True, exist_ok=True)
    pf = PDDL_OUT / f"{name}.pddl"
    pf.write_text(problem_text, encoding="utf-8")
    plan = search_plan(str(PDDL_DOMAIN), str(pf), SEARCHES[search], HEURISTICS[heuristic])
    steps = None if plan is None else [op.name.strip("()") for op in plan]
    return {"problem_file": str(pf), "solvable": plan is not None, "plan": steps,
            "length": None if plan is None else len(steps)}


def plan_for_state(name: str, readings: dict, goal: str, charger: bool = True,
                   gusty: set[str] | None = None) -> dict:
    zones = K.zone_coordinates()
    edges = K.flyable_edges()
    flyable = {a for a, _ in edges} | {b for _, b in edges}
    start = readings.get("zone") if readings.get("zone") in flyable else \
        nearest_zone(readings["position"], zones, flyable)
    batt = readings.get("battery")
    if batt is None:                       # incomplete knowledge: assume minimal usable charge
        batt = PCT_PER_LEVEL
    res = solve(make_problem(name, start, batt, goal, charger=charger, gusty=gusty), name)
    res.update({"start": start, "goal": goal, "battery_level": battery_to_level(batt),
                "charger": charger})
    return res
