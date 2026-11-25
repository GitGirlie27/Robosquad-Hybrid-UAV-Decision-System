"""Visual simulation of RoboMind-UAV scenarios.

For each scenario this renders an animated GIF (results/sim/<id>.gif):
  phase 1  the UAV flies its route on the 2D grid (battery, wind, sensors live)
  phase 2  EXPLAIN: the explainability module (extension) reveals its reasons one at a
           time - a numbered callout on the map + the matching plain-language sentence
  phase 3  the advisory action is executed, with the full plain-language explanation
           (why / why not / what would change it / confidence) beside the map
plus a final-frame PNG, an overview sheet and results/sim/index.html (annotated map,
animation, plain explanation, collapsible technical trace).

Usage:  python -m robomind.visualize            # all scenarios
        python -m robomind.visualize S05 S13    # selected
"""
from __future__ import annotations

import json
import sys
import textwrap

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import animation, patches

from . import explainability as X
from . import knowledge as K
from .config import CELL_M, GRID_SIZE, RESULTS, SEED
from .pipeline import load_scenarios, run_scenario
from .simulator import run_simulation

OUT = RESULTS / "sim"
DECISION_COLOR = {"continue": "#2e7d32", "slow_down": "#f9a825", "reroute": "#ef6c00",
                  "hold": "#6a1b9a", "return_home": "#1565c0", "land_now": "#c62828"}
ZONE_STYLE = {"zone_base": ("#a5d6a7", "BASE / charger"), "zone_windfarm": ("#90caf9", "Wind farm"),
              "zone_solar": ("#90caf9", "Solar array"), "zone_village": ("#ffcc80", "Village"),
              "zone_forest": ("#66bb6a", "Forest"), "zone_substation": ("#ef9a9a", "Substation"),
              "zone_airfield": ("#ef9a9a", "Airfield")}


def _plan_route(result: dict, zones: dict) -> list[tuple[float, float]]:
    p = result.get("final_plan")
    if not p or not p.get("plan"):
        return []
    route = []
    for step in p["plan"]:
        parts = step.split()
        if parts[0] == "fly":
            a, b = parts[2], parts[3]
            if not route:
                route.append(zones[a])
            route.append(zones[b])
    return route


def _draw_world(ax, zones, nofly, scn):
    ax.set_xlim(-0.6, GRID_SIZE - 0.4); ax.set_ylim(-0.6, GRID_SIZE - 0.4)
    ax.set_aspect("equal"); ax.set_xticks(range(GRID_SIZE)); ax.set_yticks(range(GRID_SIZE))
    ax.grid(True, color="#e0e0e0", lw=0.6); ax.set_axisbelow(True)
    ax.set_xlabel(f"x (cell = {CELL_M} m)"); ax.set_ylabel("y")
    for a, b in K.flyable_edges():
        (x0, y0), (x1, y1) = zones[a], zones[b]
        ax.plot([x0, x1], [y0, y1], color="#bdbdbd", lw=1, ls=":", zorder=1)
    for z, (x, y) in zones.items():
        col, label = ZONE_STYLE.get(z, ("#eeeeee", z))
        if z in nofly:
            ax.add_patch(patches.Rectangle((x - 1.5, y - 1.5), 3, 3, fc="none", ec="#e53935",
                                           ls="--", lw=1, zorder=1))          # 50 m warning buffer
            ax.add_patch(patches.Rectangle((x - .5, y - .5), 1, 1, fc=col, ec="#c62828",
                                           hatch="///", lw=1.5, zorder=2))
            label += "\n(NO-FLY)"
        else:
            ax.add_patch(patches.Rectangle((x - .5, y - .5), 1, 1, fc=col, ec="#616161", lw=1, zorder=2))
        ax.text(x, y - 0.62, label, ha="center", va="top", fontsize=6.5, zorder=3)
    for ox, oy in scn.get("obstacles_m", []):
        ax.plot(ox / CELL_M, oy / CELL_M, marker="^", color="#1b5e20", ms=11, zorder=4)
        ax.text(ox / CELL_M + .15, oy / CELL_M + .15, "tree", fontsize=6.5, zorder=4)
    for px, py in scn.get("people_m", []):
        ax.plot(px / CELL_M, py / CELL_M, marker="P", color="#8e24aa", ms=10, zorder=4)
        ax.text(px / CELL_M + .15, py / CELL_M - .3, "person", fontsize=6.5, color="#8e24aa", zorder=4)


def _fmt(v, unit=""):
    return "MISSING" if v is None else f"{v}{unit}"


def _sensor_text(rd: dict, battery: float, wind: float | None) -> str:
    return (f"battery   {battery:5.1f} %\n"
            f"wind      {_fmt(wind, ' m/s')}\n"
            f"obstacle  {_fmt(rd.get('obstacle_dist'), ' m')}\n"
            f"GPS HDOP  {_fmt(rd.get('gps_hdop'))}\n"
            f"motor     {_fmt(rd.get('motor_temp'), ' C')}\n"
            f"geofence  {_fmt(rd.get('geofence_dist'), ' m')}\n"
            f"vibration {_fmt(rd.get('vibration'), ' g')}\n"
            f"person    {rd.get('person_detected')}   camera-obst {rd.get('camera_obstacle')}")


def _decision_text(r: dict) -> str:
    bn, fz, ru = r["bn"], r["fuzzy"], r["rules"]
    top = fz["fired"][0]["rule"] if fz["fired"] else "-"
    lines = [f"RULES   -> {ru['decision']}  ({', '.join(ru['fired_rules'][:5])})",
             f"BN      -> risk {bn['risk']}  P(high)={bn['p_risk']['high']:.2f}  P(motor)={bn['p_motor_fault']:.2f}",
             f"FUZZY   -> {fz['speed']} m/s  (top {top})"]
    if r["ontology"]["faults"]:
        f = r["ontology"]["faults"][0]
        lines.append(f"ONTOLOGY-> {f['fault']} => {f['recovery'][0]}")
    p = r.get("plan")
    if p:
        lines.append(f"PLANNER -> {p['goal']}: " + (f"{p['length']} steps" if p["solvable"] else "NO PLAN"))
    for c in r["resolution"]["conflicts"]:
        lines.append(textwrap.fill(f"CONFLICT {c['cid']} ({c['layers'][0]} vs {c['layers'][1]}, "
                                   f"{c['precedence']}): {c['resolution']}", 72, subsequent_indent="   "))
    return "\n".join(lines)


def animate(scn: dict, save_gif: bool = True) -> dict:
    zones, nofly = K.zone_coordinates(), K.nofly_zones()
    r = run_scenario(scn)
    _, sim = run_simulation(scn, zones, nofly, seed=SEED)     # same seed -> same trajectory
    path = sim.path
    drains = [0.0] + sim.drain_log
    batt = [scn.get("battery_start", 90.0)]
    for d in sim.drain_log:
        batt.append(max(0.0, batt[-1] - d))
    rd = r["readings"]
    dec = r["decision"]
    color = DECISION_COLOR[dec]
    route = _plan_route(r, zones)
    pos = path[-1]
    if route and tuple(route[0]) != tuple(pos):
        route = [pos] + route

    n_fly = max(len(path), 2) * 4
    x = r["plain"]
    n_reasons = len(x["reasons"])
    n_think = 4 + 7 * n_reasons
    n_act = max(len(route), 2) * 5 if route else 14
    total = n_fly + n_think + n_act

    fig = plt.figure(figsize=(13, 7.2))
    ax = fig.add_axes([0.04, 0.08, 0.5, 0.82])
    side = fig.add_axes([0.57, 0.08, 0.41, 0.82]); side.axis("off")
    _draw_world(ax, zones, nofly, scn)
    fig.suptitle(f"RoboMind-UAV  |  {scn['id']}: {scn['title']}", fontsize=13, weight="bold")
    trail, = ax.plot([], [], color="#424242", lw=2, zorder=5)
    act_line, = ax.plot([], [], color=color, lw=2.5, ls="--", zorder=5)
    uav = ax.scatter([], [], s=160, marker="X", color="#212121", zorder=6)
    halo = patches.Circle((0, 0), 0.0, fc="none", ec=color, lw=2, zorder=6)
    ax.add_patch(halo)
    callouts = X.draw_callouts(ax, x, r, scn, zones, nofly)
    context = X.draw_context(ax, x, r)
    for a in [a for g in callouts for a in g] + context:
        a.set_visible(False)
    t_head = side.text(0, 1.0, "", fontsize=11, weight="bold", va="top", family="monospace")
    t_sens = side.text(0, 0.93, "", fontsize=9.5, va="top", family="monospace")
    t_dec = side.text(0, 0.55, "", fontsize=8.6, va="top", family="monospace")
    t_why = side.text(0, 0.87, "", fontsize=8.3, va="top", linespacing=1.3)
    t_big = side.text(0, 0.955, "", fontsize=15, weight="bold", va="top", color=color)
    t_note = side.text(0, -0.06, "advisory output - human supervisor confirms", fontsize=8, color="#757575")

    def frame(i):
        if i < n_fly:                                    # phase 1: flying
            k = min(int(i / 4), len(path) - 1)
            xs, ys = zip(*path[:k + 1])
            trail.set_data(xs, ys); uav.set_offsets([path[k]])
            wind = rd.get("wind_speed")
            t_head.set_text(f"PHASE 1  flying -> {scn['target_zone']}   step {k}/{len(path) - 1}")
            t_sens.set_text(_sensor_text(rd if k == len(path) - 1 else {**rd, "obstacle_dist": "..."},
                                         batt[k], wind))
            t_dec.set_text(""); t_big.set_text(""); t_why.set_text("")
        elif i < n_fly + n_think:                        # phase 2: explaining
            j = i - n_fly
            k = min(n_reasons, max(0, (j - 2) // 7 + 1))
            t_head.set_text(f"PHASE 2  explaining the decision - reason {k}/{n_reasons}")
            t_sens.set_text("")
            t_big.set_text(x["headline"])
            for g in callouts[:k]:
                for a in g:
                    a.set_visible(True)
            for a in context:
                a.set_visible(True)
            t_why.set_text(X.panel_text(x, width=72, upto=k))
            halo.set_center(pos); halo.set_radius(0.2 + 0.05 * (j % 5))
        else:                                            # phase 3: acting
            j = i - n_fly - n_think
            t_head.set_text("PHASE 3  advisory action (supervisor confirms)")
            t_sens.set_text(""); t_dec.set_text("")
            t_big.set_text(x["headline"])
            t_why.set_text(X.panel_text(x, width=72))
            if route:
                seg = min(len(route) - 1, j // 5 + 1)
                frac = (j % 5) / 5 if j // 5 + 1 <= len(route) - 1 else 1.0
                pts = route[:seg]
                a, b = route[seg - 1], route[seg]
                cur = (a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac)
                xs, ys = zip(*(pts + [cur]))
                act_line.set_data(xs, ys); uav.set_offsets([cur]); halo.set_center(cur)
                halo.set_radius(0.3)
            elif dec == "land_now":
                s = max(20, 160 - j * 10)
                uav.set_sizes([s]); halo.set_center(pos); halo.set_radius(0.15 + 0.03 * j)
            else:                                        # hold: hover pulse
                halo.set_center(pos); halo.set_radius(0.2 + 0.08 * (j % 4))
        return trail, act_line, uav, halo, t_head, t_sens, t_dec, t_big, t_why

    OUT.mkdir(parents=True, exist_ok=True)
    anim = animation.FuncAnimation(fig, frame, frames=total, interval=180, blit=False)
    gif = OUT / f"{scn['id']}.gif"
    if save_gif:
        anim.save(gif, writer=animation.PillowWriter(fps=6), dpi=80)
    frame(total - 1)
    png = OUT / f"{scn['id']}_final.png"
    fig.savefig(png, dpi=110)
    plt.close(fig)
    return {"id": scn["id"], "gif": str(gif), "png": str(png), "result": r}


def overview(results: list[dict]) -> str:
    zones, nofly = K.zone_coordinates(), K.nofly_zones()
    n = len(results)
    cols = 5
    rows = (n + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(cols * 3.6, rows * 3.9))
    for ax, item in zip(axes.flat, results):
        r = item["result"]
        scn = next(s for s in load_scenarios() if s["id"] == r["id"])
        _draw_world(ax, zones, nofly, scn)
        _, sim = run_simulation(scn, zones, nofly, seed=SEED)
        xs, ys = zip(*sim.path)
        ax.plot(xs, ys, color="#424242", lw=2, zorder=5)
        route = _plan_route(r, zones)
        if route:
            rx, ry = zip(*([sim.path[-1]] + route))
            ax.plot(rx, ry, color=DECISION_COLOR[r["decision"]], lw=2, ls="--", zorder=5)
        ax.scatter(*sim.path[-1], marker="X", s=90, color="#212121", zorder=6)
        ok = "✓" if r["decision"] == r["expected"] else "✗"
        ax.set_title(f"{r['id']} {ok} {r['decision']}", fontsize=10, color=DECISION_COLOR[r["decision"]],
                     weight="bold")
        ax.set_xlabel(""); ax.set_ylabel(""); ax.tick_params(labelsize=5)
        for t in ax.texts:
            t.set_fontsize(4.5)
    for ax in list(axes.flat)[n:]:
        ax.axis("off")
    fig.suptitle("RoboMind-UAV - all scenarios (grey: flown path, dashed: advisory action)", fontsize=13)
    fig.tight_layout()
    p = OUT / "overview.png"
    fig.savefig(p, dpi=120)
    plt.close(fig)
    return str(p)


def main(ids: list[str] | None = None):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    out = []
    for scn in load_scenarios():
        if ids and scn["id"] not in ids:
            continue
        item = animate(scn)
        print(f"{scn['id']}: {item['result']['decision']:<12} -> {item['gif']}")
        out.append(item)
    if not ids:
        print("overview:", overview(out))
        print("viewer:", html_index())
        (OUT / "index.json").write_text(json.dumps([{"id": o["id"], "gif": o["gif"]} for o in out], indent=1))
    return out


def html_index() -> str:
    """Write results/sim/index.html: every animation with its full explanation."""
    import html
    cards = []
    for scn in load_scenarios():
        p = RESULTS / f"{scn['id']}.json"
        if not p.exists():
            continue
        r = json.loads(p.read_text(encoding="utf-8"))
        ok = r["decision"] == scn["expected"]
        cards.append(f"""<section><h2>{scn['id']} — {html.escape(scn['title'])}
<span class="tag" style="background:{DECISION_COLOR[r['decision']]}">{r['decision']}</span>
<span class="{'ok' if ok else 'bad'}">{'✓ matches expected' if ok else '✗ expected ' + scn['expected']}</span></h2>
<h3>Visual explanation (annotated map)</h3><img src="../explain/{scn['id']}.png" alt="annotated map {scn['id']}">
<h3>Simulation</h3><img src="{scn['id']}.gif" alt="simulation {scn['id']}">
<h3>Plain-language explanation</h3><pre class="plain">{html.escape(r['plain_text'])}</pre>
<details><summary>Technical trace (rules, probabilities, axioms, plan)</summary><pre>{html.escape(r['explanation'])}</pre></details></section>""")
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>RoboMind-UAV Simulation</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
body{{font-family:system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:16px;background:#fafafa;color:#212121}}
section{{background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:12px 16px;margin:18px 0}}
h2{{font-size:17px}} img{{max-width:100%;border:1px solid #eee}}
pre{{white-space:pre-wrap;font-size:12px;background:#f5f5f5;padding:10px;border-radius:6px}} pre.plain{{font-family:system-ui,sans-serif;font-size:14px;background:#f1f8e9}} h3{{font-size:14px;margin:14px 0 6px}} summary{{cursor:pointer;color:#455a64}}
.tag{{color:#fff;border-radius:4px;padding:2px 8px;font-size:13px;margin-left:8px}}
.ok{{color:#2e7d32;font-size:13px;margin-left:8px}} .bad{{color:#c62828;font-size:13px;margin-left:8px}}
</style></head><body><h1>RoboMind-UAV — simulated scenarios</h1>
<p>Extension: <b>explainability module</b> - every decision gets an annotated map (numbered reasons on the map) and a plain-language explanation for the supervisor. Grey: flown path · dashed: advisory action · hatched red: no-fly zone (dashed: 50 m buffer). Advisory output only.</p>
<img src="overview.png" alt="overview">{''.join(cards)}</body></html>"""
    out = OUT / "index.html"
    out.write_text(page, encoding="utf-8")
    return str(out)


if __name__ == "__main__":
    main(sys.argv[1:] or None)
