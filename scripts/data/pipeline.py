"""Run, validate and optionally publish the complete taxon data pipeline.

The pipeline never writes to the Google Sheet. Raw snapshots and reports stay in
the output directory; only the canonical dataset is copied to the app assets
when ``--publish --yes`` is explicitly supplied. Without ``--yes``, ``--publish``
is a dry-run and leaves the asset directory unchanged.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from .pull_and_check import (
    REPO_ROOT,
    command_env,
    pull_snapshot,
    run_checks,
    run_command,
)

DEFAULT_OUTPUT_DIR = Path(tempfile.gettempdir()) / "avestaxo-pipeline"
DEFAULT_ASSET_DIR = REPO_ROOT / "src" / "assets" / "taxon"
RUNTIME_FILES = (
    "taxa.json",
    "structure.json",
    "crosswalk.json",
    "summary.json",
    "validation.json",
)
PROVENANCE_FILE = "pipeline-manifest.json"


def read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Ongeldige JSON in {path}: {exc.msg} "
            f"(regel {exc.lineno}, kolom {exc.colno})"
        ) from exc


@dataclass(frozen=True)
class PipelinePaths:
    avilist: Path
    clements: Path
    sheet: Path | None
    environment: Path | None
    output: Path


def require_file(path: str | Path, label: str, suffix: str | None = None) -> Path:
    candidate = Path(path)
    if not candidate.exists():
        raise ValueError(f"{label} niet gevonden: {candidate}")
    if not candidate.is_file():
        raise ValueError(f"{label} is geen bestand: {candidate}")
    if suffix and candidate.suffix.lower() != suffix:
        raise ValueError(f"{label} moet een {suffix}-bestand zijn: {candidate}")
    return candidate


def validate_sheet_snapshot(path: Path) -> None:
    payload = read_json(path)
    values = payload.get("values") if isinstance(payload, dict) else None
    if (
        not isinstance(values, list)
        or not values
        or not all(isinstance(row, list) for row in values)
    ):
        raise ValueError(
            "Sheet-snapshot moet een niet-lege 'values'-array met rijen bevatten"
        )


def _is_within(path: Path, directory: Path) -> bool:
    try:
        path.relative_to(directory)
        return True
    except ValueError:
        return False


def _paths_overlap(left: Path, right: Path) -> bool:
    left = left.resolve()
    right = right.resolve()
    return _is_within(left, right) or _is_within(right, left)


def preflight(
    *,
    avilist: str,
    clements: str,
    sheet: str | Path | None,
    environment: str | Path | None,
    output_dir: str | Path,
    publish: bool,
    angular_tests: bool,
    build: bool,
    chrome_bin: str | None,
) -> PipelinePaths:
    """Validate all user-controlled paths before creating or changing files."""
    avilist_path = require_file(avilist, "AviList", ".xlsx")
    clements_path = require_file(clements, "Clements", ".xlsx")
    output = Path(output_dir)
    if output.exists() and not output.is_dir():
        raise ValueError(f"Output-dir is geen map: {output}")
    if output.resolve() == REPO_ROOT.resolve():
        raise ValueError("Gebruik een aparte output-dir, niet de repository-root")
    if _paths_overlap(output, DEFAULT_ASSET_DIR):
        raise ValueError("Output-dir mag niet overlappen met src/assets/taxon")

    sheet_path = None
    environment_path = None
    if sheet is None:
        environment_path = require_file(
            environment
            or REPO_ROOT / "src" / "environments" / "environment.development.ts",
            "Environment-bestand",
            ".ts",
        )
    else:
        sheet_path = require_file(sheet, "Sheet-snapshot", ".json")
        validate_sheet_snapshot(sheet_path)

    if publish and not DEFAULT_ASSET_DIR.is_dir():
        raise ValueError(f"Assetmap niet gevonden: {DEFAULT_ASSET_DIR}")
    if (angular_tests or build) and not shutil.which("npm"):
        raise ValueError("npm niet gevonden; installeer Node.js voordat je tests of builds draait")
    if chrome_bin:
        require_file(chrome_bin, "Browser-binary")

    return PipelinePaths(
        avilist=avilist_path,
        clements=clements_path,
        sheet=sheet_path,
        environment=environment_path,
        output=output,
    )


def file_record(path: Path) -> dict[str, object]:
    """Return a content hash and size without storing the input path."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"sha256": digest.hexdigest(), "bytes": path.stat().st_size}


def dataset_files(output_dir: Path) -> list[Path]:
    """Return deterministic dataset outputs, excluding reports and snapshots."""
    files = [output_dir / name for name in RUNTIME_FILES]
    clades = output_dir / "clades"
    if clades.is_dir():
        files.extend(sorted(clades.glob("*.json")))
    return [path for path in files if path.is_file()]


def write_provenance(
    output_dir: str | Path, inputs: dict[str, str | Path]
) -> dict[str, object]:
    """Write a reproducible manifest with input and output content hashes."""
    output = Path(output_dir)
    files = dataset_files(output)
    by_name = {path.relative_to(output).as_posix(): path for path in files}
    required = {*RUNTIME_FILES, "clades/index.json"}
    missing = sorted(required - set(by_name))
    if missing:
        raise ValueError(f"Dataset outputs missing: {', '.join(missing)}")

    outputs = {
        name: file_record(path) for name, path in sorted(by_name.items())
    }
    dataset_id = hashlib.sha256(
        json.dumps(outputs, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    manifest: dict[str, object] = {
        "version": 1,
        "datasetId": dataset_id,
        "inputs": {
            name: file_record(Path(path)) for name, path in sorted(inputs.items())
        },
        "outputs": outputs,
    }
    (output / PROVENANCE_FILE).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def _shard_files(directory: Path) -> set[str]:
    """Read managed shard filenames from a clade manifest."""
    manifest_path = directory / "clades" / "index.json"
    if not manifest_path.is_file():
        return set()
    payload = read_json(manifest_path)
    entries = payload.get("entries", []) if isinstance(payload, dict) else []
    files: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("file"):
            continue
        # Generated shard names are flat filenames; never follow manifest paths.
        files.add(Path(str(entry["file"])).name)
    return files


def validate_dataset(
    directory: str | Path, *, require_provenance: bool = False
) -> dict[str, object]:
    """Validate canonical JSON, shard references and optional provenance hashes."""
    root = Path(directory)
    required = [root / name for name in RUNTIME_FILES]
    required.append(root / "clades" / "index.json")
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise ValueError(f"Dataset files missing: {', '.join(missing)}")

    payloads = {path.name: read_json(path) for path in required}
    structure = payloads["structure.json"]
    taxa_payload = payloads["taxa.json"]
    if not isinstance(structure, dict) or not isinstance(structure.get("taxa"), list):
        raise ValueError("structure.json must contain a taxa array")
    if not isinstance(taxa_payload, dict) or not isinstance(taxa_payload.get("taxa"), list):
        raise ValueError("taxa.json must contain a taxa array")

    structure_taxa = structure["taxa"]
    canonical_taxa = taxa_payload["taxa"]
    ids = [node.get("taxonId") for node in structure_taxa if isinstance(node, dict)]
    if len(ids) != len(structure_taxa) or any(not taxon_id for taxon_id in ids):
        raise ValueError("Every structure node must have a taxonId")
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate taxonId in structure.json")
    canonical_ids = {
        node.get("taxonId") for node in canonical_taxa if isinstance(node, dict)
    }
    if canonical_ids != set(ids):
        raise ValueError("taxa.json and structure.json contain different taxonIds")
    if structure.get("rootId") not in ids:
        raise ValueError("structure.json rootId is not present in taxa")

    shard_manifest = payloads["index.json"]
    entries = shard_manifest.get("entries") if isinstance(shard_manifest, dict) else None
    if not isinstance(entries, list):
        raise ValueError("clades/index.json must contain an entries array")
    shard_ids: set[str] = set()
    shard_files: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Invalid shard manifest entry")
        shard_id = entry.get("shardId") or entry.get("taxonId")
        filename = entry.get("file")
        if not shard_id or not filename or Path(str(filename)).name != str(filename):
            raise ValueError("Shard entries need a shardId and a flat filename")
        if shard_id in shard_ids or filename in shard_files:
            raise ValueError(f"Duplicate shard entry: {shard_id}")
        shard_ids.add(str(shard_id))
        shard_files.add(str(filename))
        shard_path = root / "clades" / str(filename)
        if not shard_path.is_file():
            raise ValueError(f"Shard file missing: clades/{filename}")
        shard = read_json(shard_path)
        shard_taxa = shard.get("taxa") if isinstance(shard, dict) else None
        if not isinstance(shard_taxa, list):
            raise ValueError(f"Shard has no taxa array: clades/{filename}")
        for node in shard_taxa:
            if not isinstance(node, dict) or node.get("shardId") != shard_id:
                raise ValueError(f"Shard taxon has wrong shardId: clades/{filename}")

    referenced_shards = {
        str(node.get("shardId"))
        for node in structure_taxa
        if isinstance(node, dict) and node.get("shardId")
    }
    missing_shards = sorted(referenced_shards - shard_ids)
    if missing_shards:
        raise ValueError(f"Structure references unknown shards: {missing_shards[:5]}")

    provenance_path = root / PROVENANCE_FILE
    provenance_status = "missing"
    if provenance_path.is_file():
        provenance = read_json(provenance_path)
        outputs = provenance.get("outputs") if isinstance(provenance, dict) else None
        if not isinstance(outputs, dict):
            raise ValueError("pipeline-manifest.json must contain an outputs object")
        for relative_name, record in outputs.items():
            path = root / str(relative_name)
            if not path.is_file() or not isinstance(record, dict):
                raise ValueError(f"Provenance output missing: {relative_name}")
            if file_record(path).get("sha256") != record.get("sha256"):
                raise ValueError(f"Provenance hash mismatch: {relative_name}")
        provenance_status = "valid"
    elif require_provenance:
        raise ValueError(f"Missing {PROVENANCE_FILE}")

    return {
        "taxonCount": len(structure_taxa),
        "shardCount": len(entries),
        "provenance": provenance_status,
    }


def publish_dataset(
    output_dir: str | Path, asset_dir: str | Path = DEFAULT_ASSET_DIR
) -> dict[str, object]:
    """Publish a validated dataset while preserving unrelated asset files.

    A staging copy is validated before it replaces the asset directory. Old
    shards are removed only when they were listed in the previous manifest.
    """
    source = Path(output_dir)
    target = Path(asset_dir)
    validate_dataset(source, require_provenance=True)
    old_shards = _shard_files(target)
    new_shards = _shard_files(source)

    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".taxon-stage-", dir=target.parent))
    backup: Path | None = None
    try:
        if target.exists():
            shutil.copytree(target, staging, dirs_exist_ok=True)
        (staging / "clades").mkdir(parents=True, exist_ok=True)
        for name in (*RUNTIME_FILES, PROVENANCE_FILE):
            shutil.copy2(source / name, staging / name)
        shutil.copy2(source / "clades" / "index.json", staging / "clades" / "index.json")
        for filename in new_shards:
            shutil.copy2(source / "clades" / filename, staging / "clades" / filename)
        for filename in old_shards - new_shards:
            (staging / "clades" / filename).unlink(missing_ok=True)

        result = validate_dataset(staging, require_provenance=True)
        if target.exists():
            backup = Path(tempfile.mkdtemp(prefix=".taxon-backup-", dir=target.parent))
            backup.rmdir()
            os.replace(target, backup)
        try:
            os.replace(staging, target)
        except Exception:
            if backup is not None and backup.exists() and not target.exists():
                os.replace(backup, target)
            raise
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
        return {"assetDir": str(target), **result}
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if backup is not None and backup.exists() and target.exists():
            shutil.rmtree(backup, ignore_errors=True)


def _run_angular_tests(chrome_bin: str | None = None) -> None:
    env = command_env()
    if chrome_bin:
        env["CHROME_BIN"] = chrome_bin
    npm = shutil.which("npm") or "npm"
    run_command(
        [npm, "test", "--", "--watch=false", "--browsers=ChromeHeadless"], env=env
    )


def run_pipeline(
    *,
    avilist: str,
    clements: str,
    output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    avilist_sheet: str = "AviList",
    clements_sheet: str = "Clements",
    sheet: str | Path | None = None,
    environment: str | Path | None = None,
    timeout: int = 90,
    max_shard_size: int = 2000,
    max_shard_bytes: int | None = None,
    run_python_tests: bool = True,
    angular_tests: bool = False,
    build: bool = False,
    publish: bool = False,
    confirm_publish: bool = False,
    chrome_bin: str | None = None,
) -> dict[str, object]:
    """Run all checks, create provenance and optionally publish/build."""
    if timeout <= 0:
        raise ValueError("--timeout moet groter dan 0 zijn")
    if max_shard_size <= 0:
        raise ValueError("--max-shard-size moet groter dan 0 zijn")
    if max_shard_bytes is not None and max_shard_bytes <= 0:
        raise ValueError("--max-shard-bytes moet groter dan 0 zijn")
    if confirm_publish and not publish:
        raise ValueError("--yes kan alleen samen met --publish worden gebruikt")

    paths = preflight(
        avilist=avilist,
        clements=clements,
        sheet=sheet,
        environment=environment,
        output_dir=output_dir,
        publish=publish,
        angular_tests=angular_tests,
        build=build,
        chrome_bin=chrome_bin,
    )
    output = paths.output
    output.mkdir(parents=True, exist_ok=True)
    pull: dict[str, object]
    if paths.sheet is None:
        snapshot = output / "sheet-snapshot.json"
        pull = pull_snapshot(paths.environment, snapshot, timeout=timeout)
        sheet_path = snapshot
    else:
        sheet_path = paths.sheet
        pull = {"snapshot": str(sheet_path), "source": "local"}

    summary = run_checks(
        avilist=str(paths.avilist),
        clements=str(paths.clements),
        snapshot=sheet_path,
        output_dir=output,
        avilist_sheet=avilist_sheet,
        clements_sheet=clements_sheet,
        max_shard_size=max_shard_size,
        max_shard_bytes=max_shard_bytes,
        run_python_tests=run_python_tests,
        angular_tests=False,
    )
    provenance = write_provenance(
        output,
        {
            "avilist": paths.avilist,
            "clements": paths.clements,
            "sheet": sheet_path,
        },
    )
    validation = validate_dataset(output, require_provenance=True)
    published = None
    publish_status = "not-requested"
    publish_message = None
    if publish and confirm_publish:
        published = publish_dataset(output)
        publish_status = "published"
    elif publish:
        publish_status = "dry-run"
        publish_message = "Geen bestanden gewijzigd; voeg --yes toe om te publiceren."

    if angular_tests:
        _run_angular_tests(chrome_bin)
    if build:
        npm = shutil.which("npm") or "npm"
        run_command([npm, "run", "build:prod"], env=command_env())

    summary["angularTests"] = "passed" if angular_tests else "skipped"
    return {
        "pull": pull,
        **summary,
        "provenance": {
            "datasetId": provenance["datasetId"],
            "path": str(output / PROVENANCE_FILE),
        },
        "validation": validation,
        "published": published,
        "publishStatus": publish_status,
        "publishMessage": publish_message,
        "build": "passed" if build else "skipped",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avilist")
    parser.add_argument("--clements")
    parser.add_argument("--avilist-sheet", default="AviList")
    parser.add_argument("--clements-sheet", default="Clements")
    parser.add_argument("--sheet", help="Existing local snapshot; omit to pull a fresh one")
    parser.add_argument("--environment")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--max-shard-size", type=int, default=2000)
    parser.add_argument("--max-shard-bytes", type=int)
    parser.add_argument("--skip-python-tests", action="store_true")
    parser.add_argument("--angular-tests", action="store_true")
    parser.add_argument("--build", "--angular-build", dest="build", action="store_true")
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Simuleer publicatie; gebruik ook --yes voor een echte publicatie",
    )
    parser.add_argument(
        "--yes",
        dest="confirm_publish",
        action="store_true",
        help="Bevestig dat src/assets/taxon mag worden aangepast",
    )
    parser.add_argument("--chrome-bin")
    parser.add_argument("--validate-assets", metavar="DIR")
    parser.add_argument("--require-provenance", action="store_true")
    args = parser.parse_args()

    try:
        if args.confirm_publish and not args.publish:
            parser.error("--yes kan alleen samen met --publish worden gebruikt")
        if args.validate_assets:
            if (
                args.avilist
                or args.clements
                or args.sheet
                or args.publish
                or args.build
                or args.angular_tests
            ):
                parser.error("--validate-assets cannot be combined with pipeline run options")
            result = validate_dataset(
                args.validate_assets, require_provenance=args.require_provenance
            )
        else:
            if args.require_provenance:
                parser.error("--require-provenance is alleen geldig met --validate-assets")
            if not args.avilist or not args.clements:
                parser.error("--avilist and --clements are required unless --validate-assets is used")
            result = run_pipeline(
                avilist=args.avilist,
                clements=args.clements,
                sheet=args.sheet,
                environment=args.environment,
                output_dir=args.output_dir,
                avilist_sheet=args.avilist_sheet,
                clements_sheet=args.clements_sheet,
                timeout=args.timeout,
                max_shard_size=args.max_shard_size,
                max_shard_bytes=args.max_shard_bytes,
                run_python_tests=not args.skip_python_tests,
                angular_tests=args.angular_tests,
                build=args.build,
                publish=args.publish,
                confirm_publish=args.confirm_publish,
                chrome_bin=args.chrome_bin,
            )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from None

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
