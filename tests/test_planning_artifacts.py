import hashlib,json,zipfile,io
import pytest
from workshop_opt.domain import ValidationError
from workshop_opt.scenarios import generate_scenario
from workshop_opt.planning import prepare_plan
from workshop_opt.planning_search import optimize_plan
from workshop_opt.planning_artifacts import save_plan,verify_plan,planning_zip


def example():
    source=generate_scenario(6)
    problem=prepare_plan(source,{'max_moves':2,'locked_machines':['M01']})
    return problem,optimize_plan(problem,'nsga2',seed=7,budget=30,population=6)


def test_plan_bundle_rebuild_and_full_history_verification(tmp_path):
    problem,result=example()
    save_plan(problem,result,tmp_path/'plan')
    report=verify_plan(tmp_path/'plan')
    assert report['valid'] and report['engine_matches'] and report['planning_source_matches']
    assert report['history_recomputed']==30
    assert report['moved_machines']<=2
    with zipfile.ZipFile(io.BytesIO(planning_zip(problem,result))) as z:
        assert {'planning.json','source.zip','changes.json','comparison.csv','moves.csv','scenario.zip','result.json'}<=set(z.namelist())
    with pytest.raises(ValidationError):
        save_plan(problem,result,tmp_path/'plan')


@pytest.mark.parametrize('file',['moves.csv','comparison.csv','changes.json','source.zip'])
def test_plan_tampering_is_rejected(tmp_path,file):
    problem,result=example()
    save_plan(problem,result,tmp_path/'plan')
    target=tmp_path/'plan'/file
    target.write_bytes(target.read_bytes()+b'bad')
    with pytest.raises(ValidationError):
        verify_plan(tmp_path/'plan')


def test_rehashed_but_wrong_derived_comparison_is_rejected(tmp_path):
    problem,result=example()
    folder=tmp_path/'plan'
    save_plan(problem,result,folder)
    target=folder/'comparison.csv'
    target.write_bytes(target.read_bytes().replace(b'reference_before',b'forged_before'))
    manifest=json.loads((folder/'planning.json').read_text(encoding='utf-8'))
    manifest['file_sha256']['comparison.csv']=hashlib.sha256(target.read_bytes()).hexdigest()
    (folder/'planning.json').write_text(json.dumps(manifest),encoding='utf-8')
    with pytest.raises(ValidationError,match='比较'):
        verify_plan(folder)


def test_rehashed_relaxed_constraints_cannot_masquerade_as_original_request(tmp_path):
    problem,result=example()
    folder=tmp_path/'plan'
    save_plan(problem,result,folder)
    target=folder/'changes.json'
    request=json.loads(target.read_text(encoding='utf-8'))
    request['max_moves']=0
    target.write_text(json.dumps(request),encoding='utf-8')
    manifest=json.loads((folder/'planning.json').read_text(encoding='utf-8'))
    manifest['file_sha256']['changes.json']=hashlib.sha256(target.read_bytes()).hexdigest()
    (folder/'planning.json').write_text(json.dumps(manifest),encoding='utf-8')
    with pytest.raises(ValidationError):
        verify_plan(folder)


def test_valid_dense_request_with_long_ids_roundtrips(tmp_path):
    from workshop_opt.io import from_dict
    data=generate_scenario(20).as_dict()
    mapping={m['id']:m['id']+'设'*90 for m in data['machines']}
    for machine in data['machines']:
        machine['id']=mapping[machine['id']]
    for flow in data['flows']:
        flow['source'],flow['target']=mapping[flow['source']],mapping[flow['target']]
    data['initial_assignment']=[mapping[m] for m in data['initial_assignment']]
    source=from_dict(data)
    changes={'flows':[dict(source=a.id,target=b.id,demand=1) for a in source.machines for b in source.machines if a.id!=b.id],'max_moves':0}
    problem=prepare_plan(source,changes)
    result=optimize_plan(problem,'baseline',budget=1)
    folder=tmp_path/'dense'
    save_plan(problem,result,folder)
    assert (folder/'planning.json').stat().st_size>128*1024
    assert verify_plan(folder)['valid']
