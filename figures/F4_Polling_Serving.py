import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.size": 13,
    "axes.labelsize": 13,
    "xtick.labelsize": 12,
    "ytick.labelsize": 12,
    "legend.fontsize": 8,
})

def style(ax, title):
    ax.set_title(title, fontsize=13)
    ax.grid(linestyle="--", alpha=0.4)
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

def legend(ax, **kw):
    leg = ax.legend(frameon=True, fancybox=True, framealpha=1.0,
                    facecolor="white", edgecolor="#CCCCCC", **kw)
    leg.get_frame().set_linewidth(1.5)

fig, (a1, a2) = plt.subplots(1, 2, figsize=(6.4, 3.9), dpi=600)

# (a) Polling sensitivity: mean GitOps deployment time (n = 30, 8, 8)
poll = np.array([1, 10, 30])
mean = np.array([8.29, 16.90, 33.43])
slope, icpt = np.polyfit(poll, mean, 1)
xs = np.linspace(0, 32, 50)
a1.plot(xs, icpt + slope * xs, color="#4C78A8", lw=1.5, ls="-",
        label=f"Fit, {slope:.2f} s per s")
a1.scatter(poll, mean, color="#4C78A8", s=45, zorder=3, label="GitOps mean")
a1.axhline(5.20, color="#54A24B", ls="--", lw=1.5, label="Gated manual")
for p, m, off, ha in zip(poll, mean, [(8, 2), (8, -14), (-6, 7)], ["left", "left", "right"]):
    a1.annotate(f"{m:.1f}", (p, m), textcoords="offset points", xytext=off,
                ha=ha, fontsize=11)
a1.set_xlabel("Poll interval (s)")
a1.set_ylabel("Deployment time (s)")
a1.set_xlim(0, 32); a1.set_ylim(0, 40)
a1.set_xticks([0, 10, 20, 30])
style(a1, "(a) Polling Cost")
legend(a1, loc="upper left", labelspacing=0.3, borderpad=0.4)

# (b) Serving throughput vs replicas (CPU, shared 2-core host)
reps = [1, 2, 4]
thr = {
    ("MobileNetV3", 50): [476, 673, 709],
    ("MobileNetV3", 10): [537, 689, 706],
    ("ResNet18", 50):    [212, 291, 251],
    ("ResNet18", 10):    [199, 277, 246],
}
cmap = {"MobileNetV3": "#F58518", "ResNet18": "#B279A2"}
for (m, c), v in thr.items():
    a2.plot(reps, v, color=cmap[m], marker="o" if c == 50 else "s", ms=5,
            ls="-" if c == 50 else ":", lw=1.5, label=f"{m.replace('V3','')}, {c} cl.")
a2.set_xticks(reps)
a2.set_xlabel("Replicas")
a2.set_ylabel("Throughput (req/s)")
a2.set_ylim(0, 800)
style(a2, "(b) Serving Throughput")
legend(a2, loc="center right", bbox_to_anchor=(1.0, 0.6), labelspacing=0.3, borderpad=0.4, handlelength=1.6)

fig.suptitle("Polling Cost and Serving Behavior", fontsize=15)
plt.tight_layout(w_pad=1.0)
plt.savefig("F4_Polling_Serving.png", dpi=600, bbox_inches="tight")
plt.savefig("F4_Polling_Serving.pdf", bbox_inches="tight")
