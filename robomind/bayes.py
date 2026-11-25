"""Bayesian-network diagnosis layer (pgmpy).

Structure (engineering justification - see README §Bayesian network):
  Wind, BatteryAge, MotorFault, GPSInterference are root causes (exogenous).
  DrainRate      <- BatteryAge, Wind, MotorFault   (aerodynamic load, cell ageing, motor inefficiency)
  Vibration      <- MotorFault, Wind               (bearing/prop damage, turbulence)
  MotorTemp      <- MotorFault                     (overcurrent heats windings)
  GPSQuality     <- GPSInterference                (EMI near substations / multipath)
  PositionDrift  <- Wind, GPSQuality               (disturbance + poor position estimate)
  FlightRisk     <- MotorFault, DrainRate, PositionDrift
Ten nodes.  CPT values are STATED EXPERT ASSUMPTIONS (team estimates informed by
Beard & McLain 2012 and the synthetic simulator), not measured field data.
"""
from __future__ import annotations

import numpy as np

try:                                   # pgmpy >= 0.1.26 / 1.x
    from pgmpy.models import DiscreteBayesianNetwork as BN
except ImportError:                    # older pgmpy
    from pgmpy.models import BayesianNetwork as BN
from pgmpy.factors.discrete import TabularCPD
from pgmpy.inference import ApproxInference, VariableElimination
from pgmpy.sampling import BayesianModelSampling
from pgmpy.estimators import BayesianEstimator, MaximumLikelihoodEstimator

from .config import SEED

EDGES = [
    ("BatteryAge", "DrainRate"), ("Wind", "DrainRate"), ("MotorFault", "DrainRate"),
    ("MotorFault", "Vibration"), ("Wind", "Vibration"),
    ("MotorFault", "MotorTemp"),
    ("GPSInterference", "GPSQuality"),
    ("Wind", "PositionDrift"), ("GPSQuality", "PositionDrift"),
    ("MotorFault", "FlightRisk"), ("DrainRate", "FlightRisk"), ("PositionDrift", "FlightRisk"),
]

STATES = {
    "Wind": ["low", "high"], "BatteryAge": ["new", "old"], "MotorFault": ["no", "yes"],
    "GPSInterference": ["no", "yes"], "DrainRate": ["normal", "high"],
    "Vibration": ["normal", "high"], "MotorTemp": ["normal", "hot"],
    "GPSQuality": ["good", "poor"], "PositionDrift": ["low", "high"],
    "FlightRisk": ["low", "medium", "high"],
}


def _binary(p_second: list[float]) -> list[list[float]]:
    return [[1 - p for p in p_second], list(p_second)]


def build_model() -> BN:
    m = BN(EDGES)
    S = STATES
    cpds = [
        TabularCPD("Wind", 2, [[0.7], [0.3]], state_names={"Wind": S["Wind"]}),
        TabularCPD("BatteryAge", 2, [[0.8], [0.2]], state_names={"BatteryAge": S["BatteryAge"]}),
        TabularCPD("MotorFault", 2, [[0.95], [0.05]], state_names={"MotorFault": S["MotorFault"]}),
        TabularCPD("GPSInterference", 2, [[0.9], [0.1]],
                   state_names={"GPSInterference": S["GPSInterference"]}),
        # columns: BatteryAge x Wind x MotorFault (last parent varies fastest)
        TabularCPD("DrainRate", 2, _binary([.05, .60, .30, .80, .25, .75, .55, .90]),
                   evidence=["BatteryAge", "Wind", "MotorFault"], evidence_card=[2, 2, 2],
                   state_names={k: S[k] for k in ["DrainRate", "BatteryAge", "Wind", "MotorFault"]}),
        TabularCPD("Vibration", 2, _binary([.05, .30, .85, .95]),
                   evidence=["MotorFault", "Wind"], evidence_card=[2, 2],
                   state_names={k: S[k] for k in ["Vibration", "MotorFault", "Wind"]}),
        TabularCPD("MotorTemp", 2, _binary([.03, .80]), evidence=["MotorFault"], evidence_card=[2],
                   state_names={k: S[k] for k in ["MotorTemp", "MotorFault"]}),
        TabularCPD("GPSQuality", 2, _binary([.05, .85]), evidence=["GPSInterference"], evidence_card=[2],
                   state_names={k: S[k] for k in ["GPSQuality", "GPSInterference"]}),
        TabularCPD("PositionDrift", 2, _binary([.05, .70, .40, .90]),
                   evidence=["Wind", "GPSQuality"], evidence_card=[2, 2],
                   state_names={k: S[k] for k in ["PositionDrift", "Wind", "GPSQuality"]}),
        TabularCPD("FlightRisk", 3,
                   np.array([[.90, .08, .02], [.40, .45, .15], [.50, .40, .10], [.15, .45, .40],
                             [.20, .40, .40], [.05, .30, .65], [.05, .30, .65], [.02, .13, .85]]).T,
                   evidence=["MotorFault", "DrainRate", "PositionDrift"], evidence_card=[2, 2, 2],
                   state_names={k: S[k] for k in ["FlightRisk", "MotorFault", "DrainRate", "PositionDrift"]}),
    ]
    m.add_cpds(*cpds)
    assert m.check_model()
    return m


# ------------------------------------------------------------ evidence mapping
# Discretisation thresholds (stated assumptions; the same physical meaning as the rule base)
DISCRETISE = {
    "wind_speed":     ("Wind",          lambda v: "high" if v >= 8.0 else "low"),
    "drain_rate":     ("DrainRate",     lambda v: "high" if v > 2.6 else "normal"),
    "vibration":      ("Vibration",     lambda v: "high" if v > 0.6 else "normal"),
    "motor_temp":     ("MotorTemp",     lambda v: "hot" if v > 75.0 else "normal"),
    "gps_hdop":       ("GPSQuality",    lambda v: "poor" if v > 5.0 else "good"),
    "position_drift": ("PositionDrift", lambda v: "high" if v > 2.5 else "low"),
}


def readings_to_evidence(readings: dict) -> tuple[dict, list[str]]:
    """Map sensor readings to BN evidence. Missing readings are NOT guessed: the
    corresponding node is left unobserved and marginalised out."""
    ev, missing = {}, []
    for sensor, (node, f) in DISCRETISE.items():
        v = readings.get(sensor)
        if v is None:
            missing.append(node)
        else:
            ev[node] = f(v)
    return ev, missing


def risk_label(p: dict[str, float]) -> str:
    """Conservative decision policy on P(FlightRisk)."""
    if p["high"] >= 0.40:
        return "high"
    if p["high"] >= 0.15 or p["medium"] >= 0.40:
        return "medium"
    return "low"


class Diagnoser:
    def __init__(self, model: BN | None = None):
        self.model = model or build_model()
        self.ve = VariableElimination(self.model)

    def diagnose(self, readings: dict) -> dict:
        ev, missing = readings_to_evidence(readings)
        risk = self.ve.query(["FlightRisk"], evidence=ev, show_progress=False)
        fault = self.ve.query(["MotorFault"], evidence=ev, show_progress=False)
        gps = self.ve.query(["GPSInterference"], evidence=ev, show_progress=False)
        p_risk = dict(zip(STATES["FlightRisk"], map(float, risk.values)))
        p_fault = float(fault.values[1])
        return {
            "evidence": ev, "unobserved": missing,
            "p_risk": {k: round(v, 4) for k, v in p_risk.items()},
            "risk": risk_label(p_risk),
            "p_motor_fault": round(p_fault, 4),
            "p_gps_interference": round(float(gps.values[1]), 4),
        }


# ------------------------------------------------------------ experiments
def exact_vs_sampling(evidence: dict | None = None, sizes=(100, 300, 1000, 3000, 10000, 30000),
                      repeats: int = 5, seed: int = SEED) -> dict:
    """Compare exact VE with likelihood-weighted and rejection sampling for
    P(FlightRisk | evidence); returns mean absolute error per sample size."""
    model = build_model()
    evidence = evidence or {"Vibration": "high", "MotorTemp": "hot"}
    exact = VariableElimination(model).query(["FlightRisk"], evidence=evidence, show_progress=False)
    exact_p = np.array(exact.values, dtype=float)
    sampler = BayesianModelSampling(model)
    states = STATES["FlightRisk"]
    from pgmpy.factors.discrete import State
    ev_states = [State(k, v) for k, v in evidence.items()]
    out = {"evidence": evidence, "exact": dict(zip(states, exact_p.round(4))), "rows": []}
    for n in sizes:
        lw_err, rej_err = [], []
        for r in range(repeats):
            s = seed + 1000 * r + n
            lw = sampler.likelihood_weighted_sample(evidence=ev_states, size=n, seed=s,
                                                     show_progress=False)
            w = lw["_weight"].to_numpy()
            p_lw = np.array([w[lw["FlightRisk"] == st].sum() for st in states]) / w.sum()
            rj = sampler.rejection_sample(evidence=ev_states, size=n, seed=s, show_progress=False)
            p_rj = np.array([(rj["FlightRisk"] == st).mean() for st in states])
            lw_err.append(np.abs(p_lw - exact_p).mean())
            rej_err.append(np.abs(p_rj - exact_p).mean())
        out["rows"].append({"n_samples": n, "lw_mae": float(np.mean(lw_err)),
                            "rejection_mae": float(np.mean(rej_err))})
    # pgmpy's own ApproxInference for the largest size, as a cross-check
    approx = ApproxInference(model).query(["FlightRisk"], evidence=evidence,
                                          n_samples=sizes[-1], seed=seed, show_progress=False)
    # look states up by name: ApproxInference may order them differently from the model
    out["approx_inference"] = {st: round(float(approx.get_value(FlightRisk=st)), 4) for st in states}
    return out


def learning_experiment(sizes=(30, 200, 5000), seed: int = SEED) -> dict:
    """Learn CPTs from SYNTHETIC data sampled from the expert model; compare MLE and
    Bayesian (BDeu) estimates with the ground-truth query answer."""
    truth = build_model()
    target_ev = {"Vibration": "high", "MotorTemp": "hot"}
    true_q = VariableElimination(truth).query(["MotorFault"], evidence=target_ev, show_progress=False)
    rows = []
    for n in sizes:
        data = BayesianModelSampling(truth).forward_sample(size=n, seed=seed, show_progress=False)
        res = {"n": n}
        for name, est, kw in (("mle", MaximumLikelihoodEstimator, {}),
                              ("bayes_bdeu", BayesianEstimator,
                               {"prior_type": "BDeu", "equivalent_sample_size": 10})):
            m = BN(EDGES)
            m.add_cpds(*est(m, data, state_names=STATES).get_parameters(**kw))
            try:
                q = VariableElimination(m).query(["MotorFault"], evidence=target_ev, show_progress=False)
                res[f"{name}_p_fault"] = round(float(q.values[1]), 4)
            except Exception as e:          # zero-count parent configs can break MLE
                res[f"{name}_p_fault"] = f"undefined ({type(e).__name__})"
            res[f"{name}_p_motorfault_prior"] = round(float(m.get_cpds("MotorFault").values[1]), 4)
        rows.append(res)
    return {"query": "P(MotorFault=yes | Vibration=high, MotorTemp=hot)",
            "true": round(float(true_q.values[1]), 4), "rows": rows}


def dseparation_examples() -> list[dict]:
    m = build_model()
    cases = [
        ("Wind", "GPSInterference", []),
        ("Wind", "GPSInterference", ["PositionDrift"]),
        ("MotorFault", "PositionDrift", []),
        ("MotorFault", "PositionDrift", ["Vibration"]),
        ("MotorFault", "FlightRisk", ["DrainRate"]),
        ("BatteryAge", "FlightRisk", ["DrainRate"]),
    ]
    return [{"X": x, "Y": y, "given": z,
             "d_separated": not m.is_dconnected(x, y, observed=z)} for x, y, z in cases]
