"""Shared paths, seeds and constants for RoboMind-UAV."""
from pathlib import Path
import os
import shutil

ROOT = Path(__file__).resolve().parent.parent
ONTOLOGY = ROOT / "ontology" / "robomind_uav.ttl"
KG = ROOT / "kg" / "uav_kg.ttl"
QUERIES = ROOT / "kg" / "queries"
PROLOG_RULES = ROOT / "prolog" / "uav_rules.pl"
PDDL_DOMAIN = ROOT / "pddl" / "domain.pddl"
PDDL_OUT = ROOT / "pddl" / "generated"
SCENARIOS = ROOT / "scenarios" / "scenarios.json"
RESULTS = ROOT / "results"

SEED = 42                      # fixed random seed for every stochastic step
GRID_SIZE = 10                 # simulator grid is 10 x 10 cells
CELL_M = 50                    # one cell = 50 m
BATTERY_LEVELS = 6             # PDDL discretisation of the battery budget (L0..L6)

NS = "http://example.org/robomind/uav#"
KGNS = "http://example.org/robomind/kg#"


def swipl_path() -> str:
    """Locate the SWI-Prolog executable (PATH, SWIPL env var, default Windows install)."""
    for cand in (os.environ.get("SWIPL"), shutil.which("swipl"),
                 r"C:\Program Files\swipl\bin\swipl.exe",
                 "/usr/bin/swipl", "/opt/homebrew/bin/swipl", "/usr/local/bin/swipl"):
        if cand and Path(cand).exists():
            return str(cand)
    raise FileNotFoundError(
        "SWI-Prolog not found. Install it (https://www.swi-prolog.org/download/stable) "
        "or set the SWIPL environment variable to the swipl executable.")
