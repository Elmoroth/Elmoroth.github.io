"""Pull a Google Sheet snapshot and run the taxon data-quality workflow."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlparse
from urllib.request import urlopen

REPO_ROOT = Path(__file__).resolve().parents[2]
PYTHON_TEST_MODULES = [
    "scripts.data.test_audit_sources",
    "scripts.data.test_build_dataset",
    "scripts.data.test_review_queue",
    "scripts.data.test_pull_and_check",
    "scripts.data.test_pipeline",
    "scripts.data.test_publish",
]


def extract_species_url(text: str) -> str:
    """Read speciesApiUrl without ever printing its credentials."""
    match = re.search(r"speciesApiUrl\s*:\s*'([^']+)'", text)
    if not match:
        match = re.search(r'speciesApiUrl\s*:\s*"([^"]+)"', text)
    if not match:
        raise ValueError("speciesApiUrl not found in environment file")
    url = match.group(1)
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "sheets.googleapis.com":
        raise ValueError("speciesApiUrl must be a Google Sheets HTTPS URL")
    return url


def pull_snapshot(
    environment_path: str | Path, destination: str | Path, timeout: int = 90
) -> dict[str, object]:
    environment_path = Path(environment_path)
    destination = Path(destination)
    url = extract_species_url(environment_path.read_text(encoding="utf-8"))
    try:
        with urlopen(url, timeout=timeout) as response:
            payload = response.read()
    except Exception as exc:
        raise RuntimeError(f"Snapshot pull failed: {type(exc).__name__}") from None

    try:
        data = json.loads(payload)
    except (TypeError, ValueError):
        raise RuntimeError("Snapshot response was not valid JSON") from None
    values = data.get("values") if isinstance(data, dict) else None
    if not isinstance(values, list) or not values or not isinstance(values[0], list):
        raise RuntimeError("Snapshot response has no valid values array")

    destination.parent.mkdir(parents=True, exist_ok=True)
    previous_snapshot = None
    if destination.exists():
        previous_snapshot = destination.with_name(
            f"{destination.stem}.previous{destination.suffix}"
        )
        shutil.copy2(destination, previous_snapshot)
    destination.write_bytes(payload)
    return {
        "snapshot": str(destination),
        "previousSnapshot": str(previous_snapshot) if previous_snapshot else None,
        "rowsIncludingHeader": len(values),
        "bytes": len(payload),
    }


def command_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def run_command(command: list[str], *, env: dict[str, str] | None = None) -> None:
    completed = subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=env or command_env(),
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        lines = (completed.stderr or completed.stdout).strip().splitlines()
        detail = "\n".join(lines[-8:]) if lines else "geen command-output"
        raise RuntimeError(
            f"Command failed ({' '.join(command[:2])}, exit {completed.returncode}):\n{detail}"
        )


def run_checks(
    *,
    avilist: str,
    clements: str,
    snapshot: str | Path,
    output_dir: str | Path,
    avilist_sheet: str = "AviList",
    clements_sheet: str = "Clements",
    max_shard_size: int = 2000,
    max_shard_bytes: int | None = None,
    run_python_tests: bool = True,
    angular_tests: bool = False,
    chrome_bin: str | None = None,
) -> dict[str, object]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    snapshot = Path(snapshot)

    if run_python_tests:
        run_command(
            [sys.executable, "-m", "unittest", *PYTHON_TEST_MODULES],
            env=command_env(),
        )

    audit_path = output_dir / "data-quality-audit.json"
    run_command(
        [
            sys.executable,
            "-m",
            "scripts.data.audit_sources",
            "--avilist",
            avilist,
            "--clements",
            clements,
            "--sheet",
            str(snapshot),
            "--avilist-sheet",
            avilist_sheet,
            "--clements-sheet",
            clements_sheet,
            "--output",
            str(audit_path),
        ],
        env=command_env(),
    )
    build_command = [
        sys.executable,
        "-m",
        "scripts.data.build_dataset",
        "--avilist",
        avilist,
        "--clements",
        clements,
        "--sheet",
        str(snapshot),
        "--avilist-sheet",
        avilist_sheet,
        "--clements-sheet",
        clements_sheet,
        "--output-dir",
        str(output_dir),
        "--max-shard-size",
        str(max_shard_size),
    ]
    if max_shard_bytes is not None:
        build_command.extend(["--max-shard-bytes", str(max_shard_bytes)])
    run_command(build_command, env=command_env())
    run_command(
        [
            sys.executable,
            "-m",
            "scripts.data.review_queue",
            "--canonical-dir",
            str(output_dir),
            "--avilist",
            avilist,
            "--clements",
            clements,
            "--sheet",
            str(snapshot),
            "--output-dir",
            str(output_dir),
        ],
        env=command_env(),
    )

    if angular_tests:
        env = command_env()
        if chrome_bin:
            env["CHROME_BIN"] = chrome_bin
        npm = shutil.which("npm") or "npm"
        run_command(
            [npm, "test", "--", "--watch=false", "--browsers=ChromeHeadless"],
            env=env,
        )

    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    validation = json.loads((output_dir / "validation.json").read_text(encoding="utf-8"))
    review = json.loads((output_dir / "review.json").read_text(encoding="utf-8"))
    return {
        "outputDir": str(output_dir),
        "pythonTests": "passed" if run_python_tests else "skipped",
        "angularTests": "passed" if angular_tests else "skipped",
        "audit": {
            "hNotFound": audit.get("clementsNameAudit", {}).get("notFoundCount"),
            "hLikelyOutdated": audit.get("clementsNameAudit", {}).get(
                "likelyOutdatedCount"
            ),
            "missingFromBoth": audit.get("missingFromBothExports", {}).get("count"),
            "endingMismatches": audit.get("nameEndingAudit", {}).get("mismatchCount"),
            "avilistSubspeciesMissingFromSheet": audit.get(
                "avilistSubspeciesCoverage", {}
            ).get("missingCount"),
            "clementsGroupsMissingFromSheet": audit.get(
                "clementsGroupCoverage", {}
            ).get("missingCount"),
        },
        "issueCounts": validation.get("issueCounts", {}),
        "reviewItems": len(review.get("items", [])),
        "reports": {
            "audit": str(audit_path),
            "validation": str(output_dir / "validation.json"),
            "review": str(output_dir / "review.csv"),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avilist", required=True)
    parser.add_argument("--clements", required=True)
    parser.add_argument("--avilist-sheet", default="AviList")
    parser.add_argument("--clements-sheet", default="Clements")
    parser.add_argument(
        "--output-dir", default=str(Path(tempfile.gettempdir()) / "avestaxo-data-check")
    )
    parser.add_argument("--snapshot", help="Optional snapshot destination")
    parser.add_argument("--environment", help="Optional environment TS file")
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--max-shard-size", type=int, default=2000)
    parser.add_argument("--max-shard-bytes", type=int)
    parser.add_argument("--skip-python-tests", action="store_true")
    parser.add_argument("--angular-tests", action="store_true")
    parser.add_argument("--chrome-bin")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    environment = (
        Path(args.environment)
        if args.environment
        else REPO_ROOT / "src/environments/environment.development.ts"
    )
    snapshot = Path(args.snapshot) if args.snapshot else output_dir / "sheet-snapshot.json"
    try:
        pull = pull_snapshot(environment, snapshot, timeout=args.timeout)
        summary = run_checks(
            avilist=args.avilist,
            clements=args.clements,
            snapshot=snapshot,
            output_dir=output_dir,
            avilist_sheet=args.avilist_sheet,
            clements_sheet=args.clements_sheet,
            max_shard_size=args.max_shard_size,
            max_shard_bytes=args.max_shard_bytes,
            run_python_tests=not args.skip_python_tests,
            angular_tests=args.angular_tests,
            chrome_bin=args.chrome_bin,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from None

    print(json.dumps({"pull": pull, **summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
