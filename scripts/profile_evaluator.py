"""Measure evaluation-cache allocation in isolated worker processes."""
import argparse
from dataclasses import replace
from itertools import permutations,islice
import hashlib,json,subprocess,sys,time,tracemalloc
from pathlib import Path
from workshop_opt.domain import Flow,Genome,ValidationError
from workshop_opt.evaluation import Evaluator
from workshop_opt.io import canonical_json
from workshop_opt.scenarios import generate_scenario
from workshop_opt.artifacts import engine_hash,software_versions
from workshop_opt.io import scenario_hash


def worker(size,count):
    s=generate_scenario(6,True)
    s=replace(s,flows=tuple(Flow(a.id,b.id,5.0+i+j) for i,a in enumerate(s.machines) for j,b in enumerate(s.machines) if a.id!=b.id))
    tracemalloc.start()
    started=time.perf_counter()
    evaluator=Evaluator(s,cache_size=size)
    digest=hashlib.sha256()
    total=[0.0,0.0]
    for order,k in islice(((order,k) for order in permutations(range(6)) for k in range(5)),count):
        value=evaluator.evaluate(Genome(order,k))
        digest.update(canonical_json(value.as_dict()).encode("utf-8"))
        total[0]+=value.distance
        total[1]+=value.pressure
    current,peak=tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return dict(evaluations=count,cache_size=size,cache_entries=len(evaluator.cache),current_bytes=current,peak_bytes=peak,elapsed_s=time.perf_counter()-started,checksum=total,full_evaluation_sha256=digest.hexdigest())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluations",type=int,default=600)
    parser.add_argument("--out",type=Path,default=Path("outputs/performance/cache-profile.json"))
    parser.add_argument("--worker",choices=["uncapped","bounded","disabled"])
    args=parser.parse_args()
    if not 1<=args.evaluations<=3600:
        parser.error("evaluations must be 1..3600")
    if args.worker:
        print(json.dumps(worker({"uncapped":None,"bounded":256,"disabled":0}[args.worker],args.evaluations)))
        return
    records={}
    for mode in ("uncapped","bounded","disabled"):
        output=subprocess.check_output([sys.executable,str(Path(__file__).resolve()),"--worker",mode,"--evaluations",str(args.evaluations)],text=True,encoding="utf-8")
        records[mode]=json.loads(output)
    if len({v["full_evaluation_sha256"] for v in records.values()})!=1:
        raise RuntimeError("Cache policy changed an evaluation")
    report=dict(engine_sha256=engine_hash(),software=software_versions(),scenario="synthetic dense six-machine, 30 directed demands",measurement="tracemalloc Python allocations in separate processes; not process RSS",timing_note="Single-run elapsed times are descriptive, not a controlled algorithm speed ranking.",records=records,all_evaluations_identical=True)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
