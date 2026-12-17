"""Compare saved six-machine searches against the finite exact reference."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from workshop_opt.evaluation import Evaluator
from workshop_opt.io import load_scenario
from workshop_opt.plots import _style, _save, COLORS

ROOT = Path(__file__).resolve().parents[1]


def main():
    _style()
    raw = pd.read_csv(ROOT/"outputs/benchmark/raw.csv")
    rows = []
    for name in ("synthetic-6-normal","synthetic-6-bottleneck"):
        reference = json.loads((ROOT/"outputs/exact"/(name+".json")).read_text(encoding="utf-8"))
        scenario = load_scenario(ROOT/"data/scenarios"/(name+".zip"))
        base = Evaluator(scenario).evaluate(scenario.initial_genome())
        optimum = min(0.5*p["distance"]/base.distance+0.5*p["pressure"]/base.pressure for p in reference)
        for _,run in raw[raw.scenario==name].iterrows():
            rows.append(dict(scenario=name,algorithm=run.algorithm,seed=int(run.seed),score=run.score,exact_score=optimum,relative_gap_pct=max(0.0,(run.score/optimum-1)*100)))
        if name.endswith("bottleneck"):
            fig,ax = plt.subplots(figsize=(6.4,4.2),layout="constrained")
            points = sorted(reference,key=lambda p:p["distance"])
            ax.plot([p["distance"] for p in points],[p["pressure"] for p in points],"o--",color="#314C65",lw=1,label="Exact finite-model reference",markersize=6)
            chosen = raw[(raw.scenario==name)&(raw.algorithm=="nsga2")&(raw.seed==0)].iloc[0]
            result = json.loads((ROOT/"outputs/benchmark/runs"/chosen.run_id/"result.json").read_text(encoding="utf-8"))
            ax.scatter([p["distance"] for p in result["pareto"]],[p["pressure"] for p in result["pareto"]],marker="x",s=65,color=COLORS["nsga2"],label="NSGA-II, seed 0")
            ax.set(xlabel="Demand-weighted distance (task m / h)",ylabel="Shared-capacity pressure (dimensionless)")
            ax.legend(loc="upper center",bbox_to_anchor=(0.5,1.19),fontsize=8)
            ax.grid(alpha=0.15)
            _save(fig,ROOT/"outputs/exact/figures","exact-reference","Six-machine synthetic bottleneck. Exact finite-model reference enumerates 720 permutations and five alpha settings under the fixed deterministic inner routing rule (3600 decisions). It is not a global optimum over continuous layouts or arbitrary paths. NSGA-II points: seed 0, 1000 evaluations. Source: ../synthetic-6-bottleneck.json and ../../benchmark/runs selected through raw.csv.")
    pd.DataFrame(rows).to_csv(ROOT/"outputs/exact/optimality-gaps.csv",index=False,encoding="utf-8-sig")
    print("Exact-reference comparison and per-run scalar gaps saved.")


if __name__ == "__main__":
    main()
