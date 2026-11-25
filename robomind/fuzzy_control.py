"""Fuzzy safe-cruise-speed controller (scikit-fuzzy, Mamdani, centroid).

Inputs : wind speed [0,15] m/s, battery [0,100] %, obstacle distance [0,30] m
Output : safe horizontal cruise speed [0,12] m/s

Membership-function justification (README §Fuzzy):
  wind    calm <= 3-6, moderate peaks at 7, strong from ~8 to the ~10-12 m/s wind
          limit typical of small quadrotors (manufacturer specs; stated assumption).
  battery low < 20-35 % (return-to-home reserve region), high > 60-80 %.
  obstacle near < 3-8 m: stopping distance from ~8 m/s at ~4 m/s^2 is ~8 m.
  speed   fast tops out at 12 m/s (airframe cruise limit in the simulator).
"""
from __future__ import annotations

import numpy as np
import skfuzzy as fuzz
from skfuzzy import control as ctrl

U_WIND = np.arange(0, 15.01, 0.1)
U_BATT = np.arange(0, 100.01, 0.5)
U_OBST = np.arange(0, 30.01, 0.1)
U_SPEED = np.arange(0, 12.01, 0.05)

MF = {
    "wind": {"calm": [0, 0, 3, 6], "moderate": [4, 7, 10], "strong": [8, 11, 15, 15]},
    "battery": {"low": [0, 0, 20, 35], "medium": [25, 50, 75], "high": [60, 80, 100, 100]},
    "obstacle": {"near": [0, 0, 3, 8], "medium": [5, 12, 20], "far": [15, 22, 30, 30]},
    "speed": {"crawl": [0, 0, 1, 3], "slow": [2, 4, 6], "moderate": [5, 7.5, 10], "fast": [9, 11, 12, 12]},
}

# (id, {input: term}, output term, rationale)
RULES = [
    ("F1",  {"obstacle": "near"}, "crawl", "an obstacle inside stopping distance dominates everything"),
    ("F2",  {"wind": "strong", "obstacle": "medium"}, "crawl", "gusts + nearby obstacle"),
    ("F3",  {"wind": "strong", "obstacle": "far"}, "slow", "keep control authority in gusts"),
    ("F4",  {"wind": "strong", "battery": "low"}, "crawl", "strong headwind drains a low battery"),
    ("F5",  {"wind": "moderate", "obstacle": "medium"}, "slow", "moderate wind near obstacles"),
    ("F6",  {"wind": "moderate", "obstacle": "far", "battery": "high"}, "moderate", "moderate wind, open air"),
    ("F7",  {"wind": "moderate", "obstacle": "far", "battery": "medium"}, "moderate", "moderate wind, open air"),
    ("F8",  {"wind": "moderate", "obstacle": "far", "battery": "low"}, "slow", "conserve control margin"),
    ("F9",  {"wind": "calm", "obstacle": "far", "battery": "high"}, "fast", "nominal cruise"),
    ("F10", {"wind": "calm", "obstacle": "far", "battery": "medium"}, "fast", "nominal cruise"),
    ("F11", {"wind": "calm", "obstacle": "far", "battery": "low"}, "moderate", "max-range speed, not max speed"),
    ("F12", {"wind": "calm", "obstacle": "medium"}, "moderate", "open but cluttered"),
    ("F13", {"battery": "low", "obstacle": "medium"}, "slow", "low energy and clutter"),
    ("F14", {"wind": "calm", "obstacle": "medium", "battery": "high"}, "moderate", "clutter limits speed"),
]

# Worst-case substitutes when an input is missing (safe fallback, documented)
WORST_CASE = {"wind": 15.0, "battery": 0.0, "obstacle": 0.0}


def _mf(universe, params):
    return fuzz.trapmf(universe, params) if len(params) == 4 else fuzz.trimf(universe, params)


class FuzzySpeedController:
    def __init__(self):
        self.vars = {
            "wind": ctrl.Antecedent(U_WIND, "wind"),
            "battery": ctrl.Antecedent(U_BATT, "battery"),
            "obstacle": ctrl.Antecedent(U_OBST, "obstacle"),
            "speed": ctrl.Consequent(U_SPEED, "speed", defuzzify_method="centroid"),
        }
        for v, terms in MF.items():
            for t, p in terms.items():
                self.vars[v][t] = _mf(self.vars[v].universe, p)
        rules = []
        for rid, ante, out, _ in RULES:
            terms = [self.vars[k][t] for k, t in ante.items()]
            a = terms[0]
            for t in terms[1:]:
                a = a & t
            rules.append(ctrl.Rule(a, self.vars["speed"][out], label=rid))
        self.system = ctrl.ControlSystem(rules)

    def _membership(self, var: str, term: str, x: float) -> float:
        return float(fuzz.interp_membership(self.vars[var].universe, self.vars[var][term].mf, x))

    def compute(self, wind: float | None, battery: float | None, obstacle: float | None) -> dict:
        given = {"wind": wind, "battery": battery, "obstacle": obstacle}
        used = {k: (WORST_CASE[k] if v is None else float(np.clip(v, *self._range(k))))
                for k, v in given.items()}
        sim = ctrl.ControlSystemSimulation(self.system)
        for k, v in used.items():
            sim.input[k] = v
        sim.compute()
        speed = float(sim.output["speed"])
        firing = []
        for rid, ante, out, why in RULES:
            s = min(self._membership(k, t, used[k]) for k, t in ante.items())
            if s > 0:
                firing.append({"rule": rid, "strength": round(s, 3), "then": out,
                               "if": " AND ".join(f"{k} is {t}" for k, t in ante.items()), "why": why})
        firing.sort(key=lambda r: -r["strength"])
        return {"speed": round(speed, 2), "inputs_used": used,
                "substituted": [k for k, v in given.items() if v is None], "fired": firing}

    def _range(self, var):
        u = self.vars[var].universe
        return float(u[0]), float(u[-1])


def crisp_speed(wind: float, battery: float, obstacle: float) -> float:
    """Baseline hand-tuned threshold rule (what the partner's state machine does)."""
    if obstacle < 5:
        return 1.0
    if wind >= 10:
        return 3.0
    if wind >= 6 or battery < 30:
        return 6.0
    return 11.0


COMPARISON_INPUTS = [
    (2.0, 90, 25), (5.9, 80, 25), (6.1, 80, 25), (9.9, 70, 25), (10.1, 70, 25),
    (3.0, 29, 25), (3.0, 31, 25), (4.0, 60, 4.9), (4.0, 60, 5.1), (7.0, 50, 12), (12.0, 20, 18),
]


def compare_with_crisp(fc: FuzzySpeedController | None = None) -> list[dict]:
    fc = fc or FuzzySpeedController()
    rows = []
    for w, b, o in COMPARISON_INPUTS:
        f = fc.compute(w, b, o)
        c = crisp_speed(w, b, o)
        rows.append({"wind": w, "battery": b, "obstacle": o, "fuzzy": f["speed"], "crisp": c,
                     "diff": round(f["speed"] - c, 2),
                     "top_rule": f["fired"][0]["rule"] if f["fired"] else None})
    return rows
