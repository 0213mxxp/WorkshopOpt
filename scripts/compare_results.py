"""Compare complete numerical run records across engine implementations."""
import argparse,json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before",type=Path)
    parser.add_argument("after",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    total,history=0,0
    failures=[]
    versions_before,versions_after=set(),set()
    for kind in ("benchmark","sensitivity","ablation"):
        old={p.name:p for p in (args.before/kind/"runs").iterdir() if p.is_dir()}
        new={p.name:p for p in (args.after/kind/"runs").iterdir() if p.is_dir()}
        if set(old)!=set(new):
            failures.append(dict(scope=kind,reason="run membership differs"))
            continue
        for key in sorted(old):
            left,right=read(old[key]/"result.json"),read(new[key]/"result.json")
            old_meta,new_meta=read(old[key]/"metadata.json"),read(new[key]/"metadata.json")
            versions_before.add(old_meta["software"]["workshop-opt"])
            versions_after.add(new_meta["software"]["workshop-opt"])
            if old_meta["input_sha256"]!=new_meta["input_sha256"]:
                failures.append(dict(scope=kind,run=key,reason="input differs"))
            left.pop("elapsed_s",None)
            right.pop("elapsed_s",None)
            if left!=right:
                failures.append(dict(scope=kind,run=key,fields=[name for name in set(left)|set(right) if left.get(name)!=right.get(name)]))
            total+=1
            history+=right["evaluations"]
    left,right=read(args.before/"demo/result.json"),read(args.after/"demo/result.json")
    left.pop("elapsed_s",None)
    right.pop("elapsed_s",None)
    if left!=right:
        failures.append(dict(scope="demo",reason="numerical result differs"))
    total+=1
    history+=right["evaluations"]
    exact=True
    for name in ("synthetic-6-normal.json","synthetic-6-bottleneck.json"):
        if read(args.before/"exact"/name)!=read(args.after/"exact"/name):
            exact=False
            failures.append(dict(scope="exact",file=name))
    report=dict(before_versions=sorted(versions_before),after_versions=sorted(versions_after),runs_compared=total,history_records_compared=history,ignored_fields=["elapsed_s"],exact_references_identical=exact,failures=failures,all_numerical_results_identical=not failures)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if failures:
        raise SystemExit(2)


if __name__=="__main__":
    main()
