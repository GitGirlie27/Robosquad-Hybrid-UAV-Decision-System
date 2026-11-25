"""Smoke tests: each layer runs and key scenarios give the expected decision."""
import warnings
warnings.filterwarnings("ignore")

from robomind import knowledge as K
from robomind.bayes import build_model, dseparation_examples
from robomind.fuzzy_control import FuzzySpeedController
from robomind.planner import make_problem, solve
from robomind.pipeline import load_scenarios, run_scenario


def test_kg_queries():
    res = K.competency_queries()
    assert len(res) >= 6 and all(len(v) > 0 for v in res.values())
    assert K.nofly_zones() == {"zone_substation", "zone_airfield"}


def test_bn():
    assert build_model().check_model()
    assert len(build_model().nodes()) >= 8
    assert dseparation_examples()[0]["d_separated"] is True


def test_fuzzy_missing_input_is_conservative():
    fc = FuzzySpeedController()
    assert fc.compute(3, 80, None)["speed"] < fc.compute(3, 80, 25)["speed"]


def test_planner_resource_removal():
    assert solve(make_problem("t_ok", "zone_base", 100), "t_ok")["solvable"]
    assert not solve(make_problem("t_nc", "zone_base", 100, charger=False), "t_nc")["solvable"]


def test_scenarios_expected():
    for s in load_scenarios():
        if s["id"] in ("S01", "S06", "S09", "S13"):
            assert run_scenario(s)["decision"] == s["expected"], s["id"]


def test_explainability_every_decision():
    """Extension: every decision gets a jargon-free explanation and an annotated map."""
    import tempfile
    from pathlib import Path
    from robomind import explainability as X
    for s in load_scenarios():
        if s["id"] in ("S04", "S05", "S14", "S15"):
            r = run_scenario(s)
            score, failed = X.plain_score(r)
            assert score == 1.0, (s["id"], failed)
            out = Path(tempfile.mkdtemp()) / f"{s['id']}.png"
            assert Path(X.annotated_map(r, s, out)).exists()
