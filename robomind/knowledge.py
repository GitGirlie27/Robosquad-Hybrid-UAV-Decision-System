"""Ontology + knowledge-graph access (rdflib / SPARQL).

The authoritative DL reasoning (consistency, classification) is done in Protégé
with HermiT/Pellet - see README.  At run time the pipeline only needs a few
facts, which it retrieves with SPARQL over the asserted ontology + KG.  Where a
defined class matters (e.g. NoFlyZone, CriticalFault) the query mirrors the
class definition so the runtime answer agrees with the reasoner's inference.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from rdflib import Graph, URIRef

from .config import KG, NS, ONTOLOGY, QUERIES

PREFIXES = f"""
PREFIX :     <{NS}>
PREFIX kg:   <http://example.org/robomind/kg#>
PREFIX owl:  <http://www.w3.org/2002/07/owl#>
PREFIX rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""


def short(term) -> str:
    s = str(term)
    for p in (NS, "http://example.org/robomind/kg#", "http://www.w3.org/2002/07/owl#"):
        if s.startswith(p):
            return s[len(p):]
    return s


@lru_cache(maxsize=1)
def graph() -> Graph:
    g = Graph()
    g.parse(ONTOLOGY, format="turtle")
    g.parse(KG, format="turtle")
    return g


def query(sparql: str) -> list[dict]:
    res = graph().query(sparql if "PREFIX" in sparql else PREFIXES + sparql)
    return [{str(k): (short(v) if isinstance(v, URIRef) else (v.toPython() if v is not None else None))
             for k, v in row.asdict().items()} for row in res]


def run_query_file(path: Path) -> list[dict]:
    return query(path.read_text(encoding="utf-8"))


def competency_queries() -> dict[str, list[dict]]:
    return {p.stem: run_query_file(p) for p in sorted(QUERIES.glob("*.rq"))}


# ---------------------------------------------------------------- runtime helpers
def zone_coordinates() -> dict[str, tuple[int, int]]:
    rows = query("SELECT ?z ?x ?y WHERE { ?z kg:gridX ?x ; kg:gridY ?y }")
    return {r["z"]: (int(r["x"]), int(r["y"])) for r in rows}


def nofly_zones() -> set[str]:
    """Individuals that the reasoner classifies as :NoFlyZone (Zone ⊓ ∃hasRegulation.FlightProhibition)."""
    rows = query("""SELECT DISTINCT ?z WHERE {
        ?z a/rdfs:subClassOf* :Zone ; :hasRegulation ?r . ?r a :FlightProhibition }""")
    return {r["z"] for r in rows}


def flyable_edges() -> list[tuple[str, str]]:
    return [(r["from"], r["to"]) for r in run_query_file(QUERIES / "cq5_safe_route_edges.rq")]


def fault_recovery(fault_class: str) -> dict:
    """Recovery action class required for a fault class, and whether the fault is a
    CriticalFault (Fault ⊓ ∃recoveredBy.LandImmediately)."""
    rows = query(f"""SELECT ?action WHERE {{
        :{fault_class} rdfs:subClassOf* ?c .
        ?c rdfs:subClassOf [ owl:onProperty :recoveredBy ; owl:someValuesFrom ?action ] }}""")
    actions = [r["action"] for r in rows]
    return {"fault": fault_class, "recovery": actions,
            "critical": "LandImmediately" in actions,
            "axiom": f"{fault_class} ⊑ ∃recoveredBy.{actions[0]}" if actions else None}


def zone_hazards(zone: str) -> list[dict]:
    return query(f"""SELECT ?hazard ?type ?severity WHERE {{
        :{zone} :hasHazard ?hazard . ?hazard a ?type ; :severity ?severity .
        FILTER(?type != owl:NamedIndividual) }}""")


RECOVERY_TO_ACTION = {"LandImmediately": "land_now", "ReturnToHome": "return_home",
                      "HoldPosition": "hold", "Reroute": "reroute", "ReduceSpeed": "slow_down"}
