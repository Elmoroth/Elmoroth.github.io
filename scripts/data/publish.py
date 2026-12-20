"""Interactive publisher used by the publiceer-data.cmd double-click launcher."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from .pipeline import run_pipeline

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY_DIR = REPO_ROOT / "dist" / "avestaxo" / "browser"
CONFIG_FILE = REPO_ROOT / ".pipeline-paths.json"
DEFAULT_DEPLOY_BRANCH = "gh-pages"
FRESH_WORDS = {"verse", "pull", "nieuw"}


class PublishError(RuntimeError):
    """A user-facing error that should stop before or during deployment."""


def _prompt(
    environment_name: str,
    prompt: str,
    *,
    required: bool = True,
    default: str | None = None,
    allow_fresh: bool = False,
) -> str | None:
    value = os.environ.get(environment_name, "").strip()
    if allow_fresh and value.casefold() in FRESH_WORDS:
        return None
    if not value:
        if default:
            prompt = f"{prompt} [{default}]: "
        else:
            prompt = f"{prompt}: "
        try:
            value = input(prompt).strip()
        except EOFError as exc:
            raise PublishError("Geen invoer ontvangen; publiceren geannuleerd.") from exc
        value = value.strip().strip('"')
        if not value:
            if default:
                return default
            if allow_fresh:
                return None
        elif allow_fresh and value.casefold() in FRESH_WORDS:
            return None
    value = value.strip().strip('"')
    if required and not value:
        raise PublishError(f"{environment_name} is verplicht; vul het pad in.")
    return value or None


def load_suggestions() -> dict[str, str]:
    """Load only suggestions that still point to existing files."""
    if not CONFIG_FILE.is_file():
        return {}
    try:
        payload = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    suggestions: dict[str, str] = {}
    for key in ("avilist", "clements", "sheet"):
        value = payload.get(key)
        if not isinstance(value, str) or not value:
            continue
        path = Path(value)
        if not path.is_absolute():
            path = REPO_ROOT / path
        if path.is_file():
            suggestions[key] = str(path)
    return suggestions


def save_suggestions(avilist: str, clements: str, sheet: str | None) -> None:
    payload = {
        "version": 1,
        "avilist": str(Path(avilist).resolve()),
        "clements": str(Path(clements).resolve()),
        "sheet": str(Path(sheet).resolve()) if sheet else None,
    }
    try:
        CONFIG_FILE.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        print(f"[WAARSCHUWING] Padvoorstellen konden niet worden opgeslagen: {exc}", file=sys.stderr)


def _chrome_binary() -> str | None:
    configured = os.environ.get("CHROME_BIN", "").strip()
    if configured:
        return configured
    if os.name != "nt":
        return None
    candidates = (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    )
    return next((str(path) for path in candidates if path.is_file()), None)


def _check_prerequisites() -> None:
    for tool in ("npm", "npx", "git"):
        if not shutil.which(tool):
            raise PublishError(f"{tool} is niet gevonden; installeer Node.js en Git.")
    bin_directory = REPO_ROOT / "node_modules" / ".bin"
    if not any((bin_directory / name).exists() for name in ("ng", "ng.cmd")):
        raise PublishError("Angular dependencies ontbreken; draai eerst npm ci.")
    for key in ("user.name", "user.email"):
        result = subprocess.run(
            ["git", "config", key], cwd=REPO_ROOT, capture_output=True, text=True
        )
        if result.returncode or not result.stdout.strip():
            raise PublishError(
                f"Git {key} is niet ingesteld; stel dit in voordat je deployt."
            )
    remote = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    if remote.returncode:
        raise PublishError("Git remote 'origin' ontbreekt; configureer de deployrepository.")


def _safe_output(text: str) -> str:
    """Avoid printing credentials embedded in HTTPS Git URLs."""
    return re.sub(r"(https?://)[^/\s@]+@", r"\1***@", text)


def _run_deploy(branch: str) -> None:
    npx = shutil.which("npx") or "npx"
    command = [
        npx,
        "angular-cli-ghpages",
        "--dir=dist/avestaxo/browser",
        "--branch",
        branch,
    ]
    completed = subprocess.run(
        command, cwd=REPO_ROOT, capture_output=True, text=True
    )
    if completed.returncode:
        output = (completed.stderr or completed.stdout).strip()
        detail = "\n".join(output.splitlines()[-8:]) if output else "geen command-output"
        raise PublishError(
            f"GitHub Pages-deploy mislukt (exit {completed.returncode}):\n"
            f"{_safe_output(detail)}"
        )


def _confirm(branch: str, output_dir: Path) -> bool:
    print(f"\nRapporten en validatie staan in: {output_dir}")
    print(f"Publicatiedoel: src/assets/taxon en GitHub Pages branch '{branch}'.")
    try:
        answer = input("Dataset publiceren en deployen? [j/N]: ").strip().lower()
    except EOFError as exc:
        raise PublishError("Geen bevestigingsinvoer ontvangen; publiceren geannuleerd.") from exc
    return answer in {"j", "ja", "y", "yes"}


def main() -> int:
    deploy_attempted = False
    try:
        os.chdir(REPO_ROOT)
        _check_prerequisites()
        branch = os.environ.get("DEPLOY_BRANCH", DEFAULT_DEPLOY_BRANCH).strip()
        if not branch:
            raise PublishError("DEPLOY_BRANCH mag niet leeg zijn.")

        suggestions = load_suggestions()
        avilist = _prompt(
            "AVILIST_XLSX",
            "Pad naar AviList.xlsx",
            default=suggestions.get("avilist"),
        )
        clements = _prompt(
            "CLEMENTS_XLSX",
            "Pad naar Clements.xlsx",
            default=suggestions.get("clements"),
        )
        sheet = _prompt(
            "SHEET_SNAPSHOT",
            "Pad naar sheet-snapshot.json (typ 'verse' voor een verse pull)",
            required=False,
            default=suggestions.get("sheet"),
            allow_fresh=True,
        )
        chrome = _chrome_binary()
        output_dir = Path(
            os.environ.get(
                "PIPELINE_OUTPUT_DIR",
                str(Path(tempfile.gettempdir()) / "avestaxo-publish"),
            )
        )

        print("\n=== 1/3 Datavalidatie zonder publicatie ===")
        first = run_pipeline(
            avilist=avilist or "",
            clements=clements or "",
            sheet=sheet,
            output_dir=output_dir,
            run_python_tests=True,
            angular_tests=False,
            build=False,
            publish=False,
        )
        pull = first.get("pull", {})
        snapshot = pull.get("snapshot") if isinstance(pull, dict) else None
        if not snapshot:
            raise PublishError("De pipeline leverde geen sheet-snapshot op.")
        if not avilist or not clements:
            raise PublishError("Beide XLSX-paden zijn verplicht.")
        save_suggestions(avilist, clements, snapshot)
        print(
            json.dumps(
                {
                    "validation": first.get("validation"),
                    "issueCounts": first.get("issueCounts"),
                    "reviewItems": first.get("reviewItems"),
                    "reports": first.get("reports"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )

        if not _confirm(branch, output_dir):
            print("Geannuleerd: er is niets gepubliceerd of gedeployd.")
            return 0

        print("\n=== 2/3 Publiceren, Angular-tests en production build ===")
        second = run_pipeline(
            avilist=avilist or "",
            clements=clements or "",
            sheet=snapshot,
            output_dir=output_dir,
            run_python_tests=False,
            angular_tests=True,
            build=True,
            publish=True,
            confirm_publish=True,
            chrome_bin=chrome,
        )
        if second.get("publishStatus") != "published":
            raise PublishError("De pipeline heeft de publicatie niet voltooid.")
        if not (DEPLOY_DIR / "index.html").is_file():
            raise PublishError(
                f"Production build ontbreekt: {DEPLOY_DIR / 'index.html'}"
            )

        print(f"\n=== 3/3 Deploy naar GitHub Pages branch '{branch}' ===")
        deploy_attempted = True
        _run_deploy(branch)
        print("\n=== Publicatie voltooid ===")
        return 0
    except KeyboardInterrupt:
        print("\nGeannuleerd door de gebruiker.", file=sys.stderr)
        return 130
    except (PublishError, OSError, RuntimeError, ValueError) as exc:
        print(f"\n[FOUT] {exc}", file=sys.stderr)
        if deploy_attempted:
            print(
                "De deploy is gestart; controleer GitHub Pages en de Git-output.",
                file=sys.stderr,
            )
        else:
            print("De deploy is niet gestart.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
