"""Package source, documented results and compressed complete run histories."""
import argparse
import hashlib
from workshop_opt import __version__
import json
from pathlib import Path
import zipfile
import uuid
from workshop_opt.run_archive import write_run_archive
from workshop_opt.domain import ValidationError

ROOT = Path(__file__).resolve().parents[1]


def main(*, versioned=False):
    # Validate/preserve all record archives before touching the previous package.
    for experiment in ("benchmark","sensitivity","ablation"):
        write_run_archive(ROOT/"outputs"/experiment)
    robustness=ROOT/"outputs/robustness/instances"
    if robustness.exists():
        for directory in sorted(robustness.iterdir()):
            if directory.is_dir():
                write_run_archive(directory)
    dest = ROOT/"dist"
    dest.mkdir(exist_ok=True)
    suffix = f"-{__version__}" if versioned else ""
    archive = dest/f"WorkshopOpt-project{suffix}.zip"
    entries = [ROOT/name for name in ("app.py","README.md","CONTRIBUTING.md","DESIGN.md","pyproject.toml","requirements-tested.txt",".gitignore",".gitattributes","启动项目.bat") if (ROOT/name).is_file()]
    workflow_dir = ROOT/".github/workflows"
    if workflow_dir.is_dir():
        entries.extend(sorted(workflow_dir.glob("*.yml")))
        entries.extend(sorted(workflow_dir.glob("*.yaml")))
    if (ROOT / 'WorkshopOpt.html').exists():
        entries.append(ROOT / 'WorkshopOpt.html')
    for directory in ("src","tests","configs","data","scripts","docs","outputs",".streamlit"):
        for file in sorted((ROOT/directory).rglob("*")):
            if not file.is_file():
                continue
            relative = file.relative_to(ROOT)
            if any(part in {"__pycache__","runs","video"} or part.endswith(".egg-info") for part in relative.parts):
                continue
            if directory == "docs" and relative.parts[1] in {"source-review", "superpowers"}:
                continue
            if directory == ".streamlit" and file.name != "config.toml":
                continue
            if directory=="docs" and (file.name.endswith("-extracted.md") or file.name=="paper-page-01.png"):
                continue
            entries.append(file)
    temporary=dest/(".project-"+uuid.uuid4().hex+".zip")
    with zipfile.ZipFile(temporary,"w",zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for file in entries:
            z.write(file,file.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(temporary) as z:
        if z.testzip() is not None:
            raise ValidationError("交付包 CRC 校验失败，保留旧包")
    temporary.replace(archive)
    complete_archives=["outputs/benchmark/runs.zip","outputs/sensitivity/runs.zip","outputs/ablation/runs.zip"]
    if robustness.exists():
        complete_archives += [str((directory/"runs.zip").relative_to(ROOT)).replace("\\","/") for directory in sorted(robustness.iterdir()) if directory.is_dir()]
    manifest = dict(archive=archive.name,bytes=archive.stat().st_size,sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),files=len(entries),complete_run_archives=complete_archives)
    (dest/f"delivery{suffix}.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    print(json.dumps(manifest,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--versioned', action='store_true', help='keep the previous unversioned delivery intact')
    main(versioned=parser.parse_args().versioned)
