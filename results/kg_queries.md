# Competency questions (SPARQL over ontology + KG)

## cq1_nofly_zones

_CQ1: Which zones are no-fly zones (zone with a FlightProhibition regulation, incl. subclasses of Zone)?_

```sparql
# CQ1: Which zones are no-fly zones (zone with a FlightProhibition regulation, incl. subclasses of Zone)?
PREFIX :     <http://example.org/robomind/uav#>
PREFIX kg:   <http://example.org/robomind/kg#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?zone ?label WHERE {
  ?zone a/rdfs:subClassOf* :Zone ;
        :hasRegulation ?reg .
  ?reg a :FlightProhibition .
  OPTIONAL { ?zone kg:label ?label }
} ORDER BY ?zone
```

| zone | label |
|---|---|
| zone_airfield | Light-aircraft airfield |
| zone_substation | Electrical substation |

## cq2_high_wind_obs

_CQ2: Which observations recorded wind above the observing UAV's wind tolerance?_

```sparql
# CQ2: Which observations recorded wind above the observing UAV's wind tolerance?
PREFIX :  <http://example.org/robomind/uav#>
PREFIX kg: <http://example.org/robomind/kg#>
SELECT ?obs ?uav ?zone ?wind ?limit ?time WHERE {
  ?obs a :Observation ; :aboutRobot ?uav ; :observedProperty/a :WindSpeed ;
       :hasValue ?wind ; kg:inZone ?zone ; :hasTimestamp ?time .
  ?uav :maxWindTolerance ?limit .
  FILTER (?wind > ?limit)
} ORDER BY DESC(?wind)
```

| obs | uav | zone | wind | limit | time |
|---|---|---|---|---|---|
| obs1 | uav1 | zone_windfarm | 11.4 | 10.0 | 2026-10-02 09:14:00 |

## cq3_task_capable_uavs

_CQ3: Which UAVs have the capability each task requires?_

```sparql
# CQ3: Which UAVs have the capability each task requires?
PREFIX :     <http://example.org/robomind/uav#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?task ?uav WHERE {
  ?task a/rdfs:subClassOf* :Task ; :requiresCapability ?cap .
  ?uav a/rdfs:subClassOf* :UAV ; :hasCapability ?cap .
} ORDER BY ?task ?uav
```

| task | uav |
|---|---|
| task_drop_pod | uav1 |
| task_inspect_solar | uav1 |
| task_inspect_turbine | uav1 |

## cq4_fault_recovery

_CQ4: Which robots have a fault, and which recovery action does the ontology prescribe?_

```sparql
# CQ4: Which robots have a fault, and which recovery action does the ontology prescribe?
PREFIX :     <http://example.org/robomind/uav#>
PREFIX owl:  <http://www.w3.org/2002/07/owl#>
SELECT ?robot ?fault ?faultType ?action ?actionType WHERE {
  ?robot :hasFault ?fault .
  ?fault a ?faultType ; :recoveredBy ?action .
  ?action a ?actionType .
  FILTER (?faultType != owl:NamedIndividual && ?actionType != owl:NamedIndividual)
} 
```

| robot | fault | faultType | action | actionType |
|---|---|---|---|---|
| uav2 | fault_uav2_motor | MotorOverheatFault | act_land | LandImmediately |

## cq5_safe_route_edges

_CQ5: Which zone-to-zone edges are flyable (neither end is a no-fly zone)?_

```sparql
# CQ5: Which zone-to-zone edges are flyable (neither end is a no-fly zone)?
PREFIX :     <http://example.org/robomind/uav#>
PREFIX kg:   <http://example.org/robomind/kg#>
SELECT ?from ?to WHERE {
  ?from kg:adjacentTo ?to .
  FILTER NOT EXISTS { ?from :hasRegulation/a :FlightProhibition }
  FILTER NOT EXISTS { ?to   :hasRegulation/a :FlightProhibition }
} ORDER BY ?from ?to
```

| from | to |
|---|---|
| zone_base | zone_forest |
| zone_base | zone_solar |
| zone_forest | zone_base |
| zone_forest | zone_windfarm |
| zone_solar | zone_base |
| zone_solar | zone_village |
| zone_village | zone_solar |
| zone_village | zone_windfarm |
| zone_windfarm | zone_forest |
| zone_windfarm | zone_village |

## cq6_aborted_missions

_CQ6: How many missions were aborted per robot, and why?_

```sparql
# CQ6: How many missions were aborted per robot, and why?
PREFIX :  <http://example.org/robomind/uav#>
PREFIX kg: <http://example.org/robomind/kg#>
SELECT ?robot (COUNT(?log) AS ?aborted) (GROUP_CONCAT(?reason; separator=" | ") AS ?reasons) WHERE {
  ?log a :MissionLog ; kg:robot ?robot ; kg:outcome "aborted" ; kg:reason ?reason .
} GROUP BY ?robot ORDER BY DESC(?aborted)
```

| robot | aborted | reasons |
|---|---|---|
| uav1 | 1 | wind 11.4 m/s above tolerance |
| uav2 | 1 | motor overheat 87.5 C |

## cq7_hazards_mitigation

_CQ7: For each hazardous zone, what is the hazard, its severity and the mitigating action?_

```sparql
# CQ7: For each hazardous zone, what is the hazard, its severity and the mitigating action?
PREFIX :  <http://example.org/robomind/uav#>
SELECT ?zone ?hazard ?severity ?action WHERE {
  ?zone :hasHazard ?hazard . ?hazard :severity ?severity .
  OPTIONAL { ?action :mitigates ?hazard }
} ORDER BY DESC(?severity)
```

| zone | hazard | severity | action |
|---|---|---|---|
| zone_village | haz_people | 5 | act_land |
| zone_windfarm | haz_gusts | 3 | act_rth |
| zone_substation | haz_emi | 2 | act_reroute |
| zone_forest | haz_trees | 2 | act_reroute |
