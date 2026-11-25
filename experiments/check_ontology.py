"""Quick ontology check without Java (OWL 2 RL closure via owlrl).

The OFFICIAL validation for the report is Protégé + HermiT/Pellet (full OWL 2 DL):
  Protégé > open ontology/robomind_uav.ttl > Reasoner > HermiT > Start reasoner,
  then screenshot "Inferred class hierarchy" and the individuals' inferred types.
This script is a reproducible, partial cross-check: OWL RL derives the ABox
classifications (defined classes on the subclass side), detects disjointness
clashes, and lists classes/properties counts.  OWL RL cannot derive all TBox
subsumptions (e.g. AirportControlZone ⊑ NoFlyZone) - HermiT does.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import owlrl
from rdflib import Graph, OWL, RDF, URIRef

from robomind.config import NS, ONTOLOGY


def main():
    g = Graph().parse(ONTOLOGY, format="turtle")
    classes = {c for c in g.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef)}
    print(f"named classes: {len(classes)}  object props: {len(set(g.subjects(RDF.type, OWL.ObjectProperty)))}"
          f"  data props: {len(set(g.subjects(RDF.type, OWL.DatatypeProperty)))}")
    asserted = {(s, o) for s, o in g.subject_objects(RDF.type)}
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    clashes = list(g.subjects(RDF.type, OWL.Nothing))
    print("consistency (OWL RL):", "INCONSISTENT " + str(clashes) if clashes else "no clash detected")
    interesting = ["NoFlyZone", "InspectionCapableUAV", "FaultyRobot", "CriticalFault", "HazardousZone",
                   "HeatSensingDevice", "LowBatteryUAV"]
    print("inferred (not asserted) memberships in defined classes:")
    for cname in interesting:
        c = URIRef(NS + cname)
        inds = sorted(str(s).split("#")[-1] for s in g.subjects(RDF.type, c)
                      if (s, c) not in asserted and isinstance(s, URIRef))
        print(f"  {cname:22s} <- {inds}")


if __name__ == "__main__":
    main()
