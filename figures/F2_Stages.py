import matplotlib.pyplot as plt

plt.rcParams.update({
    "font.size": 14,
    "axes.labelsize": 14,
    "xtick.labelsize": 14,
    "ytick.labelsize": 14,
    "legend.fontsize": 11,
})

pipelines = ["Manual", "Gated\nmanual", "GitOps"]

# Mean stage durations (s), from T1 stage logs (30 releases per pipeline)
stages = {
    "Poll wait and Git": [0.00, 0.00, 2.64],
    "Checks":            [0.00, 2.56, 1.76],
    "Build and push":    [1.81, 1.84, 2.08],
    "Replace and switch":[1.36, 0.90, 1.86],
}
measured_total = [3.24, 5.20, 8.29]

colors = ["#4C78A8", "#54A24B", "#BAB0AC", "#F58518"]

pipelines_rev = pipelines[::-1]
fig, ax = plt.subplots(figsize=(8, 3.4), dpi=600)

left = [0.0] * len(pipelines)
for (name, vals), c in zip(stages.items(), colors):
    vals_rev = vals[::-1]
    ax.barh(pipelines_rev, vals_rev, left=left, color=c, label=name,
            edgecolor="white", linewidth=0.8, height=0.5)
    left = [l + v for l, v in zip(left, vals_rev)]

for y, total in enumerate(measured_total[::-1]):
    ax.text(left[y] + 0.12, y, f"{total:.2f} s", va="center", fontsize=14)

ax.set_xlabel("Mean deployment time (s)")
ax.set_xlim(0, 10)
ax.grid(axis="x", linestyle="--", alpha=0.4)
ax.set_axisbelow(True)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.set_title("Deployment Time by Stage", fontsize=15)
leg = ax.legend(loc="upper right", ncol=2,
                frameon=True, fancybox=True, framealpha=1.0,
                facecolor="white", edgecolor="#CCCCCC",
                handlelength=1.2, columnspacing=1.0)
leg.get_frame().set_linewidth(1.5)

plt.tight_layout()
plt.savefig("F2_Stages.png", dpi=600, bbox_inches="tight")
plt.savefig("F2_Stages.pdf", bbox_inches="tight")
