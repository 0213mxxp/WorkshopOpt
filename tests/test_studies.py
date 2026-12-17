import json
import pytest
from workshop_opt.domain import ValidationError
from workshop_opt.robustness import run_robustness,verify_robustness
from workshop_opt.planning_experiments import run_tradeoff,verify_tradeoff


def test_small_robustness_roundtrip_and_paired_export(tmp_path):
    config=dict(generation_seeds=[101],development_seeds=[42],sizes=[6],solver_seeds=[7],budget=5,samples=2,fraction=.2,shock_seed=73)
    report=run_robustness(config,tmp_path/'robustness',workers=1)
    assert report['nominal_runs']==10 and report['perturbation_evaluations']==20
    rows=json.loads((tmp_path/'robustness/perturbations.json').read_text(encoding='utf-8'))
    hashes={}
    for row in rows:
        key=(row['generation_seed'],row['size'],row['bottleneck'],row['sample'])
        hashes.setdefault(key,set()).add(row['perturbed_input_sha256'])
    assert all(len(values)==1 for values in hashes.values())
    assert verify_robustness(tmp_path/'robustness')['valid']
    extra=tmp_path/'robustness/instances/999'
    extra.mkdir()
    with pytest.raises(ValidationError):
        verify_robustness(tmp_path/'robustness')
    extra.rmdir()
    declared=tmp_path/'robustness/config-101.json'
    original=declared.read_bytes()
    declared.write_text('{}',encoding='utf-8')
    with pytest.raises(ValidationError):
        verify_robustness(tmp_path/'robustness')
    declared.write_bytes(original)
    table=tmp_path/'robustness/summary.csv'
    table.write_bytes(table.read_bytes()+b'bad')
    with pytest.raises(ValidationError):
        verify_robustness(tmp_path/'robustness')


def test_small_relocation_study_roundtrip_and_declared_config(tmp_path):
    config=dict(size=6,bottleneck=True,generation_seed=42,algorithm='nsga2',budget=8,solver_seeds=[7],limits=[0,2,None],changes={'locked_machines':['M01']})
    report=run_tradeoff(config,tmp_path/'relocation')
    assert report['plans']==3 and report['all_histories_constrained']
    assert verify_tradeoff(tmp_path/'relocation')['valid']
    folder=tmp_path/'relocation/plans/moves-2-seed-7'
    changes=json.loads((folder/'changes.json').read_text(encoding='utf-8'))
    changes['locked_machines']=[]
    (folder/'changes.json').write_text(json.dumps(changes),encoding='utf-8')
    with pytest.raises(ValidationError):
        verify_tradeoff(tmp_path/'relocation')
