;; RoboMind-UAV mission domain (STRIPS + typing, solvable by pyperplan / Fast Downward)
;; Resources modelled:
;;   * battery budget  : discrete charge levels, every flight / hover / inspection consumes one level
;;   * one gripper     : the UAV can carry at most one sensor pod at a time
;;   * one charging pad: charging is only possible at a waypoint with (charger-at ?w) and while (charger-free)
;; Brief actions -> UAV actions: move=fly, pick=pick-pod, place=place-pod, charge=charge,
;;                               wait=wait-for-clearance, hand over=hand-over-data
(define (domain robomind-uav)
  (:requirements :strips :typing)
  (:types uav waypoint level pod target)

  (:predicates
    (at ?d - uav ?w - waypoint)
    (connected ?a - waypoint ?b - waypoint)
    (open ?w - waypoint)                  ; airspace usable now
    (gusty ?w - waypoint)                 ; needs a hover-wait before entering
    (battery ?d - uav ?l - level)
    (next ?hi - level ?lo - level)        ; ?lo is one unit below ?hi
    (full ?l - level)
    (charger-at ?w - waypoint)
    (charger-free)
    (gripper-free ?d - uav)
    (holding ?d - uav ?p - pod)
    (pod-at ?p - pod ?w - waypoint)
    (target-at ?t - target ?w - waypoint)
    (inspected ?t - target)
    (has-data ?d - uav ?t - target)
    (operator-at ?w - waypoint)
    (data-delivered ?t - target))

  (:action fly
    :parameters (?d - uav ?from - waypoint ?to - waypoint ?hi - level ?lo - level)
    :precondition (and (at ?d ?from) (connected ?from ?to) (open ?to)
                       (battery ?d ?hi) (next ?hi ?lo))
    :effect (and (not (at ?d ?from)) (at ?d ?to)
                 (not (battery ?d ?hi)) (battery ?d ?lo)))

  (:action wait-for-clearance
    :parameters (?d - uav ?here - waypoint ?w - waypoint ?hi - level ?lo - level)
    :precondition (and (at ?d ?here) (connected ?here ?w) (gusty ?w)
                       (battery ?d ?hi) (next ?hi ?lo))
    :effect (and (open ?w) (not (gusty ?w))
                 (not (battery ?d ?hi)) (battery ?d ?lo)))

  (:action inspect
    :parameters (?d - uav ?t - target ?w - waypoint ?hi - level ?lo - level)
    :precondition (and (at ?d ?w) (target-at ?t ?w) (battery ?d ?hi) (next ?hi ?lo))
    :effect (and (inspected ?t) (has-data ?d ?t)
                 (not (battery ?d ?hi)) (battery ?d ?lo)))

  (:action pick-pod
    :parameters (?d - uav ?p - pod ?w - waypoint)
    :precondition (and (at ?d ?w) (pod-at ?p ?w) (gripper-free ?d))
    :effect (and (holding ?d ?p) (not (pod-at ?p ?w)) (not (gripper-free ?d))))

  (:action place-pod
    :parameters (?d - uav ?p - pod ?w - waypoint)
    :precondition (and (at ?d ?w) (holding ?d ?p))
    :effect (and (pod-at ?p ?w) (gripper-free ?d) (not (holding ?d ?p))))

  (:action charge
    :parameters (?d - uav ?w - waypoint ?l - level ?f - level)
    :precondition (and (at ?d ?w) (charger-at ?w) (charger-free)
                       (battery ?d ?l) (full ?f))
    :effect (and (not (battery ?d ?l)) (battery ?d ?f)))

  (:action hand-over-data
    :parameters (?d - uav ?t - target ?w - waypoint)
    :precondition (and (at ?d ?w) (operator-at ?w) (has-data ?d ?t))
    :effect (and (data-delivered ?t)))
)
