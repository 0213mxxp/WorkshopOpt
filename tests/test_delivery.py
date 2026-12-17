"""Regression coverage for the delivered ZIP and re-packaging workflow."""
import importlib.util
import io
import json
from pathlib import Path
import zipfile
import pytest
from workshop_opt.algorithms import optimize
from workshop_opt.artifacts import save_run,verify_run
from workshop_opt.domain import ValidationError
from workshop_opt.scenarios import generate_scenario

SCRIPT = Path(__file__).resolve().parents[1]/"scripts/package_project.py"


def archived_experiment(root):
    # A real exported run, not a mocked checksum manifest.
    source = root/"source-run"
    scenario = generate_scenario(6)
    save_run(scenario,optimize(scenario,"sa",budget=5),source)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream,"w",zipfile.ZIP_DEFLATED) as z:
        for file in source.iterdir():
            z.writestr("runs/run-one/"+file.name,file.read_bytes())
    return stream.getvalue()


def test_repack_preserves_existing_run_archives_without_raw_folders(tmp_path,monkeypatch):
    content = archived_experiment(tmp_path)
    for directory in ("src","tests","configs","data","scripts","docs","outputs",".streamlit"):
        (tmp_path/directory).mkdir(exist_ok=True)
    for name in ("app.py","README.md","CONTRIBUTING.md","DESIGN.md","pyproject.toml","requirements-tested.txt",".gitignore",".gitattributes","启动项目.bat"):
        (tmp_path/name).write_text("fixture",encoding="utf-8")
    (tmp_path/".github/workflows").mkdir(parents=True)
    (tmp_path/".github/workflows/ci.yml").write_text("workflow fixture",encoding="utf-8")
    for name in ("benchmark","sensitivity","ablation"):
        destination=tmp_path/"outputs"/name
        destination.mkdir()
        (destination/"runs.zip").write_bytes(content)
    spec=importlib.util.spec_from_file_location("package_project_under_test",SCRIPT)
    script=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script,"ROOT",tmp_path)
    (tmp_path/'.streamlit/secrets.toml').write_text('private', encoding='utf-8')
    (tmp_path/'WorkshopOpt.html').write_text('offline demo', encoding='utf-8')
    excluded = ['docs/source-review/audit.md', 'docs/superpowers/plan.md',
                'outputs/benchmark/.runs-partial.zip', 'outputs/ui/browser-profile/Preferences']
    for name in excluded:
        (tmp_path/name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path/name).write_text('local only', encoding='utf-8')
    script.main()
    old = (tmp_path/'dist/WorkshopOpt-project.zip').read_bytes()
    script.main(versioned=True)
    assert old == (tmp_path/'dist/WorkshopOpt-project.zip').read_bytes()
    with zipfile.ZipFile(tmp_path/f'dist/WorkshopOpt-project-{script.__version__}.zip') as z:
        assert '.streamlit/secrets.toml' not in z.namelist()
        assert z.read('WorkshopOpt.html') == b'offline demo'
        assert 'CONTRIBUTING.md' in z.namelist()
        assert '.github/workflows/ci.yml' in z.namelist()
        assert set(excluded).isdisjoint(z.namelist())
    for name in ("benchmark","sensitivity","ablation"):
        assert (tmp_path/"outputs"/name/"runs.zip").read_bytes()==content
    with zipfile.ZipFile(tmp_path/"dist/WorkshopOpt-project.zip") as delivered:
        with zipfile.ZipFile(io.BytesIO(delivered.read("outputs/benchmark/runs.zip"))) as records:
            assert len(records.namelist())==7


def test_missing_records_must_not_replace_previous_package(tmp_path,monkeypatch):
    # Refuse missing data before touching an existing source of truth.
    for name in ("benchmark","sensitivity","ablation"):
        folder=tmp_path/"outputs"/name
        folder.mkdir(parents=True)
        (folder/"runs.zip").write_bytes(b"invalid previous archive")
    spec=importlib.util.spec_from_file_location("package_project_missing_data",SCRIPT)
    script=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script,"ROOT",tmp_path)
    with pytest.raises(ValidationError):
        script.main()
    assert (tmp_path/"outputs/benchmark/runs.zip").read_bytes()==b"invalid previous archive"



def test_restore_missing_records_and_repeat_without_overwrite(tmp_path):
    from workshop_opt.run_archive import restore_run_archive
    experiment=tmp_path/"experiment"
    experiment.mkdir()
    (experiment/"runs.zip").write_bytes(archived_experiment(tmp_path))
    first=restore_run_archive(experiment)
    assert first=={"total_runs":1,"restored_runs":1}
    assert verify_run(experiment/"runs/run-one")["valid"]
    assert restore_run_archive(experiment)["restored_runs"]==0
    (experiment/"runs/run-one/layout.csv").write_text("conflicting content",encoding="utf-8")
    with pytest.raises(ValidationError):
        restore_run_archive(experiment)
    assert (experiment/"runs/run-one/layout.csv").read_text()=="conflicting content"


def test_restore_rejects_parent_paths_without_writing_outside(tmp_path):
    from workshop_opt.run_archive import restore_run_archive
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w") as z:
        z.writestr("../outside.txt","bad")
    (tmp_path/"runs.zip").write_bytes(stream.getvalue())
    with pytest.raises(ValidationError):
        restore_run_archive(tmp_path)
    assert not (tmp_path.parent/"outside.txt").exists()


def test_restore_rejects_wrong_manifest_type_as_validation_error(tmp_path):
    from workshop_opt.run_archive import restore_run_archive
    original=archived_experiment(tmp_path)
    stream=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original)) as src,zipfile.ZipFile(stream,"w") as dest:
        for name in src.namelist():
            data=src.read(name)
            if name.endswith("metadata.json"):
                data=b"[]"
            dest.writestr(name,data)
    (tmp_path/"runs.zip").write_bytes(stream.getvalue())
    with pytest.raises(ValidationError):
        restore_run_archive(tmp_path)
