import io
import json
import zipfile

import pytest

from test_reroute import detour
from workshop_opt.domain import ValidationError
from workshop_opt.reroute_artifacts import reroute_zip, verify_reroute


def bundle():
    s = detour()
    return reroute_zip(s, s.initial_genome(), budget=12)


def test_replay_bundle():
    verified = verify_reroute(bundle())
    assert verified['status'] == 'capacity_met'
    assert verified['changed_routes'] == 1
    assert verified['engine_matches'] and verified['reroute_source_matches']


@pytest.mark.parametrize('name', ['channels.csv', 'comparison.csv', 'result.json', 'scenario.zip', 'reroute.json'])
def test_corrupt_exports_rejected(name):
    target = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(bundle())) as source, zipfile.ZipFile(target, 'w') as dest:
        for key in source.namelist():
            dest.writestr(key, b'{}' if key == name else source.read(key))
    with pytest.raises(ValidationError):
        verify_reroute(target.getvalue())


def test_replay_rejects_forgery_even_with_updated_hash():
    import hashlib
    target = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(bundle())) as z:
        files = {name: z.read(name) for name in z.namelist()}
    result = json.loads(files['result.json'])
    result['best']['max_utilization'] = 0
    files['result.json'] = json.dumps(result).encode()
    manifest = json.loads(files['reroute.json'])
    manifest['file_sha256']['result.json'] = hashlib.sha256(files['result.json']).hexdigest()
    files['reroute.json'] = json.dumps(manifest).encode()
    with zipfile.ZipFile(target, 'w') as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    with pytest.raises(ValidationError, match='重放'):
        verify_reroute(target.getvalue())
