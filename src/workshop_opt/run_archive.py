"""Safe, lossless restoration and replacement of complete experiment records."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import uuid
import zipfile
from .artifacts import verify_run
from .domain import ValidationError
from .zip_utils import read_member,iter_member

RUN_FILES = frozenset({"scenario.zip","result.json","layout.csv","routes.json","metrics.csv","history.csv","metadata.json"})
MAX_ARCHIVE_FILES = 20000
MAX_EXPANDED_BYTES = 2 * 1024**3
MAX_MEMBER_BYTES = 128 * 1024**2


def _within(base,relative):
    base = Path(base).resolve()
    target = base/relative
    if not target.resolve().is_relative_to(base):
        raise ValidationError("实验归档路径超出指定目录")
    current = target
    while current != base:
        if current.is_symlink():
            raise ValidationError("实验记录不允许符号链接")
        current = current.parent
    return target


def inspect_run_archive(archive):
    """Validate paths, complete run sets, CRCs and per-file manifest hashes."""
    try:
        with zipfile.ZipFile(archive) as z:
            infos = z.infolist()
            if not infos or len(infos)>MAX_ARCHIVE_FILES or sum(i.file_size for i in infos)>MAX_EXPANDED_BYTES:
                raise ValidationError("实验归档为空或超出大小/条目限制")
            names = set()
            groups = {}
            for info in infos:
                name = info.filename
                p = PurePosixPath(name)
                if "\\" in name or p.is_absolute() or ":" in name or any(v in {".",".."} for v in name.split("/")):
                    raise ValidationError("实验归档包含不安全路径")
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ValidationError("实验归档不允许符号链接")
                if info.is_dir():
                    if len(p.parts)>2 or not p.parts or p.parts[0]!="runs":
                        raise ValidationError("实验归档目录结构无效")
                    continue
                if len(p.parts)!=3 or p.parts[0]!="runs" or not re.fullmatch(r"[a-z0-9_-]{1,80}",p.parts[1]) or p.parts[2] not in RUN_FILES:
                    raise ValidationError("实验归档只能包含 runs/<运行id>/七个标准文件")
                if name.casefold() in names or info.file_size>MAX_MEMBER_BYTES:
                    raise ValidationError("实验归档条目重复或文件过大")
                names.add(name.casefold())
                groups.setdefault(p.parts[1],set()).add(p.parts[2])
            if not groups or any(files != RUN_FILES for files in groups.values()):
                raise ValidationError("实验归档含不完整运行记录")
            for run_id in groups:
                prefix=f"runs/{run_id}/"
                metadata=json.loads(read_member(z,prefix+"metadata.json",64*1024).decode("utf-8"))
                if not isinstance(metadata,dict):
                    raise ValidationError("实验元数据必须是 JSON 对象")
                manifest=metadata.get("file_sha256",{})
                if not isinstance(manifest,dict) or set(manifest)!=RUN_FILES-{"metadata.json"}:
                    raise ValidationError("实验归档的文件校验清单不完整")
                for name,digest in manifest.items():
                    actual=hashlib.sha256()
                    for block in iter_member(z,prefix+name,MAX_MEMBER_BYTES):
                        actual.update(block)
                    if actual.hexdigest()!=digest:
                        raise ValidationError("实验归档文件完整性校验失败")
            return tuple(sorted(groups))
    except (OSError,zipfile.BadZipFile,ValueError,KeyError,TypeError,RuntimeError,UnicodeError,RecursionError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f"实验归档读取失败：{exc}") from exc


def restore_run_archive(experiment):
    """Restore missing runs, refusing to overwrite any differing existing record."""
    experiment=Path(experiment).resolve()
    archive=_within(experiment,"runs.zip")
    ids=inspect_run_archive(archive)
    restored=0
    with zipfile.ZipFile(archive) as z:
        # Detect conflicts across all existing runs before creating new records.
        for run_id in ids:
            target=_within(experiment,f"runs/{run_id}")
            if target.exists():
                verify_run(target)
                for name in RUN_FILES:
                    file=_within(experiment,f"runs/{run_id}/{name}")
                    if file.read_bytes()!=read_member(z,f"runs/{run_id}/{name}",MAX_MEMBER_BYTES):
                        raise ValidationError(f"已存在的实验记录与归档不同，拒绝覆盖：{run_id}")
        for run_id in ids:
            target=_within(experiment,f"runs/{run_id}")
            if target.exists():
                continue
            # The temporary directory is owned here and checked before cleanup.
            staging=Path(tempfile.mkdtemp(prefix=".restore-",dir=experiment)).resolve()
            if not staging.is_relative_to(experiment):
                raise ValidationError("临时恢复路径无效")
            try:
                for name in RUN_FILES:
                    with (staging/name).open("wb") as dest:
                        for block in iter_member(z,f"runs/{run_id}/{name}",MAX_MEMBER_BYTES):
                            dest.write(block)
                verify_run(staging)
                target.parent.mkdir(parents=True,exist_ok=True)
                # Both final paths are verified children of the selected directory.
                if not staging.resolve().is_relative_to(experiment) or not target.resolve().is_relative_to(experiment):
                    raise ValidationError("恢复目标路径无效")
                staging.rename(target)
                restored+=1
            finally:
                if staging.exists():
                    if not staging.resolve().is_relative_to(experiment):
                        raise ValidationError("拒绝清理目录外的临时路径")
                    shutil.rmtree(staging)
    return dict(total_runs=len(ids),restored_runs=restored)


def ensure_runs_available(experiment):
    experiment=Path(experiment)
    if (experiment/"runs.zip").exists():
        restore_run_archive(experiment)
    runs=experiment/"runs"
    folders=sorted(runs.iterdir()) if runs.is_dir() else []
    if not folders or any(not p.is_dir() for p in folders):
        raise ValidationError(f"实验运行记录缺失：{experiment}；需要完整 runs.zip 或 runs 目录")
    for folder in folders:
        _within(experiment,folder.relative_to(experiment))
    return folders


def write_run_archive(experiment):
    """Atomically update from raw runs, or preserve a valid existing archive."""
    experiment=Path(experiment).resolve()
    archive=_within(experiment,"runs.zip")
    runs=_within(experiment,"runs")
    folders=sorted(runs.iterdir()) if runs.is_dir() else []
    if not folders:
        inspect_run_archive(archive)
        return archive
    for folder in folders:
        if not folder.is_dir() or not re.fullmatch(r"[a-z0-9_-]{1,80}",folder.name):
            raise ValidationError("原始实验记录目录结构无效")
        _within(experiment,folder.relative_to(experiment))
        verify_run(folder)
        if {f.name for f in folder.iterdir()}!=RUN_FILES:
            raise ValidationError("运行记录含非标准文件，拒绝覆盖归档")
        for name in RUN_FILES:
            _within(experiment,folder.relative_to(experiment)/name)
    temporary=_within(experiment,f".runs-{uuid.uuid4().hex}.zip")
    try:
        with zipfile.ZipFile(temporary,"w",zipfile.ZIP_DEFLATED,compresslevel=9) as z:
            for folder in folders:
                for name in sorted(RUN_FILES):
                    file=folder/name
                    z.write(file,file.relative_to(experiment).as_posix())
        inspect_run_archive(temporary)
        temporary.replace(archive)
    finally:
        temporary.unlink(missing_ok=True)
    return archive
