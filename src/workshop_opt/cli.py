import argparse
import json
from pathlib import Path
import sys
from .algorithms import optimize, enumerate_reference
from .artifacts import save_run, verify_run
from .domain import ValidationError,Genome
from .evaluation import Evaluator
from .analysis import SolutionAnalysis
from .analysis_artifacts import save_analysis,verify_analysis
from .experiments import run_matrix, summarize
from .io import load_scenario, scenario_zip
from .scenarios import generate_scenario
from .run_archive import restore_run_archive
from .planning import prepare_plan
from .planning_search import optimize_plan
from .planning_artifacts import save_plan,verify_plan


def main(argv=None):
    parser = argparse.ArgumentParser(description="WorkshopOpt — synthetic layout and logistics optimization")
    sub = parser.add_subparsers(dest="command",required=True)
    gen = sub.add_parser("generate",help="generate six labelled synthetic inputs")
    gen.add_argument("--out",default="data/scenarios")
    gen.add_argument("--seed",type=int,default=42)
    run = sub.add_parser("run",help="optimize one input and export a verifiable run")
    run.add_argument("--input",required=True)
    run.add_argument("--out",required=True)
    run.add_argument("--algorithm",choices=["baseline","greedy","sa","ga","nsga2"],default="nsga2")
    run.add_argument("--seed",type=int,default=42)
    run.add_argument("--budget",type=int,default=1000)
    run.add_argument("--population",type=int,default=40)
    run.add_argument("--weight",type=float,default=0.5)
    run.add_argument("--mutation-rate",type=float,default=0.15)
    batch = sub.add_parser("experiment",help="run/resume an experiment matrix")
    batch.add_argument("--config",required=True)
    batch.add_argument("--out",required=True)
    batch.add_argument("--workers",type=int,default=4)
    verify = sub.add_parser("verify",help="recompute objectives, paths and checksums")
    verify.add_argument("folder")
    restore = sub.add_parser("restore",help="safely restore complete experiment runs from runs.zip")
    restore.add_argument("folder")
    exact = sub.add_parser("exact",help="enumerate <=7 machines and all five routing parameters")
    exact.add_argument("--input",required=True)
    exact.add_argument("--out",required=True)
    verify_prediction=sub.add_parser("verify-analysis",help="recompute fixed-route analysis and derived tables")
    verify_prediction.add_argument("folder")
    analyze=sub.add_parser("analyze",help="diagnose physical bottlenecks and project fixed-route scaling")
    analyze.add_argument("folder")
    analyze.add_argument("--out",required=True)
    analyze.add_argument("--solution",default="best",help="best, baseline, or pareto:1 (one-based)")
    analyze.add_argument("--demand-factor",type=float,default=1.0)
    analyze.add_argument("--capacity-factor",type=float,default=1.0)
    analyze.add_argument("--target-utilization",type=float,default=1.0)
    report = sub.add_parser("report",help="rebuild summary and static figures")
    report.add_argument("folder")
    plan=sub.add_parser("plan",help="edit a scenario and optimize with hard relocation limits")
    plan.add_argument("--input",required=True)
    plan.add_argument("--changes",required=True)
    plan.add_argument("--out",required=True)
    plan.add_argument("--algorithm",choices=["baseline","greedy","sa","ga","nsga2"],default="nsga2")
    plan.add_argument("--budget",type=int,default=500)
    plan.add_argument("--seed",type=int,default=42)
    plan.add_argument("--population",type=int,default=40)
    check_plan=sub.add_parser("verify-plan",help="rebuild changes and verify every constrained history entry")
    check_plan.add_argument("folder")
    for name in ("robustness","tradeoff"):
        study=sub.add_parser(name,help="run a verifiable synthetic study")
        study.add_argument("--config",required=True)
        study.add_argument("--out",required=True)
        if name=="robustness":
            study.add_argument("--workers",type=int,default=4)
        check=sub.add_parser("verify-"+name,help="recompute study membership and tables")
        check.add_argument("folder")
    route = sub.add_parser("reroute", help="repair overloaded routes without moving devices")
    source = route.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", help="scenario ZIP; use its initial layout")
    source.add_argument("--run", help="verified ordinary or planning run folder")
    route.add_argument("--solution", choices=["best", "baseline"], default="best")
    route.add_argument("--budget", type=int, default=100)
    route.add_argument("--out", required=True, help="new reroute ZIP path")
    check_route = sub.add_parser("verify-reroute", help="verify and replay a reroute ZIP")
    check_route.add_argument("archive")
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            target = Path(args.out)
            target.mkdir(parents=True,exist_ok=True)
            for n in (6,12,20):
                for bottleneck in (False,True):
                    s = generate_scenario(n,bottleneck,args.seed)
                    (target/(s.id+".zip")).write_bytes(scenario_zip(s))
            print("Generated six synthetic scenarios.")
        elif args.command == "run":
            s = load_scenario(args.input)
            r = optimize(s,args.algorithm,seed=args.seed,budget=args.budget,population=args.population,weight=args.weight,mutation_rate=args.mutation_rate)
            save_run(s,r,args.out)
            print(json.dumps(dict(distance=r.best.distance,pressure=r.best.pressure,score=r.best_score,evaluations=r.evaluations,pareto=len(r.pareto)),ensure_ascii=False,indent=2))
        elif args.command == "verify":
            print(json.dumps(verify_run(args.folder),ensure_ascii=False,indent=2))
        elif args.command == "experiment":
            if not 1<=args.workers<=16:
                raise ValidationError("workers 必须为 1～16")
            run_matrix(args.config,args.out,args.workers)
        elif args.command == "restore":
            print(json.dumps(restore_run_archive(args.folder),ensure_ascii=False,indent=2))
        elif args.command == "exact":
            values = enumerate_reference(load_scenario(args.input))
            target = Path(args.out)
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps([e.as_dict() for e in values],ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
            print(f"Saved {len(values)} exact Pareto objective vectors.")
        elif args.command == "verify-analysis":
            print(json.dumps(verify_analysis(args.folder),ensure_ascii=False,indent=2))
        elif args.command == "analyze":
            folder=Path(args.folder)
            verify_run(folder)
            s=load_scenario(folder/"scenario.zip")
            result=json.loads((folder/"result.json").read_text(encoding="utf-8"))
            if args.solution in ("best","baseline"):
                value=result[args.solution]
            elif args.solution.startswith("pareto:") and args.solution[7:].isdigit() and 1<=int(args.solution[7:])<=len(result["pareto"]):
                value=result["pareto"][int(args.solution[7:])-1]
            else:
                raise ValidationError("方案应为 best、baseline 或有效的 pareto:序号")
            ev=Evaluator(s).evaluate(Genome(tuple(value["genome"]["order"]),value["genome"]["alpha_index"]))
            metadata=json.loads((folder/"metadata.json").read_text(encoding="utf-8"))
            source={key:metadata[key] for key in ("algorithm","seed","budget","config","engine_sha256")}
            save_analysis(SolutionAnalysis(s,ev),args.out,demand_factor=args.demand_factor,capacity_factor=args.capacity_factor,target_utilization=args.target_utilization,source_run=source)
            print(f"Saved fixed-route diagnostics to {args.out}; no new optimization was performed.")
        elif args.command == "plan":
            from .artifacts import _load_json
            problem=prepare_plan(load_scenario(args.input),_load_json(Path(args.changes),4*1024**2))
            result=optimize_plan(problem,args.algorithm,seed=args.seed,budget=args.budget,population=args.population)
            save_plan(problem,result,args.out)
            print(json.dumps(verify_plan(args.out),ensure_ascii=False,indent=2))
        elif args.command == "verify-plan":
            print(json.dumps(verify_plan(args.folder),ensure_ascii=False,indent=2))
        elif args.command in ("robustness","tradeoff"):
            from .artifacts import _load_json
            config=_load_json(Path(args.config),128*1024)
            if args.command=="robustness":
                from .robustness import run_robustness
                proof=run_robustness(config,args.out,args.workers)
            else:
                from .planning_experiments import run_tradeoff
                proof=run_tradeoff(config,args.out)
            print(json.dumps(proof,ensure_ascii=False,indent=2))
        elif args.command=="verify-robustness":
            from .robustness import verify_robustness
            print(json.dumps(verify_robustness(args.folder),ensure_ascii=False,indent=2))
        elif args.command=="verify-tradeoff":
            from .planning_experiments import verify_tradeoff
            print(json.dumps(verify_tradeoff(args.folder),ensure_ascii=False,indent=2))
        elif args.command == "reroute":
            from .artifacts import _load_json
            from .reroute_artifacts import reroute_zip, verify_reroute
            from .result_validation import read_genome
            if args.input:
                scenario = load_scenario(args.input)
                genome = scenario.initial_genome()
            else:
                folder = Path(args.run)
                if (folder / "planning.json").exists():
                    verify_plan(folder)
                else:
                    verify_run(folder)
                scenario = load_scenario(folder / "scenario.zip")
                genome = read_genome(_load_json(folder / "result.json")[args.solution]["genome"], scenario)
            raw = reroute_zip(scenario, genome, budget=args.budget)
            proof = verify_reroute(raw)
            target = Path(args.out)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(raw)
            print(json.dumps(proof, ensure_ascii=False, indent=2))
        elif args.command == "verify-reroute":
            from .reroute_artifacts import verify_reroute
            print(json.dumps(verify_reroute(args.archive), ensure_ascii=False, indent=2))
        elif args.command == "report":
            from .plots import create_report
            summarize(args.folder)
            create_report(args.folder)
    except (ValidationError,OSError,json.JSONDecodeError,UnicodeError) as exc:
        print(f"Error: {exc}",file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
