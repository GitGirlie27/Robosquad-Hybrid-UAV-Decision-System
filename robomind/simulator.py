"""2D grid simulator for a quadrotor inspection UAV.

The world is a GRID_SIZE x GRID_SIZE grid (one cell = CELL_M metres).  Zones are
placed at the coordinates stored in the knowledge graph.  The UAV flies a
straight-line (Bresenham) route cell by cell; each cell drains battery as a
function of wind and motor health, and heats the motors when a motor fault is
present.  At the decision point the simulator returns NOISY sensor readings;
sensors listed in `dropouts` return None (missing data), which the reasoning
layers must handle explicitly.

All generated data is SYNTHETIC.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .config import CELL_M, GRID_SIZE, SEED


@dataclass
class World:
    zones: dict[str, tuple[int, int]]              # zone id -> (x, y)
    nofly: set[str]                                # zone ids that are no-fly
    obstacles: list[tuple[float, float]] = field(default_factory=list)  # metres
    people: list[tuple[float, float]] = field(default_factory=list)     # metres

    def zone_at(self, x: float, y: float) -> str | None:
        """Zone whose cell (radius 0.5 cell) contains the point (in cells)."""
        for z, (zx, zy) in self.zones.items():
            if abs(zx - x) <= 0.5 and abs(zy - y) <= 0.5:
                return z
        return None

    def geofence_distance(self, x: float, y: float) -> float:
        """Distance in metres from point (cells) to the nearest no-fly cell boundary."""
        best = math.inf
        for z in self.nofly:
            zx, zy = self.zones[z]
            dx = max(abs(x - zx) - 0.5, 0.0)
            dy = max(abs(y - zy) - 0.5, 0.0)
            best = min(best, math.hypot(dx, dy) * CELL_M)
        return best


@dataclass
class Environment:
    wind_mean: float = 3.0          # m/s
    wind_gust_sd: float = 0.5       # m/s
    visibility: float = 9000.0      # m
    gps_interference: bool = False
    motor_fault: bool = False
    battery_old: bool = False


def bresenham(a: tuple[int, int], b: tuple[int, int]) -> list[tuple[int, int]]:
    (x0, y0), (x1, y1) = a, b
    pts, dx, dy = [], abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        pts.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return pts
        e2 = 2 * err
        if e2 >= dy:
            err += dy; x0 += sx
        if e2 <= dx:
            err += dx; y0 += sy


class UAVSim:
    """Minimal kinematic + energy model of one quadrotor."""

    BASE_DRAIN = 1.6   # % battery per 50 m cell in calm air (synthetic assumption)

    def __init__(self, world: World, env: Environment, start: tuple[int, int],
                 battery: float, seed: int = SEED):
        self.world, self.env = world, env
        self.x, self.y = float(start[0]), float(start[1])
        self.battery = battery
        self.motor_temp = 40.0
        self.rng = np.random.default_rng(seed)
        self.drain_log: list[float] = []
        self.path: list[tuple[int, int]] = [start]

    # ---------------- dynamics ----------------
    def _wind(self) -> float:
        return max(0.0, self.rng.normal(self.env.wind_mean, self.env.wind_gust_sd))

    def step_to(self, cell: tuple[int, int]) -> None:
        w = self._wind()
        drain = self.BASE_DRAIN * (1 + (w / 10.0) ** 2)
        if self.env.motor_fault:
            drain *= 1.35
            self.motor_temp += self.rng.normal(6.0, 1.0)
        else:
            self.motor_temp += self.rng.normal(0.8, 0.3)
        if self.env.battery_old:
            drain *= 1.25
        self.battery = max(0.0, self.battery - drain)
        self.drain_log.append(drain)
        self.x, self.y = float(cell[0]), float(cell[1])
        self.path.append(cell)

    def fly_towards(self, target: tuple[int, int], cells: int) -> None:
        route = bresenham((int(self.x), int(self.y)), target)[1:]
        for c in route[:cells]:
            self.step_to(c)

    # ---------------- sensing ----------------
    def _nearest(self, pts: list[tuple[float, float]]) -> float:
        if not pts:
            return math.inf
        px, py = self.x * CELL_M, self.y * CELL_M
        return min(math.hypot(px - ox, py - oy) for ox, oy in pts)

    def sense(self, dropouts: set[str] | None = None,
              overrides: dict | None = None) -> dict:
        """Return noisy sensor readings (None = sensor missing)."""
        dropouts = dropouts or set()
        r = self.rng
        obstacle = self._nearest(self.world.obstacles)
        hdop_true = 7.5 if self.env.gps_interference else 1.1
        mean_drain = float(np.mean(self.drain_log)) if self.drain_log else self.BASE_DRAIN
        vib_true = 0.9 if self.env.motor_fault else 0.25
        vib_true += 0.04 * self.env.wind_mean
        readings = {
            "battery": round(self.battery + r.normal(0, 0.5), 1),
            "wind_speed": round(max(0.0, self._wind() + r.normal(0, 0.3)), 1),
            "obstacle_dist": round(min(obstacle, 30.0) + r.normal(0, 0.2), 1),
            "gps_hdop": round(max(0.5, hdop_true + r.normal(0, 0.2)), 1),
            "visibility": round(self.env.visibility + r.normal(0, 100), 0),
            "geofence_dist": round(min(self.world.geofence_distance(self.x, self.y), 500.0), 1),
            "motor_temp": round(self.motor_temp + r.normal(0, 0.5), 1),
            "drain_rate": round(mean_drain + r.normal(0, 0.05), 2),        # % per cell
            "vibration": round(max(0.0, vib_true + r.normal(0, 0.05)), 2),  # g RMS
            "position_drift": round(max(0.0, (0.4 + 0.25 * self.env.wind_mean
                                             + (2.5 if self.env.gps_interference else 0.0))
                                        + r.normal(0, 0.2)), 2),           # metres
            "person_detected": self._nearest(self.world.people) < 40.0,
            "camera_obstacle": False,
        }
        readings.update(overrides or {})
        for s in dropouts:
            readings[s] = None
        readings["zone"] = self.world.zone_at(self.x, self.y)
        readings["position"] = (int(self.x), int(self.y))
        return readings


def build_world(zones: dict[str, tuple[int, int]], nofly: set[str], scenario: dict) -> World:
    return World(zones=zones, nofly=nofly,
                 obstacles=[tuple(o) for o in scenario.get("obstacles_m", [])],
                 people=[tuple(p) for p in scenario.get("people_m", [])])


def run_simulation(scenario: dict, zones: dict[str, tuple[int, int]], nofly: set[str],
                   seed: int = SEED) -> tuple[dict, UAVSim]:
    """Fly the scenario's route up to the decision point and return sensor readings."""
    world = build_world(zones, nofly, scenario)
    env = Environment(**scenario.get("environment", {}))
    start = tuple(scenario.get("start", zones["zone_base"]))
    sim = UAVSim(world, env, start, scenario.get("battery_start", 90.0), seed=seed)
    sim.motor_temp = scenario.get("motor_temp_start", 40.0)
    target = zones[scenario["target_zone"]]
    sim.fly_towards(target, scenario.get("cells_flown", 3))
    readings = sim.sense(set(scenario.get("dropouts", [])), scenario.get("sensor_overrides"))
    return readings, sim
