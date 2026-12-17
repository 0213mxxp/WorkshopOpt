"""Static scientific figures from saved run records; no generated data values."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Rectangle
import numpy as np
import pandas as pd
from .io import load_scenario

COLORS = {"baseline":"#AAB6C3","greedy":"#C3A16E","sa":"#617F9D","ga":"#5EAAA1","nsga2":"#087F8C"}


def _style():
    plt.rcParams.update({"font.family":"sans-serif","font.sans-serif":["Arial","DejaVu Sans"],"font.size":9,"axes.spines.top":False,"axes.spines.right":False,"axes.labelcolor":"#273E52","text.color":"#273E52","axes.edgecolor":"#7F8E9C","svg.fonttype":"none","pdf.fonttype":42,"legend.frameon":False,"figure.facecolor":"white"})


def _save(fig,folder,name,caption):
    folder = Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    fig.savefig(folder/(name+".png"),dpi=220,bbox_inches="tight",facecolor="white")
    fig.savefig(folder/(name+".svg"),bbox_inches="tight",facecolor="white")
    fig.savefig(folder/(name+".pdf"),bbox_inches="tight",facecolor="white")
    (folder/(name+".caption.txt")).write_text(caption,encoding="utf-8")
    plt.close(fig)


def create_report(output):
    _style()
    output = Path(output)
    frame = pd.read_csv(output/"raw.csv")
    kind = json.loads((output/"experiment.json").read_text(encoding="utf-8"))["config"]["kind"]
    folder = output/"figures"
    if kind == "benchmark":
        algorithms = ["baseline","greedy","sa","ga","nsga2"]
        scenarios = sorted(frame.scenario.unique(),key=lambda s:(int(s.split("-")[1]),s.endswith("normal")))
        fig,ax = plt.subplots(figsize=(10,4.7),layout="constrained")
        x = np.arange(len(scenarios))
        for k,algorithm in enumerate(algorithms):
            means,errors = [],[]
            for scene in scenarios:
                values = frame[(frame.scenario==scene)&(frame.algorithm==algorithm)].score
                means.append(values.mean())
                errors.append(values.std(ddof=1) if len(values)>1 else 0)
            ax.bar(x+(k-2)*0.15,means,width=0.14,yerr=errors,capsize=2,label=("NSGA-II" if algorithm=="nsga2" else algorithm.upper()),color=COLORS[algorithm],error_kw=dict(lw=0.8))
        ax.set_xticks(x,[s.replace("synthetic-","").replace("bottleneck","tight") for s in scenarios],rotation=15,ha="right")
        ax.set_ylabel("Normalized scalar objective (lower is better)")
        ax.set_ylim(0,1.18)
        ax.legend(ncol=5,loc="upper center",bbox_to_anchor=(0.5,1.16))
        ax.grid(axis="y",alpha=0.15)
        ax.set_axisbelow(True)
        _save(fig,folder,"algorithm-comparison","Synthetic scenarios. SA/GA/NSGA-II: 10 fixed seeds, 1000 objective evaluations, w=0.5. Bars: mean; error bars: sample SD across seeds. Baseline/greedy are deterministic single runs. Source: ../raw.csv. Runtime measured during parallel runs is not a controlled speed benchmark.")
        fig,ax = plt.subplots(figsize=(7,4.2),layout="constrained")
        for algorithm in ("sa","ga","nsga2"):
            row = frame[(frame.scenario=="synthetic-12-bottleneck")&(frame.algorithm==algorithm)&(frame.seed==0)].iloc[0]
            result = json.loads((output/"runs"/row.run_id/"result.json").read_text(encoding="utf-8"))
            ax.plot([h["evaluation"] for h in result["history"]],[h["best_score"] for h in result["history"]],color=COLORS[algorithm],label=("NSGA-II" if algorithm=="nsga2" else algorithm.upper()),lw=1.8)
        ax.set(xlabel="Objective evaluations",ylabel="Best normalized scalar objective")
        ax.legend(loc="upper center",bbox_to_anchor=(0.5,1.15),ncol=3)
        ax.grid(alpha=0.15)
        _save(fig,folder,"convergence","One explicitly selected seed (0), 12-machine bottleneck scenario, 1000 evaluations. Curves are representative trajectories, not cross-seed averages or uncertainty bands. Source: runs/<run_id>/history.csv; run_id resolved through raw.csv.")
        fig,ax = plt.subplots(figsize=(6.4,4.2),layout="constrained")
        chosen = frame[(frame.scenario=="synthetic-12-bottleneck")&(frame.algorithm=="nsga2")&(frame.seed==0)].iloc[0]
        result = json.loads((output/"runs"/chosen.run_id/"result.json").read_text(encoding="utf-8"))
        front = sorted(result["pareto"],key=lambda e:e["distance"])
        ax.plot([e["distance"] for e in front],[e["pressure"] for e in front],"o--",color=COLORS["nsga2"],lw=1,label="Discovered non-dominated solutions")
        base = result["baseline"]
        ax.scatter([base["distance"]],[base["pressure"]],marker="D",s=40,color=COLORS["baseline"],label="Initial layout")
        ax.set(xlabel="Demand-weighted distance (task m / h)",ylabel="Shared-capacity pressure (dimensionless)")
        ax.legend(loc="upper center",bbox_to_anchor=(0.5,1.20),fontsize=8)
        ax.grid(alpha=0.15)
        _save(fig,folder,"pareto-example","NSGA-II, seed 0, 12-machine synthetic bottleneck scenario. Dotted line is a visual aid only, not interpolation of feasible layouts or a global Pareto proof. Source: selected run result.json.")
        scenario = load_scenario(output/"runs"/chosen.run_id/"scenario.zip")
        draw_layout(scenario,result["baseline"],folder,"layout-before","Initial assignment, alpha=0.")
        draw_layout(scenario,result["best"],folder,"layout-after","NSGA-II scalar representative, seed 0, 1000 evaluations, w=0.5. Not a physical AGV simulation.")
    elif kind == "sensitivity":
        for algorithm in ("ga","nsga2"):
            sample = frame[frame.algorithm==algorithm]
            table = sample.pivot_table(index="population",columns="mutation_rate",values="score",aggfunc="mean")
            fig,ax = plt.subplots(figsize=(5.8,4.0),layout="constrained")
            image = ax.imshow(table.values,cmap="cividis",aspect="auto")
            for i in range(table.shape[0]):
                for j in range(table.shape[1]):
                    ax.text(j,i,f"{table.values[i,j]:.3f}",ha="center",va="center",color="white" if image.norm(table.values[i,j])<0.5 else "#1F3348")
            ax.set_xticks(range(len(table.columns)),[f"{v:g}" for v in table.columns])
            ax.set_yticks(range(len(table.index)),[str(v) for v in table.index])
            ax.set(xlabel="Mutation probability",ylabel="Population size",title=("NSGA-II" if algorithm=="nsga2" else algorithm.upper()))
            fig.colorbar(image,ax=ax,label="Mean scalar objective (5 seeds)",fraction=0.05,pad=0.05)
            _save(fig,folder,f"sensitivity-{algorithm}","12-machine synthetic bottleneck scenario; five seeds per cell, fixed 1000-evaluation budget. Cell shows mean scalar objective; cross-seed SD remains in summary.csv. Heatmap is parameter sensitivity, not statistical significance. Source: ../raw.csv.")
    elif kind == "ablation":
        fig,ax = plt.subplots(figsize=(5.8,4.0),layout="constrained")
        labels = ["Layout only (alpha=0)","Joint layout + routing"]
        values = [frame[frame.fixed_alpha.astype(str)==v].sort_values("seed").score.to_numpy() for v in ("0","joint")]
        box = ax.boxplot(values,patch_artist=True,widths=0.45,tick_labels=labels,showfliers=False)
        for patch,color in zip(box["boxes"],["#AAB6C3","#5EAAA1"]):
            patch.set_facecolor(color)
        for a,b in zip(*values):
            ax.plot([1,2],[a,b],color="#8DA1B5",alpha=0.35,lw=0.7)
            ax.scatter([1,2],[a,b],s=16,color=["#617F9D","#087F8C"],zorder=3)
        ax.set_ylabel("Normalized scalar objective (lower is better)")
        ax.grid(axis="y",alpha=0.15)
        _save(fig,folder,"routing-ablation","Paired seeds 0-9, 12-machine synthetic bottleneck scenario, NSGA-II, 1000 evaluations each. Boxes: median, quartiles, 1.5 IQR whiskers; lines connect same seeds. No significance test claimed. Source: ../raw.csv.")
    return folder


def draw_layout(scenario,evaluation,folder,name,caption):
    _style()
    fig,ax = plt.subplots(figsize=(7,5),layout="constrained")
    nodes = {n.id:n for n in scenario.nodes}
    lines = [[(nodes[e.source].x,nodes[e.source].y),(nodes[e.target].x,nodes[e.target].y)] for e in scenario.edges]
    utilization = np.array(evaluation["edge_loads"])/np.array([e.capacity for e in scenario.edges])
    # Same fixed norm for before and after, so color always means the same quantity.
    collection = LineCollection(lines,array=utilization,cmap="cividis",norm=plt.Normalize(0,2),linewidths=2.4)
    ax.add_collection(collection)
    for s,m in zip(scenario.slots,evaluation["genome"]["order"]):
        ax.add_patch(Rectangle((s.x,s.y),s.width,s.height,facecolor="#E8F0F3",edgecolor="#A8BBC6",lw=0.8))
        ax.text(s.x+s.width/2,s.y+s.height/2,scenario.machines[m].id,ha="center",va="center",fontsize=8)
    ax.set(xlim=(-1,scenario.width+1),ylim=(-1,scenario.height+1),xlabel="x (m)",ylabel="y (m)")
    ax.set_aspect("equal")
    fig.colorbar(collection,ax=ax,label="Shared-capacity utilization (values >2 saturated)",fraction=0.04,pad=0.03)
    _save(fig,folder,name,caption+" Colors use the same 0-2 scale; utilization is a steady-flow proxy. Source: scenario.zip and result.json in the seed-0 12-machine bottleneck run.")
