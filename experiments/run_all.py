"""Produce every artefact the report needs (results/*.json, *.md, *.png).

  python experiments/run_all.py

Q3  competency questions (SPARQL)          -> results/kg_queries.md
Q4  Prolog search/backtracking trace       -> results/prolog_trace.txt
Q5  rule with exception                    -> results/prolog_exception.txt
Q6  d-separation examples                  -> results/bn_dseparation.json
Q7  exact vs sampling error curve          -> results/bn_sampling.json, bn_sampling.png
Q8  parameter learning from small data     -> results/bn_learning.json
Q9  fuzzy vs crisp                         -> results/fuzzy_vs_crisp.md, fuzzy_mfs.png, fuzzy_surface.png
Q10 PDDL plan and resource removal         -> results/planning.md
Q14 evaluation on scenarios                -> results/evaluation.md (via experiments/evaluate.py)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import warnings
warnings.filterwarnings("ignore")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from robomind import knowledge as K
from robomind.bayes import dseparation_examples, exact_vs_sampling, learning_experiment, EDGES
from robomind.config import RESULTS, SEED
from robomind.fuzzy_control import MF, FuzzySpeedController, compare_with_crisp
from robomind.planner import make_problem, solve
from robomind.rules import run_goal

np.random.seed(SEED)
RESULTS.mkdir(exist_ok=True)


def md_table(rows: list[dict]) -> str:
    if not rows:
        return "_(no results)_\n"
    keys = list(rows[0])
    s = "| " + " | ".join(keys) + " |\n|" + "---|" * len(keys) + "\n"
    for r in rows:
        s += "| " + " | ".join(str(r[k]) for k in keys) + " |\n"
    return s


def kg():
    out = ["# Competency questions (SPARQL over ontology + KG)\n"]
    for p in sorted((K.QUERIES).glob("*.rq")):
        q = p.read_text(encoding="utf-8")
        out.append(f"## {p.stem}\n\n_{q.splitlines()[0].lstrip('# ')}_\n\n```sparql\n{q}```\n")
        out.append(md_table(K.run_query_file(p)))
    (RESULTS / "kg_queries.md").write_text("\n".join(out), encoding="utf-8")
    print("KG queries ->", RESULTS / "kg_queries.md")


def prolog():
    facts = ["reading(battery, 55.0)", "reading(wind_speed, 7.2)", "reading(gps_hdop, 1.2)",
             "reading(obstacle_dist, 20.0)", "bn_risk(low)", "person_detected"]
    trace_goal = ("set_stream(user_error, alias(user_output)), "
                  "trace(uav_rules:recommend/1, +all), trace(uav_rules:first_recommended/2, +all), "
                  "trace(uav_rules:speed_exception/1, +all), "
                  "(uav_rules:decision(D) -> format('~nRESULT decision = ~w~n', [D]) ; true)")
    txt = "FACTS: " + "; ".join(facts) + "\n\n" + run_goal(facts, trace_goal)
    txt += "\n\n" + run_goal(facts, "uav_rules:why(slow_down)")
    txt += "\n" + run_goal(facts, "uav_rules:how(speed(reduced))")
    (RESULTS / "prolog_trace.txt").write_text(txt, encoding="utf-8")

    base = ["reading(battery, 80.0)", "reading(wind_speed, 3.0)", "reading(gps_hdop, 1.0)",
            "reading(obstacle_dist, 25.0)", "bn_risk(low)"]
    ex = "DEFAULT (no exception holds):\n" + run_goal(base, "uav_rules:how(speed(nominal)), uav_rules:why(continue)")
    ex += "\nWITH EXCEPTION (person detected below the path):\n" + \
          run_goal(base + ["person_detected"], "uav_rules:how(speed(reduced)), uav_rules:why(slow_down)")
    ex += "\nCLOSED-WORLD DANGER (LiDAR missing - naive NAF would say 'no obstacle'):\n" + \
          run_goal([f for f in base if "obstacle" not in f], "uav_rules:why(hold)")
    (RESULTS / "prolog_exception.txt").write_text(ex, encoding="utf-8")
    print("Prolog trace/exception ->", RESULTS / "prolog_trace.txt")


def bayes():
    ds = dseparation_examples()
    (RESULTS / "bn_dseparation.json").write_text(json.dumps(ds, indent=2))
    samp = exact_vs_sampling()
    (RESULTS / "bn_sampling.json").write_text(json.dumps(samp, indent=2, default=float))
    n = [r["n_samples"] for r in samp["rows"]]
    plt.figure(figsize=(6, 4))
    plt.loglog(n, [r["lw_mae"] for r in samp["rows"]], "o-", label="likelihood weighting")
    plt.loglog(n, [r["rejection_mae"] for r in samp["rows"]], "s-", label="rejection sampling")
    plt.loglog(n, [0.3 / np.sqrt(x) for x in n], "k:", label=r"$\propto 1/\sqrt{N}$")
    plt.xlabel("samples N"); plt.ylabel("mean |P_approx - P_exact|")
    plt.title("P(FlightRisk | Vibration=high, MotorTemp=hot)"); plt.legend(); plt.tight_layout()
    plt.savefig(RESULTS / "bn_sampling.png", dpi=130); plt.close()
    learn = learning_experiment()
    (RESULTS / "bn_learning.json").write_text(json.dumps(learn, indent=2, default=str))
    # network drawing
    import networkx as nx
    g = nx.DiGraph(EDGES)
    pos = {"Wind": (0, 3), "BatteryAge": (-2, 3), "MotorFault": (2, 3), "GPSInterference": (4, 3),
           "DrainRate": (-1, 2), "Vibration": (1, 2), "MotorTemp": (2.7, 2), "GPSQuality": (4, 2),
           "PositionDrift": (3, 1), "FlightRisk": (1, 0)}
    plt.figure(figsize=(8, 5))
    nx.draw_networkx(g, pos, node_color="#bbdefb", node_size=2600, font_size=8, arrowsize=15, edgecolors="#1565c0")
    plt.axis("off"); plt.title("RoboMind-UAV Bayesian network (10 nodes)"); plt.tight_layout()
    plt.savefig(RESULTS / "bn_structure.png", dpi=130); plt.close()
    print("BN ->", RESULTS / "bn_sampling.json", "| exact:", samp["exact"])
    print("   learning:", learn)
    print("   d-sep:", [(d["X"], d["Y"], d["given"], d["d_separated"]) for d in ds])


def fuzzy():
    fc = FuzzySpeedController()
    rows = compare_with_crisp(fc)
    (RESULTS / "fuzzy_vs_crisp.md").write_text("# Fuzzy vs crisp safe speed (m/s)\n\n" + md_table(rows), encoding="utf-8")
    fig, axes = plt.subplots(2, 2, figsize=(10, 6))
    from robomind.fuzzy_control import U_WIND, U_BATT, U_OBST, U_SPEED, _mf
    for ax, (var, U, unit) in zip(axes.flat, [("wind", U_WIND, "m/s"), ("battery", U_BATT, "%"),
                                              ("obstacle", U_OBST, "m"), ("speed", U_SPEED, "m/s")]):
        for t, p in MF[var].items():
            ax.plot(U, _mf(U, p), label=t)
        ax.set_title(var); ax.set_xlabel(unit); ax.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(RESULTS / "fuzzy_mfs.png", dpi=130); plt.close(fig)
    W = np.linspace(0, 15, 31); O = np.linspace(0, 30, 31)
    Z = np.array([[fc.compute(w, 70, o)["speed"] for w in W] for o in O])
    plt.figure(figsize=(6, 4.5)); plt.contourf(W, O, Z, 20, cmap="viridis"); plt.colorbar(label="speed m/s")
    plt.xlabel("wind m/s"); plt.ylabel("obstacle distance m"); plt.title("Fuzzy safe speed (battery 70 %)")
    plt.tight_layout(); plt.savefig(RESULTS / "fuzzy_surface.png", dpi=130); plt.close()
    print("Fuzzy ->", RESULTS / "fuzzy_vs_crisp.md")


def planning():
    out = ["# PDDL planning: valid plan and resource removal\n",
           "Domain: `pddl/domain.pddl`. Problems are generated from the KG (no-fly zones removed by CQ5).\n"]
    cases = [("plan_full", dict(start="zone_base", battery_pct=100), "Full mission, charger available"),
             ("plan_no_charger", dict(start="zone_base", battery_pct=100, charger=False), "Charging pad removed"),
             ("plan_no_gripper", dict(start="zone_base", battery_pct=100, gripper=False), "Gripper removed (pod cannot be carried)"),
             ("plan_gusty", dict(start="zone_base", battery_pct=100, gusty={"zone_windfarm"}), "Wind farm gusty (wait action needed)"),
             ("plan_low_batt_rth", dict(start="zone_windfarm", battery_pct=40, goal="return_home"), "Return home from wind farm at 40 %"),
             ("plan_too_low_rth", dict(start="zone_windfarm", battery_pct=10, goal="return_home"), "Return home from wind farm at 10 % (impossible)")]
    for name, kw, label in cases:
        r = solve(make_problem(name, **kw), name)
        out.append(f"## {label}\n\nproblem: `{Path(r['problem_file']).relative_to(RESULTS.parent).as_posix()}`  \n"
                   f"solvable: **{r['solvable']}**" + (f", {r['length']} steps\n\n" + "\n".join(f"{i+1}. `{s}`" for i, s in enumerate(r["plan"]))
                                                      if r["solvable"] else
                                                      " - the planner exhausts the search space: the goal is unreachable "
                                                      "under this resource limit. The pipeline's conflict module (C4) "
                                                      "turns this into return_home / land_now.") + "\n")
        print(f"Plan {name}: solvable={r['solvable']} len={r['length']}")
    (RESULTS / "planning.md").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    kg(); prolog(); bayes(); fuzzy(); planning()
    import evaluate
    evaluate.main()
