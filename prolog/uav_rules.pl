/*  RoboMind-UAV : safety & behaviour rule base for a quadrotor inspection UAV
    ----------------------------------------------------------------------------
    Layer   : Rule base (SWI-Prolog)
    Inputs  : facts asserted by the Python pipeline (see "Dynamic facts" below)
    Output  : decision/1, speed/1, landing_mode/1 + why/how explanations

    Every rule body starts with rule_id(Id) so the meta-interpreter (prove/2)
    can report WHICH rule fired.  rule_id/1 is always true at run time.

    CLOSED WORLD vs OPEN WORLD
    Prolog uses negation as failure (NAF): \+ G succeeds when G cannot be
    proved.  That is a closed-world assumption: "not known" == "false".
    OWL (the ontology layer) is open-world: "not stated" == "unknown".
    For a UAV, treating "no obstacle detected" as "no obstacle present" is
    dangerous when the obstacle sensor is offline.  This rule base therefore
    NEVER concludes "path clear" from \+ obstacle_near alone: rule r8 turns a
    missing obstacle sensor into the explicit condition obstacle_unknown,
    which forces the safe fallback (hold position).  NAF is only applied to
    a sensor's conclusions when that sensor is known to be available
    (rules r1/r2).
*/

:- module(uav_rules, [decision/1, speed/1, landing_mode/1, recommend/1,
                      prove/2, why/1, how/1, fired_rules/2, report_json/0]).
:- use_module(library(http/json)).
:- use_module(library(lists)).

/* ---------------- Dynamic facts (asserted by the pipeline) ---------------- */
:- dynamic reading/2.              % reading(Sensor, Value)
:- dynamic bn_risk/1.              % bn_risk(low|medium|high)  from Bayesian net
:- dynamic bn_motor_fault/1.       % bn_motor_fault(Prob)
:- dynamic fuzzy_speed/1.          % fuzzy_speed(MetresPerSecond)
:- dynamic in_zone/1.              % in_zone(ZoneId)
:- dynamic nofly_zone/1.           % nofly_zone(ZoneId)       from KG / ontology
:- dynamic person_detected/0.      % perception: person below flight path
:- dynamic supervisor_override/1.  % supervisor_override(Action)
:- dynamic return_need/1.          % battery % needed to fly home (from planner)

rule_id(_).                        % marker goal, always true

/* Sensors whose absence must never be read as "all clear". */
critical_sensor(battery).
critical_sensor(wind_speed).
critical_sensor(obstacle_dist).
critical_sensor(gps_hdop).

/* Thresholds (stated expert assumptions / regulations, see README §Sources) */
threshold(high_wind,      10).     % m/s, typical small-quadrotor wind limit
threshold(moderate_wind,   6).     % m/s
threshold(critical_batt,  15).     % %
threshold(batt_reserve,   10).     % % margin above energy needed to return
threshold(obstacle_near,   5).     % m, braking distance at ~8 m/s + margin
threshold(poor_gps_hdop,   5).     % HDOP > 5 -> "moderate/fair" fix or worse
threshold(min_visibility, 4800).   % m, 14 CFR 107.51 (3 statute miles)
threshold(geofence_warn,  50).     % m to a no-fly boundary
threshold(motor_hot,      80).     % deg C

/* ===================== 1. Sensor status (NAF, CWA guard) ================= */
sensor_available(S) :- rule_id(r1), reading(S, _).
sensor_missing(S)   :- rule_id(r2), critical_sensor(S), \+ reading(S, _).

/* ===================== 2. Situation conditions =========================== */
high_wind :- rule_id(r3), reading(wind_speed, W), threshold(high_wind, T), W >= T.
moderate_wind :- rule_id(r4), reading(wind_speed, W),
    threshold(moderate_wind, L), threshold(high_wind, H), W >= L, W < H.
critical_battery :- rule_id(r5), reading(battery, B), threshold(critical_batt, T), B < T.
low_battery :- rule_id(r6), reading(battery, B), return_need(N),
    threshold(batt_reserve, M), B < N + M.
low_battery :- rule_id(r6b), reading(battery, B), \+ return_need(_), B < 30.
obstacle_near :- rule_id(r7), reading(obstacle_dist, D), threshold(obstacle_near, T), D < T.
obstacle_unknown :- rule_id(r8), sensor_missing(obstacle_dist).
poor_gps :- rule_id(r9), reading(gps_hdop, H), threshold(poor_gps_hdop, T), H > T.
gps_unknown :- rule_id(r10), sensor_missing(gps_hdop).
low_visibility :- rule_id(r11), reading(visibility, V), threshold(min_visibility, T), V < T.
in_nofly :- rule_id(r12), in_zone(Z), nofly_zone(Z).
near_nofly :- rule_id(r13), reading(geofence_dist, D), threshold(geofence_warn, T), D < T.
motor_overheat :- rule_id(r14), reading(motor_temp, T), threshold(motor_hot, L), T > L.
people_below :- rule_id(r15), person_detected.
high_risk :- rule_id(r16), bn_risk(high).
medium_risk :- rule_id(r17), bn_risk(medium).
battery_unknown :- rule_id(r18), sensor_missing(battery).
wind_unknown :- rule_id(r19), sensor_missing(wind_speed).

/* ===================== 3. Recommended actions ============================ */
recommend(land_now) :- rule_id(r20), critical_battery.
recommend(land_now) :- rule_id(r21), motor_overheat, high_risk.
recommend(return_home) :- rule_id(r22), low_battery, \+ critical_battery.
recommend(return_home) :- rule_id(r23), high_wind.
recommend(return_home) :- rule_id(r24), high_risk.
recommend(return_home) :- rule_id(r25), in_nofly.
recommend(return_home) :- rule_id(r26), battery_unknown.     % cannot verify endurance
recommend(hold) :- rule_id(r27), obstacle_unknown.           % CWA guard: safe fallback
recommend(hold) :- rule_id(r28), gps_unknown.
recommend(hold) :- rule_id(r29), supervisor_override(hold).
recommend(reroute) :- rule_id(r30), obstacle_near.
recommend(reroute) :- rule_id(r31), near_nofly, \+ in_nofly.
recommend(slow_down) :- rule_id(r32), speed(reduced).
recommend(continue) :- rule_id(r33), speed(nominal).

/* ===================== 4. Default speed with exceptions =================== */
/* DEFAULT: fly at nominal cruise speed ... unless an exception holds.       */
speed(nominal) :- rule_id(r34), \+ speed_exception(_).
speed(reduced) :- rule_id(r35), speed_exception(_).

speed_exception(moderate_wind)   :- rule_id(r36), moderate_wind.
speed_exception(people_below)    :- rule_id(r37), people_below.
speed_exception(poor_gps)        :- rule_id(r38), poor_gps.
speed_exception(low_visibility)  :- rule_id(r39), low_visibility.
speed_exception(medium_risk)     :- rule_id(r40), medium_risk.
speed_exception(wind_unknown)    :- rule_id(r41), wind_unknown.   % fallback: slow
speed_exception(near_nofly)      :- rule_id(r42), near_nofly.

/* ===================== 5. Landing mode (default + exception) ============== */
landing_mode(vertical_descent)    :- rule_id(r43), \+ people_below.
landing_mode(offset_then_descend) :- rule_id(r44), people_below.  % never land on people

/* ===================== 6. Final decision (priority order) ================= */
action_priority([land_now, return_home, hold, reroute, slow_down, continue]).

decision(A) :- rule_id(r45), action_priority(Ps), first_recommended(Ps, A).

first_recommended([A|_], A) :- recommend(A).
first_recommended([A|T], X) :- \+ recommend(A), first_recommended(T, X).

/* ===================== 7. Meta-interpreter: how / why ===================== */
/*  prove(Goal, Proof) builds a proof tree:
      rule(Id, Goal, SubProof) | fact(Goal) | builtin(Goal) | naf(Goal) | and(P1,P2) */
prove(true, true) :- !.
prove((A, B), and(PA, PB)) :- !, prove(A, PA), prove(B, PB).
prove(\+ G, naf(G)) :- !, \+ prove(G, _).
prove(rule_id(_), true) :- !.
prove(G, builtin(G)) :- predicate_property(G, built_in), !, call(G).
prove(G, fact(G)) :- predicate_property(G, dynamic), !, call(G).
prove(G, Proof) :-
    clause(G, Body),
    (   Body = (rule_id(Id), Rest)
    ->  prove(Rest, Sub), Proof = rule(Id, G, Sub)
    ;   Body == true
    ->  Proof = fact(G)
    ;   prove(Body, Sub), Proof = rule(aux, G, Sub)
    ).

/* how(G): print the full proof tree of G */
how(G) :-
    (   prove(G, P)
    ->  format("HOW ~w was derived:~n", [G]), print_proof(P, 1)
    ;   format("~w cannot be derived from current facts.~n", [G])
    ).

/* why(A): explain why the final decision is A (and why higher-priority
   actions were rejected). */
why(A) :-
    (   prove(decision(A), P)
    ->  format("WHY decision = ~w~n", [A]), print_proof(P, 1)
    ;   format("~w is not the current decision.~n", [A])
    ).

print_proof(true, _) :- !.
print_proof(and(A, B), D) :- !, print_proof(A, D), print_proof(B, D).
print_proof(rule(aux, _, S), D) :- !, print_proof(S, D).
print_proof(rule(Id, G, S), D) :- !, tab(D*2), format("[~w] ~w~n", [Id, G]),
    D1 is D + 1, print_proof(S, D1).
print_proof(fact(G), D) :- !, tab(D*2), format("fact: ~w~n", [G]).
print_proof(naf(G), D) :- !, tab(D*2), pretty(G, T), format("not provable (NAF): ~w~n", [T]).
print_proof(builtin(G), D) :- tab(D*2), format("test: ~w~n", [G]).

pretty(G, S) :- copy_term(G, C), numbervars(C, 0, _), format(string(S), "~W", [C, [numbervars(true), quoted(true)]]).

/* fired_rules(Proof, Ids): rule ids used in a proof, in order, no duplicates */
fired_rules(P, Ids) :- phrase(ids(P), L), list_to_set(L, Ids).
ids(true) --> [].
ids(and(A, B)) --> ids(A), ids(B).
ids(rule(aux, _, S)) --> !, ids(S).
ids(rule(Id, _, S)) --> [Id], ids(S).
ids(fact(_)) --> [].
ids(naf(_)) --> [].
ids(builtin(_)) --> [].

facts_used(true) --> [].
facts_used(and(A, B)) --> facts_used(A), facts_used(B).
facts_used(rule(_, _, S)) --> facts_used(S).
facts_used(fact(G)) --> { pretty(G, S) }, [S].
facts_used(naf(G)) --> { pretty(G, S0), string_concat("not ", S0, S) }, [S].
facts_used(builtin(_)) --> [].

/* ===================== 8. JSON report for the Python bridge =============== */
report_json :-
    (   prove(decision(A), P) -> true ; A = none, P = true ),
    fired_rules(P, Ids),
    phrase(facts_used(P), Fs0), list_to_set(Fs0, Fs),
    findall(R, recommend(R), Rs0), list_to_set(Rs0, Rs),
    findall(E, speed_exception(E), Es0), list_to_set(Es0, Es),
    ( speed(S) -> true ; S = unknown ),
    ( landing_mode(L) -> true ; L = unknown ),
    findall(M, sensor_missing(M), Ms),
    with_output_to(string(Why), why(A)),
    json_write_dict(current_output,
        _{decision: A, fired_rules: Ids, facts_used: Fs, recommendations: Rs,
          speed: S, speed_exceptions: Es, landing_mode: L,
          missing_sensors: Ms, explanation: Why}, [width(0)]),
    nl.
