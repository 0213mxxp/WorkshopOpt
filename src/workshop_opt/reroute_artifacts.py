"""Bounded fixed-layout reroute exports and independent deterministic replay."""
from dataclasses import asdict
import hashlib
import io
import json
from pathlib import Path
import zipfile

from .artifacts import _csv, _json, engine_hash, software_versions
from .domain import Genome, ValidationError
from .io import load_scenario, scenario_hash, scenario_zip
from .result_validation import read_genome
from .reroute import reroute
from .zip_utils import read_member

MEMBERS = {'scenario.zip', 'result.json', 'comparison.csv', 'channels.csv'}
LIMIT = 16 * 1024**2
METRICS = ('distance', 'pressure', 'max_utilization', 'overloaded_edges', 'excess_tasks')


def reroute_hash():
    digest = hashlib.sha256()
    for file in (Path(__file__).with_name('capacity_bounds.py'), Path(__file__).with_name('reroute.py'), Path(__file__)):
        digest.update(file.name.encode())
        digest.update(file.read_bytes().replace(b'\r\n', b'\n'))
    return digest.hexdigest()


def metric_row(label, evaluation):
    return {'strategy': label, **{key: getattr(evaluation, key) for key in METRICS}}


def _derived(scenario, result, *, legacy=False):
    data = asdict(result)
    if legacy:
        data.pop('bound')
    else:
        data['feasibility'] = result.feasibility
    channels = [dict(edge_id=edge.id, capacity=float(edge.capacity), before=before, after=after,
                     before_utilization=before / edge.capacity, after_utilization=after / edge.capacity)
                for edge, before, after in zip(scenario.edges, result.baseline.edge_loads, result.best.edge_loads)]
    return {
        'result.json': _json(data),
        'comparison.csv': _csv([metric_row('baseline', result.baseline), metric_row('rerouted', result.best)],
                               ['strategy', *METRICS]),
        'channels.csv': _csv(channels, ['edge_id', 'capacity', 'before', 'after', 'before_utilization', 'after_utilization']),
    }


def reroute_zip(scenario, genome, *, budget=100):
    return _bundle(scenario, reroute(scenario, genome, budget=budget))


def _bundle(scenario, result):
    files = {'scenario.zip': scenario_zip(scenario), **_derived(scenario, result)}
    if sum(map(len, files.values())) > LIMIT - 65536:
        raise ValidationError('重路由导出超过大小限制')
    files['reroute.json'] = _json(dict(
        schema_version='1.1', mode='fixed_assignment_unsplittable_rerouting',
        input_sha256=scenario_hash(scenario), engine_sha256=engine_hash(),
        reroute_sha256=reroute_hash(), software=software_versions(),
        genome=asdict(result.baseline.genome), budget=result.budget,
        file_sha256={name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()},
    ))
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
    return output.getvalue()


def verify_reroute(source):
    """Verify integrity and replay paths/metrics; not a signature or proof of optimality."""
    try:
        if isinstance(source, (str, Path)):
            path = Path(source)
            if path.stat().st_size > LIMIT:
                raise ValidationError('重路由包超过大小限制')
            with path.open('rb') as stream:
                raw = stream.read(LIMIT + 1)
        else:
            raw = source
        if len(raw) > LIMIT:
            raise ValidationError('重路由包超过大小限制')
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = archive.namelist()
            if set(names) != MEMBERS | {'reroute.json'} or len(names) != len(MEMBERS) + 1:
                raise ValidationError('重路由文件清单不一致')
            if sum(item.file_size for item in archive.infolist()) > LIMIT + 65536:
                raise ValidationError('重路由解压内容超过限制')
            manifest = json.loads(read_member(archive, 'reroute.json', 65536))
            files = {name: read_member(archive, name, LIMIT) for name in MEMBERS}
        if manifest['schema_version'] not in ('1.0', '1.1') or manifest['mode'] != 'fixed_assignment_unsplittable_rerouting':
            raise ValidationError('重路由格式不受支持')
        if manifest['file_sha256'] != {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}:
            raise ValidationError('重路由文件哈希不一致')
        scenario = load_scenario(files['scenario.zip'])
        if manifest['input_sha256'] != scenario_hash(scenario):
            raise ValidationError('重路由输入身份不一致')
        genome = read_genome(manifest['genome'], scenario)
        replay = reroute(scenario, genome, budget=manifest['budget'])
        expected_files = _derived(scenario, replay, legacy=manifest['schema_version'] == '1.0')
        if any(files[name] != expected for name, expected in expected_files.items()):
            raise ValidationError('重路由结果或派生表与重放不一致')
        return dict(valid=True, status=replay.status, attempts=replay.attempts,
                    changed_routes=len(replay.changed_routes), feasibility=replay.feasibility,
                    peak_floor=replay.bound.peak_floor, excess_floor=replay.bound.excess_floor,
                    engine_matches=manifest['engine_sha256'] == engine_hash(),
                    reroute_source_matches=manifest['reroute_sha256'] == reroute_hash())
    except (OSError, TypeError, ValueError, KeyError, RecursionError, zipfile.BadZipFile) as exc:
        if isinstance(exc, ValidationError):
            raise
        raise ValidationError(f'重路由包校验失败：{exc}') from exc
