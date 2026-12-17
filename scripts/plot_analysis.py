"""Export sourced bottleneck comparisons and fixed-route pressure-grid figures."""
import argparse,json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd
from workshop_opt.analysis import SolutionAnalysis
from workshop_opt.analysis_artifacts import verify_analysis,pressure_grid
from workshop_opt.domain import Genome
from workshop_opt.evaluation import Evaluator
from workshop_opt.io import load_scenario
from workshop_opt.plots import _style,_save


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    args=parser.parse_args()
    folder=args.folder
    verify_analysis(folder)
    report=json.loads((folder/"analysis.json").read_text(encoding="utf-8"))
    scenario=load_scenario(folder/"scenario.zip")
    genome=report["selected_evaluation"]["genome"]
    evaluator=Evaluator(scenario)
    selected=SolutionAnalysis(scenario,evaluator.evaluate(Genome(tuple(genome["order"]),genome["alpha_index"])))
    baseline=SolutionAnalysis(scenario,evaluator.evaluate(scenario.initial_genome()))
    before={row.edge_id:row for row in baseline.channels}
    after={row.edge_id:row for row in selected.channels}
    ids=sorted(before,key=lambda key:(-max(before[key].utilization,after[key].utilization),key))[:8]
    data=pd.DataFrame([dict(edge_id=key,initial_utilization=before[key].utilization,selected_utilization=after[key].utilization,capacity=before[key].capacity,initial_load=before[key].load,selected_load=after[key].load) for key in ids],columns=["edge_id","initial_utilization","selected_utilization","capacity","initial_load","selected_load"])
    data.to_csv(folder/"bottleneck-comparison.csv",index=False,encoding="utf-8-sig")
    _style()
    figures=folder/"figures"
    fig,ax=plt.subplots(figsize=(7.4,4.8),layout="constrained")
    y=np.arange(len(ids))
    ax.barh(y-0.17,data.initial_utilization,height=0.3,color="#A8B8C9",label="Initial layout")
    ax.barh(y+0.17,data.selected_utilization,height=0.3,color="#087F8C",label="Selected layout")
    ax.axvline(1,color="#A97643",lw=1,linestyle="--",label="Capacity threshold")
    if not ids:
        ax.text(0.5,0.5,"No physical channels in this scenario",ha="center",va="center",transform=ax.transAxes)
    ax.set_yticks(y,ids)
    ax.invert_yaxis()
    ax.set_xlabel("Shared physical-edge utilization")
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.legend(loc="upper center",bbox_to_anchor=(0.5,1.18),ncol=3,fontsize=8)
    ax.grid(axis="x",alpha=0.15)
    ax.set_axisbelow(True)
    _save(fig,figures,"bottleneck-comparison","Synthetic deterministic example. Top eight edges by maximum utilization across initial and selected layouts. Both use identical physical capacities and original demand; scaling is not applied in this panel. One solution, no error bars. Source: ../bottleneck-comparison.csv, ../scenario.zip and ../analysis.json. Capacity pressure is not queue waiting time.")
    projection=report["projection"]
    demands=report["sweep_axes"]["demand_factors"]
    capacities=report["sweep_axes"]["capacity_factors"]
    grid=pressure_grid(selected,demands,capacities,projection["target_utilization"])
    values={(row["demand_factor"],row["capacity_factor"]):row["max_utilization"] for row in grid}
    matrix=np.array([[values[(d,c)] if values[(d,c)] is not None else np.nan for d in demands] for c in capacities])
    fig,ax=plt.subplots(figsize=(7.4,4.8),layout="constrained")
    image=ax.imshow(matrix,cmap="cividis",aspect="auto",vmin=0,vmax=max(1.0,float(np.nanmax(matrix))))
    for i in range(len(capacities)):
        for j in range(len(demands)):
            ax.text(j,i,f"{matrix[i,j]:.0%}" if np.isfinite(matrix[i,j]) else "n/a",ha="center",va="center",fontsize=8,color="white" if np.isfinite(matrix[i,j]) and image.norm(matrix[i,j])<0.5 else "#172E46")
    ax.set_xticks(range(len(demands)),[f"{v:g}" for v in demands])
    ax.set_yticks(range(len(capacities)),[f"{v:g}" for v in capacities])
    ax.set(xlabel="Uniform demand multiplier",ylabel="Uniform capacity multiplier")
    i,j=capacities.index(projection["capacity_factor"]),demands.index(projection["demand_factor"])
    ax.add_patch(Rectangle((j-0.45,i-0.45),0.9,0.9,fill=False,edgecolor="#172E46",lw=1.6))
    colorbar=fig.colorbar(image,ax=ax,label="Maximum edge utilization",fraction=0.045,pad=0.03)
    colorbar.ax.yaxis.set_major_formatter(PercentFormatter(1))
    _save(fig,figures,"fixed-route-pressure","Same selected layout and OD paths in every cell; no new optimization or rerouting. Values are analytic steady-flow utilization under uniform demand/capacity scaling. Outlined cell is the exported parameter combination. The discrete grid does not imply interpolated feasible layouts. Source: ../pressure-sweep.csv and ../analysis.json.")
    print(f"Saved sourced analysis figures to {figures}")


if __name__=="__main__":
    main()
