# RoboMind-UAV — Hybrid Knowledge-Based Decision System for a Quadrotor Inspection UAV

CCP-AI-401 PBL project. **Robot:** quadrotor UAV (wind and battery risk, no-fly zones, inspection route planning).
**Extension:** explainability module — every decision gets a **plain-language explanation** and a **visual
explanation** (an annotated map with numbered reasons) for the human supervisor.

> Simulation only. The system is **advisory** to a human supervisor. A real deployment would need an
> emergency stop / flight termination, certified safety hardware, formal safety assessment
> (e.g. SORA under EU 2019/947) and regulator approval.

## Architecture

```
 2D grid simulator (noisy sensors, dropouts)          robomind/simulator.py
        │ readings
        ├──► Bayesian network diagnosis (pgmpy)       robomind/bayes.py        P(FlightRisk), P(MotorFault)…
        ├──► Ontology + KG (OWL / RDF / SPARQL)       ontology/, kg/, robomind/knowledge.py
        ├──► Fuzzy safe speed (scikit-fuzzy)          robomind/fuzzy_control.py
        ├──► Prolog rule base (SWI-Prolog)            prolog/uav_rules.pl, robomind/rules.py
        ├──► PDDL mission planner (pyperplan)         pddl/domain.pddl, robomind/planner.py
        ▼
 Integration arbitration (precedence P1–P7)           robomind/conflict.py
        ▼
 Final advisory decision + technical trace            robomind/pipeline.py
        ▼
 EXPLAINABILITY MODULE (EXTENSION)                    robomind/explainability.py
   plain language + annotated map per decision        results/explain/<id>.png
 Visual simulation (animated GIFs, explained)         robomind/visualize.py
```

| Layer | Requirement | Delivered |
|---|---|---|
| Ontology | ≥25 classes, ≥3 inferred classifications | 82 named classes, 17 object + 6 data properties, 7 defined classes; inferences I1–I7 (header of `ontology/robomind_uav.ttl`) |
| Knowledge graph | ≥6 competency queries | 7 SPARQL queries in `kg/queries/` → `results/kg_queries.md` |
| Rule base | ≥30 rules + why/how | 45+ rules (r1–r45), defaults with exceptions, NAF, `why/1`, `how/1`, proof trees |
| Diagnosis | BN ≥8 nodes, exact + sampling, learning | 10 nodes; VE vs likelihood weighting & rejection; MLE vs BDeu learning; d-separation |
| Control | ≥3 inputs, 1 output, ≥12 rules | wind, battery, obstacle → safe speed; 14 rules; compared with crisp rule on 11 inputs |
| Planning | domain + problem + plan, resource limits | battery levels, one gripper, one charging pad; unsolvable cases shown |
| Integration | runnable, README, 10 scenarios | `python -m robomind.pipeline`, 15 scenarios with expected labels |
| Extension | explainability module | plain-language + annotated-map explanation for all 15 decisions; plain-language score 1.00 |

## Installation

Requirements: Python 3.10–3.12 and SWI-Prolog 9+ (Windows: `winget install SWI-Prolog.SWI-Prolog`;
Linux: `apt install swi-prolog`; macOS: `brew install swi-prolog`). Protégé 5.6 for the DL reasoner
screenshots.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

If `swipl` is not on PATH, set `SWIPL` to the executable (e.g. `C:\Program Files\swipl\bin\swipl.exe`).
On Windows set `PYTHONUTF8=1` so the console can print DL symbols (⊑, ∃).

## Running

```bash
python -m robomind.pipeline            # all scenarios: decision + plain explanation + annotated map (results/explain/)
python -m robomind.pipeline S13 S15    # selected scenarios
python -m robomind.visualize           # explained simulation per scenario -> results/sim/*.gif, overview.png, index.html
python experiments/run_all.py          # every report artefact -> results/
python experiments/evaluate.py         # accuracy + explanation quality -> results/evaluation.md
python experiments/check_ontology.py   # OWL-RL consistency / classification cross-check (no Java)
pytest -q                              # smoke tests
```

Prolog interactively:
```prolog
?- [prolog/uav_rules].
?- assertz(uav_rules:reading(battery, 55)), assertz(uav_rules:reading(wind_speed, 7.2)),
   assertz(uav_rules:reading(gps_hdop, 1.2)), assertz(uav_rules:person_detected).
?- uav_rules:why(hold).          % LiDAR reading absent -> hold (closed-world guard)
?- uav_rules:how(speed(reduced)).
```

Ontology: open `ontology/robomind_uav.ttl` in Protégé → *Reasoner → HermiT → Start reasoner*.
Expected: consistent; inferred `AirportControlZone ⊑ NoFlyZone`, `ThermalCamera ⊑ HeatSensingDevice`,
`MotorOverheatFault ⊑ CriticalFault`; `uav1 : InspectionCapableUAV`, `zone_substation : NoFlyZone`,
`uav2 : LowBatteryUAV`, `uav2 : FaultyRobot`. (The OWL-RL script reproduces the ABox ones except
`LowBatteryUAV`, which needs datatype-facet reasoning — HermiT does it.)

## Which knowledge goes where (and why one formalism is not enough)

| Knowledge | Formalism | Reason |
|---|---|---|
| Taxonomy of robots, sensors, zones, hazards, faults, recovery actions; regulations | OWL DL ontology | Shared vocabulary, classification by definition (a zone *is* a no-fly zone because of its regulation), open-world: absence of a statement is not falsity |
| Zones, adjacency, observations, mission logs | RDF knowledge graph + SPARQL | Instance data that grows over time; queried, not reasoned about deeply |
| Operating procedures, priorities, defaults & exceptions | Prolog rules | Crisp, auditable, why/how explanations; non-monotonic defaults via NAF |
| Hidden causes (motor fault, GPS interference) from noisy symptoms | Bayesian network | Uncertainty, missing evidence handled by marginalisation, diagnostic reasoning |
| Continuous speed command | Fuzzy logic | Gradual, smooth control without threshold jumps |
| Sequencing of tasks under battery / gripper / charger limits | PDDL planning | Goal-directed search over action sequences |
| Contradictions between all of the above | Integration arbitration | Explicit precedence policy, auditable |
| Why the system advises what it does | Explainability module (extension) | Turns the layers' evidence into words and a map a supervisor reads in seconds |

## Closed world vs open world

Prolog uses negation as failure: `\+ obstacle_near` is true whenever no reading proves an obstacle — including
when the LiDAR is **offline**. Treating "no obstacle detected" as "no obstacle present" is exactly how a drone
flies into a wire. Rules r1/r2/r8 therefore make a missing critical sensor an explicit fact
(`sensor_missing/1`) that triggers the safe fallback `hold` (scenario S06). OWL is open-world: the ontology never
concludes that a zone is safe merely because no hazard is asserted. The conflict module applies the same
open-world policy to perception: if any source (camera) reports an obstacle, it is treated as present even if
the LiDAR disagrees (S09, conflict C5).

## Incomplete and contradictory evidence

* **Rules**: missing critical sensors → `hold` (obstacle, GPS), `return_home` (battery), reduced speed (wind).
* **BN**: unobserved nodes are marginalised; the posterior honestly widens.
* **Fuzzy**: a missing input is replaced by its worst case (wind 15 m/s, battery 0 %, obstacle 0 m).
* **Planner**: unknown battery → assume the lowest usable level.
* **Conflicts**: resolved by the integration arbitration (precedence P1–P7, below).
* **Explanations**: missing readings are named in a *Missing information* section and lower the confidence to *low*.

## Bayesian network

Structure is causal (root causes → symptoms → risk), shown in `results/bn_structure.png`. Independence
assumptions: root causes are mutually independent; each symptom depends only on its parents (e.g. motor
temperature depends only on a motor fault). d-separation examples (`results/bn_dseparation.json`):
`Wind ⟂ GPSInterference` (collider PositionDrift unobserved) but they become dependent given `PositionDrift`
(explaining away); `MotorFault ⟂ PositionDrift` marginally but not given `Vibration`.
CPT values are **stated expert assumptions** (team estimates) — replace them with logged data where available.
Learning experiment data is **synthetic**, sampled from the expert model.

## Integration arbitration (`robomind/conflict.py`)

Precedence: **P1** ontology/regulatory hard constraints → **P2** safety-critical rules → **P3** BN high-risk
evidence (only with ≥3 observed nodes) → **P4** plan feasibility → **P5** open-world perception → **P6**
supervisor override (accepted only if more conservative or no hard constraint involved) → **P7** fuzzy speed
(capped per action). Ties go to the more conservative action
(`continue < slow_down < reroute < hold < return_home < land_now`).

| ID | Disagreement | Example scenario |
|---|---|---|
| C1 | Ontology fault-recovery axiom vs rule decision | S13 (MotorOverheatFault ⊑ ∃recoveredBy.LandImmediately vs rules' slow_down), S15 (GPSLossFault → hold) |
| C2 | Plan enters a no-fly zone | safety net (no-fly edges are already removed by CQ5) |
| C3 | BN high risk vs rule default | escalates to return_home |
| C4 | Rules say continue, planner finds no feasible plan | S11 (charger offline) |
| C5 | Camera vs LiDAR | S09 |
| C6 | Supervisor override vs hard rule | S10 (override rejected and logged) |
| C7 | Fuzzy speed vs rule speed cap | S02 |

## Extension: explainability module (`robomind/explainability.py`)

For **every** decision the module produces, from the outputs of all layers:

1. **A plain-language explanation** — headline advice; numbered reasons ("An obstacle is 2.7 m away, closer than
   the 5 m the drone needs to stop"); the recommended speed and why; **contrastive answers** ("Why not just
   continue?", "Why not land immediately?", "Why not fly back to base?"); a **counterfactual** ("The drone could
   continue if the path ahead were clear for more than 5 m"); named **missing information**; a **confidence**
   level with the vote of each layer (rule base, risk model, knowledge base, planner); and a request for the
   supervisor to confirm.
2. **A visual explanation** — an annotated map (`results/explain/<id>.png`): flown path, advised route as
   arrows, and a numbered callout on the map at the place each reason refers to (the obstacle, the person,
   the no-fly zone, the base, the drone itself), with a grey "unknown surroundings" ring when a perception
   sensor is missing. The simulation GIFs reveal these callouts one by one in phase 2.

Every reason keeps references (`refs`) to the rule ids, BN posteriors, ontology axioms and conflicts it came
from, so the plain text stays traceable; the technical trace (`r["explanation"]`) is kept for engineers.
Thresholds in the sentences are read from `prolog/uav_rules.pl`, so the words cannot drift from the rules.

**Why it suits a quadrotor UAV.** The supervisor watches a drone that cannot stop in mid-air and may have
seconds to approve a landing or a return. A map with "1 — person below" next to the drone is read faster than
a proof tree, and spatial reasons (obstacle ahead, no-fly buffer, distance to base) are exactly what a UAV
operator reasons about. "Why not just continue?" is the question an operator actually asks, so the module
answers it explicitly. Honest confidence (low when sensors are missing) tells the supervisor when to look closer.

**Evaluation.** A plain-language score per decision (10 checks: advice stated, ≥1 reason, every reason located
on the map, a why-not, a counterfactual, a confidence level, average sentence ≤ 25 words, no jargon such as
rule ids or `P(`, every reason traceable, missing data named) plus an annotated map produced. Mean over the 15
scenarios: **1.00** (`results/evaluation.md`).

**Limitations.** Sentences are template-based (fluent but repetitive); the score checks form, not whether a
real supervisor understands faster — that needs a user study; the map is 2D (no altitude); and explanations
are only as correct as the layers they summarise.

## Scenarios and evaluation

15 scenarios in `scenarios/scenarios.json` (nominal, moderate/high wind, critical battery, obstacle, sensor
dropout, motor fault, person below, contradictory perception, supervisor override, infeasible mission,
geofence, missing anemometer, GPS interference). Expected labels are derived from the cited guidelines;
have them reviewed by an expert before reporting them as expert labels. Results: `results/evaluation.md`.

## Safety and ethics

Risks: harm to people below the flight path, over-trust in an advisory system, unclear accountability, privacy
of camera data. Safeguards built in: advisory-only output; conservative fallbacks for missing data; never
landing on detected people (r44); supervisor overrides of hard constraints are rejected and logged (C6);
every decision names the rule / axiom / probability / fuzzy rule behind it. Not built in (would be required):
certified flight termination, geo-awareness certified per EU 2019/947, data-protection controls for imagery.

## Sources

1. ISO 21384-3:2019 *Unmanned aircraft systems — Part 3: Operational procedures*.
2. Commission Implementing Regulation (EU) 2019/947 on the rules and procedures for the operation of unmanned aircraft (120 m height limit, geographical zones, not overflying uninvolved people).
3. 14 CFR Part 107 (FAA) — §107.39 operation over people, §107.51 minimum visibility 3 statute miles.
4. R. W. Beard, T. W. McLain, *Small Unmanned Aircraft: Theory and Practice*, Princeton University Press, 2012.
5. D. Koller, N. Friedman, *Probabilistic Graphical Models*, MIT Press, 2009.
6. S. Russell, P. Norvig, *Artificial Intelligence: A Modern Approach*, 4th ed., Pearson, 2020.
7. IEEE 1872-2015 *Standard Ontologies for Robotics and Automation* (CORA) — inspiration only, not imported.
8. W3C SOSA/SSN ontology — observation modelling pattern, not imported.

Thresholds such as the 10 m/s wind limit are **stated assumptions** typical of small quadrotors, not values
taken from a specific standard. All simulator, observation and mission-log data is **synthetic**.
Fixed seed: `SEED = 42` in `robomind/config.py`.

## Repository layout

```
ontology/robomind_uav.ttl     OWL ontology (TBox + ABox)
kg/uav_kg.ttl, kg/queries/    knowledge graph and competency queries
prolog/uav_rules.pl           rule base with why/how meta-interpreter
pddl/domain.pddl              planning domain (problems generated into pddl/generated/)
robomind/                     Python package (simulator, layers, pipeline, explainability, visualiser)
scenarios/scenarios.json      evaluation scenarios
experiments/                  report experiments and evaluation
results/                      generated outputs (explain/ maps, sim/ GIFs + index.html, tables, plots)
tests/                        smoke tests
```
