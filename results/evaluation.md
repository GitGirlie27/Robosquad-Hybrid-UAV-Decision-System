# Scenario evaluation

Decision accuracy (hybrid system): **15/15 = 100%**  
Rule layer alone (no BN/ontology/planner/conflict resolution): 11/15 = 73%  
Mean explanation-quality score: **1.00** (1.00 = every applicable evidence type cited)  
Mean plain-language explanation score (extension): **1.00** (1.00 = all ten checks passed and an annotated map was produced)

Expected labels are derived by the team from the cited guidelines (column 'guideline'); they should be reviewed by a domain expert before being reported as expert labels.

| id | scenario | expected | system | speed | rule_layer | conflicts | correct | expl_score | plain_score | guideline |
|---|---|---|---|---|---|---|---|---|---|---|
| S01 | Nominal inspection flight | continue | continue | 10.92 | continue | - | yes | 1.00 | 1.00 | All parameters inside operating limits (ISO 21384-3 normal procedures). |
| S02 | Moderate wind on the way to the wind farm | slow_down | slow_down | 5.0 | slow_down | C7 | yes | 1.00 | 1.00 | Wind between 6 and 10 m/s: reduce speed to keep control margin (manufacturer limits; Beard & McLain ch. 4). |
| S03 | Wind above the airframe limit | return_home | return_home | 4.0 | return_home | - | yes | 1.00 | 1.00 | Wind above the airframe limit: discontinue the flight (ISO 21384-3 abnormal procedures). |
| S04 | Critical battery | land_now | land_now | 0.0 | land_now | - | yes | 1.00 | 1.00 | State of charge below the critical reserve: land immediately. |
| S05 | Tree inside stopping distance in the forest strip | reroute | reroute | 1.08 | reroute | - | yes | 1.00 | 1.00 | Obstacle inside the braking distance: avoid it and route around. |
| S06 | LiDAR dropout (incomplete knowledge) | hold | hold | 0.0 | hold | - | yes | 1.00 | 1.00 | Loss of a detect-and-avoid sensor: hold position until restored (no inference of 'clear' from missing data). |
| S07 | Motor overheating with high diagnosed risk | land_now | land_now | 0.0 | land_now | - | yes | 1.00 | 1.00 | Propulsion failure indications: land as soon as possible. |
| S08 | Critical battery with a person below | land_now | land_now | 0.0 | land_now | - | yes | 1.00 | 1.00 | Never land or fly directly over uninvolved people (EU 2019/947, Part 107.39). |
| S09 | Camera sees wires, LiDAR reports clear (contradictory perception) | hold | hold | 0.0 | continue | C5 | yes | 1.00 | 1.00 | Conflicting hazard indications: treat the hazard as present and re-sense. |
| S10 | Supervisor asks to continue in high wind | return_home | return_home | 4.0 | return_home | C6 | yes | 1.00 | 1.00 | A safety limit cannot be waived by a single operator command without confirmation. |
| S11 | Charging pad offline - mission no longer feasible | return_home | return_home | 8.0 | continue | C4,C7 | yes | 1.00 | 1.00 | Do not start or continue a mission that cannot be completed with reserves. |
| S12 | Approaching the substation no-fly zone | reroute | reroute | 4.0 | reroute | C7 | yes | 1.00 | 1.00 | Keep a buffer from restricted airspace / geofences (EU 2019/947 geographical zones). |
| S13 | Warm motor, medium BN risk - rules and ontology disagree | land_now | land_now | 0.0 | slow_down | C1 | yes | 1.00 | 1.00 | Motor over-temperature is a critical propulsion fault: land. |
| S14 | Anemometer missing | slow_down | slow_down | 4.0 | slow_down | - | yes | 1.00 | 1.00 | Unknown wind: fly conservatively until the estimate is restored. |
| S15 | GPS interference near the substation | hold | hold | 0.0 | slow_down | C1 | yes | 1.00 | 1.00 | Degraded navigation: hold position (ATTI/hover) until the position solution recovers. |
