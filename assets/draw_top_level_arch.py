"""Draw top-level-arch.png for version-2 in the style of the original diagram.

Step numbers match the numbered architecture steps in README.md.
Usage (from the repo root): uv run python assets/draw_top_level_arch.py top-level-arch.png
"""
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Ellipse, FancyBboxPatch, Circle  # noqa: E402

FONT = 9
fig, ax = plt.subplots(figsize=(9, 13.5), dpi=110)
ax.set_xlim(0, 100)
ax.set_ylim(-20, 130)
ax.axis("off")


def ellipse(x, y, w, h, text, num=None):
    ax.add_patch(Ellipse((x, y), w, h, facecolor="white", edgecolor="black", lw=1.1, zorder=2))
    ax.text(x, y, text, ha="center", va="center", fontsize=FONT, zorder=3)
    if num is not None:
        cx, cy = x + w * 0.40, y - h * 0.38
        ax.add_patch(Circle((cx, cy), 1.7, facecolor="#fff200", edgecolor="#b59a00", lw=1, zorder=4))
        ax.text(cx, cy, str(num), ha="center", va="center", fontsize=FONT - 1, zorder=5)
    return dict(x=x, y=y, w=w, h=h)


def box(x, y, w, h, text, bold=False, lw=1.1):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="square,pad=0",
                                facecolor="white", edgecolor="black", lw=lw, zorder=2))
    ax.text(x, y, text, ha="center", va="center", fontsize=FONT,
            fontweight="bold" if bold else "normal", zorder=3)
    return dict(x=x, y=y, w=w, h=h)


def arrow(p, q, label=None, label_xy=None, path=None):
    """Arrow from point p to point q, optionally through intermediate points."""
    pts = [p] + (path or []) + [q]
    for a, b in zip(pts[:-2], pts[1:-1]):
        ax.plot([a[0], b[0]], [a[1], b[1]], color="black", lw=1, zorder=1)
    ax.annotate("", xy=pts[-1], xytext=pts[-2], zorder=1,
                arrowprops=dict(arrowstyle="-|>", color="black", lw=1, shrinkA=0, shrinkB=0))
    if label:
        lx, ly = label_xy or ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        ax.text(lx, ly, label, ha="center", va="center", fontsize=FONT - 1,
                backgroundcolor="white", zorder=3)


def top(n): return (n["x"], n["y"] + n["h"] / 2)
def bottom(n): return (n["x"], n["y"] - n["h"] / 2)
def left(n): return (n["x"] - n["w"] / 2, n["y"])
def right(n): return (n["x"] + n["w"] / 2, n["y"])


# Question
ax.text(50, 127, '"What is the effect of knocking out\nMK in the MAPK cascade?"',
        ha="center", va="center", fontsize=FONT)

# 1, 2: model and analysis selection
n1 = ellipse(50, 116, 40, 7, "Which BioModels model is most\nappropriate? (LLM)", 1)
n2 = ellipse(50, 104, 40, 7, "Which analysis type is most\nappropriate? (LLM)", 2)
c1 = box(10, 116, 19, 9, "Curated set of\nBioModels models\n(with their species\nand reactions)")
c2 = box(10, 104, 18, 4.5, "Set of analyses")
f1 = box(88, 116, 23, 8, "\"I can't find an\nappropriate model\"\n(and says why)", lw=2)
f2 = box(88, 104, 23, 8, "\"I can't find an\nappropriate\nanalysis type\"", lw=2)
arrow((50, 124.5), top(n1))
arrow(right(c1), left(n1))
arrow(right(c2), left(n2))
arrow(right(n1), left(f1))
ax.text(73.3, 117.8, "failed", ha="center", va="center", fontsize=FONT - 1)
arrow(right(n2), left(f2))
ax.text(73.3, 105.8, "failed", ha="center", va="center", fontsize=FONT - 1)
arrow(bottom(n1), top(n2))

# 3: one kiro-cli session
kx0, kx1, ky0, ky1 = 14, 86, 55, 96
ax.add_patch(FancyBboxPatch((kx0, ky0), kx1 - kx0, ky1 - ky0, boxstyle="round,pad=0,rounding_size=2",
                            facecolor="#f2f2f2", edgecolor="black", lw=1.4, ls="--", zorder=0))
ax.text(kx0 + 1.5, ky1 - 2.2, "One kiro-cli session, following its task", ha="left", va="center",
        fontsize=FONT, fontweight="bold")
ax.add_patch(Circle((kx1 - 3, ky1 - 2.6), 1.7, facecolor="#fff200", edgecolor="#b59a00", lw=1, zorder=4))
ax.text(kx1 - 3, ky1 - 2.6, "3", ha="center", va="center", fontsize=FONT - 1, zorder=5)
arrow(bottom(n2), (50, ky1))

a = ellipse(44, 89, 30, 5.5, "Write simulation.py")
b = ellipse(44, 79, 34, 6.5, "Run it until the species settle\n(Python, COPASI)")
fix = ellipse(26, 68, 20, 5.5, "Fix the code")
crit = ellipse(62, 69, 32, 7, "Critique the code,\nstdout and plots")
ref = ellipse(74, 79, 20, 5.5, "Refine the code")
notes = ellipse(62, 59.5, 42, 5.5, "Write NOTES.md (final critique)")
arrow(bottom(a), top(b))
arrow((b["x"] - 9, b["y"] - 2.4), top(fix), "errors", (27, 74.5))
arrow(left(fix), (b["x"] - 15, b["y"]), path=[(15.5, 68), (15.5, 79)])
arrow((b["x"] + 6, b["y"] - 2.6), top(crit), "runs cleanly", (62.5, 75.2))
arrow((crit["x"] + 11, crit["y"] + 2.6), bottom(ref))
ax.text(76.5, 73.6, "needs work", ha="left", va="center", fontsize=FONT - 1)
arrow(left(ref), right(b))
arrow(bottom(crit), top(notes))
ax.text(63.5, 63.9, "done", ha="left", va="center", fontsize=FONT - 1)

# 4: engine's own final run
n4 = ellipse(50, 47.8, 50, 7, "The engine runs the final simulation\nitself (Python, COPASI)", 4)
f4 = box(88, 47.8, 20, 6, "Error:\nno report written", lw=2)
arrow((50, ky0), top(n4))
arrow(right(n4), left(f4))
ax.text(76.5, 49.6, "fails", ha="center", va="center", fontsize=FONT - 1)

# 5: one kiro-cli session writes and reviews the report
rx0, rx1, ry0, ry1 = 14, 86, 24.5, 40
ax.add_patch(FancyBboxPatch((rx0, ry0), rx1 - rx0, ry1 - ry0, boxstyle="round,pad=0,rounding_size=2",
                            facecolor="#f2f2f2", edgecolor="black", lw=1.4, ls="--", zorder=0))
ax.text(rx0 + 1.5, ry1 - 2.0, "Another kiro-cli session, following its task", ha="left", va="center",
        fontsize=FONT, fontweight="bold")
ax.add_patch(Circle((rx1 - 3, ry1 - 2.4), 1.7, facecolor="#fff200", edgecolor="#b59a00", lw=1, zorder=4))
ax.text(rx1 - 3, ry1 - 2.4, "5", ha="center", va="center", fontsize=FONT - 1, zorder=5)
w5 = ellipse(34, 30, 28, 6.5, "Write report.md from\nthe evidence")
r5 = ellipse(66, 30, 28, 6.5, "Review it against\nthe evidence")
arrow(bottom(n4), (50, ry1))
arrow(right(w5), left(r5))
ap = box(50, 20.2, 54, 4.6, "The engine adds the Appendices\n(code, stdout, plots)")
arrow((50, ry0), top(ap))

# 6-8: independent check and fix loop
n6 = ellipse(67, 10.5, 46, 7.5, "Independent critique of the report (LMM)\nplots + engine's image-link check", 6)
n7 = ellipse(67, 0.5, 36, 6, "Evaluate the critique (LLM)", 7)
n8 = ellipse(20, 10.5, 36, 10.5, "Fix the report (kiro-cli call)\nedits report.md in place\nAppendices re-attached", 8)
done = box(67, -9.5, 14, 4, "finished", bold=True, lw=2)
arrow((67, 17.9), top(n6))
arrow(bottom(n6), top(n7))
arrow(left(n7), bottom(n8), path=[(20, 0.5)])
ax.text(34, -3.4, '"work is required"\n(at most 2 fix rounds)', ha="center", va="center", fontsize=FONT - 1)
arrow(right(n8), left(n6))
arrow(bottom(n7), top(done))
ax.text(68.5, -4.7, '"no extra work is required"', ha="left", va="center", fontsize=FONT - 1)
# after the last allowed fix, a check that still flags the report fails the run
err = box(33, -10.8, 31, 8.5,
          "Error: still flagged after\n2 fix rounds (last draft\nand critique saved)", lw=2)
arrow((57.5, -2.05), right(err), path=[(57.5, -10.8)])
ax.text(17.5, -17.0, "DELIVER_UNRESOLVED_REPORT=1 delivers the report\nwith a warning instead of failing",
        ha="left", va="center", fontsize=FONT - 2, style="italic")

fig.savefig(sys.argv[1], bbox_inches="tight", pad_inches=0.15, facecolor="white")
print("wrote", sys.argv[1])
