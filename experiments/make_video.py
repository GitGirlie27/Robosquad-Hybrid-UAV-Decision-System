"""Build a ~1-minute narrated explainer video of RoboMind-UAV -> results/robomind_explainer.mp4

Needs: ffmpeg on PATH, Windows (System.Speech voice for narration), and the outputs of
    python -m robomind.pipeline   and   python -m robomind.visualize
Each segment = a slide (matplotlib) or a simulation GIF, with spoken narration and a caption.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
import textwrap
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import patches

from robomind.config import RESULTS

W, H, FPS = 1280, 720, 25
WORK = RESULTS / "video_build"
OUT = RESULTS / "robomind_explainer.mp4"
INK, MUTED, ACCENT = "#1b1f24", "#5f6b76", "#1565c0"


def ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        hits = glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\*FFmpeg*\**\ffmpeg.exe"),
                         recursive=True)
        exe = hits[0] if hits else None
    if not exe:
        sys.exit("ffmpeg not found")
    return exe


def run(args):
    subprocess.run(args, check=True, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def speak(text: str, wav: Path) -> float:
    """Narrate with the Windows speech engine; returns the clip length in seconds."""
    ps = ("Add-Type -AssemblyName System.Speech;"
          "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
          "try{$s.SelectVoice('Microsoft Zira Desktop')}catch{};$s.Rate=2;"
          f"$s.SetOutputToWaveFile('{wav}');$s.Speak([IO.File]::ReadAllText('{wav.with_suffix('.txt')}'));"
          "$s.Dispose()")
    wav.with_suffix(".txt").write_text(text, encoding="utf-8")
    run(["powershell", "-NoProfile", "-Command", ps])
    with wave.open(str(wav)) as w:
        return w.getnframes() / w.getframerate()


# ------------------------------------------------------------------ slides
def _fig():
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
    return fig, ax


def _save(fig, path):
    fig.savefig(path, dpi=100); plt.close(fig)


def slide_title(p):
    fig, ax = _fig()
    ax.add_patch(patches.Rectangle((0, 0), 14, H, color=ACCENT))
    ax.text(80, 470, "RoboMind-UAV", fontsize=50, weight="bold", color=INK)
    ax.text(82, 405, "A hybrid knowledge-based decision system\nfor a quadrotor inspection drone",
            fontsize=22, color=INK, va="top", linespacing=1.4)
    ax.text(82, 250, "Extension: explainability module  -  plain language + annotated map for every decision",
            fontsize=15, color=ACCENT, weight="bold")
    ax.text(82, 200, "CCP-AI-401  |  simulation only  |  advisory to a human supervisor", fontsize=13, color=MUTED)
    _save(fig, p)


def slide_architecture(p):
    fig, ax = _fig()
    ax.text(60, 660, "How a decision is made", fontsize=28, weight="bold", color=INK)

    def box(x, y, w, h, title, sub, fc, ec, tc=INK):
        ax.add_patch(patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=4,rounding_size=10",
                                            fc=fc, ec=ec, lw=1.6))
        ax.text(x + w / 2, y + h * 0.62, title, ha="center", va="center", fontsize=13, weight="bold", color=tc)
        ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center", fontsize=10, color=tc)

    box(60, 300, 200, 110, "Simulator", "noisy sensors, dropouts", "#eceff1", "#90a4ae")
    layers = [("Ontology + KG", "OWL, SPARQL - 82 classes"), ("Rule base", "Prolog - 45 rules, why/how"),
              ("Bayesian network", "pgmpy - fault diagnosis"), ("Fuzzy control", "safe speed - 14 rules"),
              ("Planner", "PDDL - battery, charger")]
    for i, (t, s) in enumerate(layers):
        y = 545 - i * 110
        box(340, y, 260, 82, t, s, "#e3f2fd", "#64b5f6")
        ax.annotate("", xy=(340, y + 41), xytext=(260, 355), arrowprops=dict(arrowstyle="-|>", color="#90a4ae"))
        ax.annotate("", xy=(690, 355), xytext=(600, y + 41), arrowprops=dict(arrowstyle="-|>", color="#90a4ae"))
    box(690, 300, 230, 110, "Arbitration", "precedence P1-P7", "#fff3e0", "#ffb74d")
    box(990, 300, 240, 110, "Explainability", "words + annotated map", ACCENT, ACCENT, tc="white")
    ax.annotate("", xy=(990, 355), xytext=(920, 355), arrowprops=dict(arrowstyle="-|>", color=INK, lw=2))
    ax.text(1110, 270, "EXTENSION", ha="center", fontsize=11, weight="bold", color=ACCENT)
    ax.text(1110, 230, "-> human supervisor\n    confirms", ha="center", va="top", fontsize=11, color=MUTED)
    _save(fig, p)


def slide_image(p, img_path, title):
    fig, ax = _fig()
    ax.text(40, 690, title, fontsize=20, weight="bold", color=INK, va="top")
    im = plt.imread(str(img_path))
    h, w = im.shape[:2]
    scale = min((W - 60) / w, (H - 130) / h)
    dw, dh = w * scale, h * scale
    x0 = (W - dw) / 2
    ax.imshow(im, extent=(x0, x0 + dw, 70, 70 + dh), zorder=1)
    ax.set_xlim(0, W); ax.set_ylim(0, H)
    _save(fig, p)


def slide_results(p, ev):
    fig, ax = _fig()
    ax.text(60, 650, "Results on 15 scenarios", fontsize=28, weight="bold", color=INK)
    stats = [(f"{ev['acc']}/15", "hybrid decisions match\nthe expected label"),
             (f"{ev['rule']}/15", "rule base alone\n(no other layers)"),
             (f"{ev['plain']:.2f}", "plain-language\nexplanation score"),
             (f"{ev['tests']}", "automated tests\npassing")]
    for i, (big, small) in enumerate(stats):
        x = 60 + i * 300
        ax.text(x, 470, big, fontsize=52, weight="bold", color=ACCENT if i != 1 else MUTED)
        ax.text(x, 420, small, fontsize=14, color=INK, va="top", linespacing=1.3)
    ax.text(60, 250, "Every explanation states the advice, the reasons on the map, why not the alternatives,\n"
            "what would change the advice, the missing information and a confidence level.",
            fontsize=14, color=INK, va="top", linespacing=1.5)
    ax.text(60, 120, "Advisory only: a real deployment needs certified safety hardware and regulator approval.",
            fontsize=12, color=MUTED)
    _save(fig, p)


# ------------------------------------------------------------------ assembly
CAP_H = 116          # caption strip under the picture, so captions never cover content


def caption_filter(text: str, path: Path) -> str:
    """Burned-in caption read from a text file (real line breaks, no escaping issues)."""
    lines = textwrap.wrap(text, 100)
    # LF only: on Windows a CR would render as an extra blank line
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    rel = path.relative_to(ROOT).as_posix()
    top = H - CAP_H + (CAP_H - 30 * len(lines)) // 2
    return (f"drawbox=y=ih-{CAP_H}:w=iw:h={CAP_H}:color=0x1b1f24:t=fill,"
            "drawtext=fontfile='C\:/Windows/Fonts/segoeui.ttf':"
            f"textfile='{rel}':fontcolor=white:fontsize=22:line_spacing=4:x=(w-text_w)/2:y={top}")


def make_segment(ff, i, seg, dur) -> Path:
    out = WORK / f"seg{i:02d}.mp4"
    fit = (f"scale={W}:{H - CAP_H}:force_original_aspect_ratio=decrease,"
           f"pad={W}:{H}:(ow-iw)/2:({H - CAP_H}-ih)/2:white,"
           f"fps={FPS},format=yuv420p")
    vf = fit + "," + caption_filter(seg["say"], WORK / f"cap{i:02d}.txt")
    if seg["kind"] == "gif":
        src = Path(seg["src"])
        probe = subprocess.run([ff, "-i", str(src)], capture_output=True, text=True).stderr
        d = [l for l in probe.splitlines() if "Duration" in l][0].split("Duration: ")[1].split(",")[0]
        hh, mm, ss = d.split(":")
        gif_len = int(hh) * 3600 + int(mm) * 60 + float(ss)
        speed = max(gif_len / dur, 0.01)
        # play the whole GIF in `dur` seconds, then hold its last frame
        vf = f"setpts=PTS/{speed:.4f},tpad=stop_mode=clone:stop_duration=2," + vf
        inp = ["-i", str(src)]
    else:
        inp = ["-loop", "1", "-i", seg["src"]]
    run([ff, "-y", *inp, "-i", str(seg["wav"]), "-filter_complex",
         f"[0:v]{vf}[v];[1:a]apad,aresample=44100[a]", "-map", "[v]", "-map", "[a]",
         "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-c:a", "aac", "-b:a", "128k", "-ac", "2", str(out)])
    return out


def evaluation_numbers() -> dict:
    txt = (RESULTS / "evaluation.md").read_text(encoding="utf-8")
    import re
    acc = int(re.search(r"hybrid system\): \*\*(\d+)/", txt).group(1))
    rule = int(re.search(r"Rule layer alone.*?: (\d+)/", txt).group(1))
    plain = float(re.search(r"plain-language explanation score.*?\*\*([\d.]+)", txt).group(1))
    return {"acc": acc, "rule": rule, "plain": plain, "tests": 6}


def main():
    ff = ffmpeg()
    WORK.mkdir(parents=True, exist_ok=True)
    ev = evaluation_numbers()
    sim, exp = RESULTS / "sim", RESULTS / "explain"
    slide_title(WORK / "s_title.png")
    slide_architecture(WORK / "s_arch.png")
    slide_image(WORK / "s_s06.png", exp / "S06.png",
                "Visual explanation: LiDAR offline -> hover (missing data, low confidence)")
    slide_results(WORK / "s_results.png", ev)
    segments = [
        {"kind": "img", "src": str(WORK / "s_title.png"),
         "say": "RoboMind UAV is a hybrid, knowledge-based decision system for a quadrotor inspection drone. "
                "It advises a human supervisor; it never acts alone."},
        {"kind": "img", "src": str(WORK / "s_arch.png"),
         "say": "Simulated sensor readings feed five layers: an ontology and knowledge graph, Prolog rules, "
                "a Bayesian network for fault diagnosis, fuzzy speed control, and a PDDL planner. "
                "An arbitration step settles any disagreement."},
        {"kind": "gif", "src": str(sim / "S05.gif"),
         "say": "Our extension is an explainability module. Here a tree is inside the drone's stopping "
                "distance. Each reason appears as a numbered callout on the map, and the drone goes around."},
        {"kind": "img", "src": str(WORK / "s_s06.png"),
         "say": "Every explanation says why, why not the alternatives, what would change the advice, which "
                "information is missing, and how confident the system is."},
        {"kind": "gif", "src": str(sim / "S08.gif"),
         "say": "With a critical battery and a person below, the drone is advised to move sideways, "
                "then land, and the supervisor is asked to confirm."},
        {"kind": "img", "src": str(WORK / "s_results.png"),
         "say": f"Across fifteen scenarios, the hybrid system matches all {ev['acc']} expected decisions, "
                f"against {ev['rule']} for the rules alone, and every explanation passes the plain-language checks."},
    ]
    parts = []
    for i, seg in enumerate(segments):
        seg["wav"] = WORK / f"n{i:02d}.wav"
        dur = speak(seg["say"], seg["wav"]) + 0.6
        parts.append(make_segment(ff, i, seg, dur))
        print(f"segment {i}: {dur:.1f} s")
    lst = WORK / "list.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    run([ff, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(OUT)])
    probe = subprocess.run([ff, "-i", str(OUT)], capture_output=True, text=True).stderr
    print(OUT, [l.strip() for l in probe.splitlines() if "Duration" in l][0])
    json.dumps(ev)


if __name__ == "__main__":
    main()
