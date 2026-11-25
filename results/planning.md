# PDDL planning: valid plan and resource removal

Domain: `pddl/domain.pddl`. Problems are generated from the KG (no-fly zones removed by CQ5).

## Full mission, charger available

problem: `pddl/generated/plan_full.pddl`  
solvable: **True**, 13 steps

1. `pick-pod uav1 pod_a zone_base`
2. `fly uav1 zone_base zone_forest l6 l5`
3. `fly uav1 zone_forest zone_windfarm l5 l4`
4. `inspect uav1 turbine_07 zone_windfarm l4 l3`
5. `place-pod uav1 pod_a zone_windfarm`
6. `fly uav1 zone_windfarm zone_forest l3 l2`
7. `fly uav1 zone_forest zone_base l2 l1`
8. `hand-over-data uav1 turbine_07 zone_base`
9. `charge uav1 zone_base l1 l6`
10. `fly uav1 zone_base zone_solar l6 l5`
11. `inspect uav1 panel_row_3 zone_solar l5 l4`
12. `fly uav1 zone_solar zone_base l4 l3`
13. `hand-over-data uav1 panel_row_3 zone_base`

## Charging pad removed

problem: `pddl/generated/plan_no_charger.pddl`  
solvable: **False** - the planner exhausts the search space: the goal is unreachable under this resource limit. The pipeline's conflict module (C4) turns this into return_home / land_now.

## Gripper removed (pod cannot be carried)

problem: `pddl/generated/plan_no_gripper.pddl`  
solvable: **False** - the planner exhausts the search space: the goal is unreachable under this resource limit. The pipeline's conflict module (C4) turns this into return_home / land_now.

## Wind farm gusty (wait action needed)

problem: `pddl/generated/plan_gusty.pddl`  
solvable: **True**, 14 steps

1. `pick-pod uav1 pod_a zone_base`
2. `fly uav1 zone_base zone_forest l6 l5`
3. `wait-for-clearance uav1 zone_forest zone_windfarm l5 l4`
4. `fly uav1 zone_forest zone_windfarm l4 l3`
5. `inspect uav1 turbine_07 zone_windfarm l3 l2`
6. `place-pod uav1 pod_a zone_windfarm`
7. `fly uav1 zone_windfarm zone_forest l2 l1`
8. `fly uav1 zone_forest zone_base l1 l0`
9. `charge uav1 zone_base l0 l6`
10. `hand-over-data uav1 turbine_07 zone_base`
11. `fly uav1 zone_base zone_solar l6 l5`
12. `inspect uav1 panel_row_3 zone_solar l5 l4`
13. `fly uav1 zone_solar zone_base l4 l3`
14. `hand-over-data uav1 panel_row_3 zone_base`

## Return home from wind farm at 40 %

problem: `pddl/generated/plan_low_batt_rth.pddl`  
solvable: **True**, 2 steps

1. `fly uav1 zone_windfarm zone_forest l2 l1`
2. `fly uav1 zone_forest zone_base l1 l0`

## Return home from wind farm at 10 % (impossible)

problem: `pddl/generated/plan_too_low_rth.pddl`  
solvable: **False** - the planner exhausts the search space: the goal is unreachable under this resource limit. The pipeline's conflict module (C4) turns this into return_home / land_now.
