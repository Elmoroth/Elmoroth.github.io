import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.data.pipeline import (
    PROVENANCE_FILE,
    file_record,
    preflight,
    publish_dataset,
    run_pipeline,
    validate_dataset,
    write_provenance,
)
from scripts.data.pull_and_check import run_command


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def make_dataset(directory: Path, shard_filename: str, taxon_name: str) -> None:
    root = {
        "taxonId": "root-aves",
        "parentId": None,
        "rank": "Class",
        "name": "Aves",
        "shardId": "root-aves",
    }
    taxon = {
        "taxonId": "taxon-1",
        "parentId": "root-aves",
        "rank": "species",
        "name": taxon_name,
        "shardId": "root-aves",
    }
    taxa = [root, taxon]
    write_json(directory / "taxa.json", {"version": 1, "taxa": taxa})
    write_json(
        directory / "structure.json",
        {"version": 1, "rootId": "root-aves", "taxa": taxa},
    )
    write_json(directory / "crosswalk.json", {"version": 1, "entries": []})
    write_json(directory / "summary.json", {"taxonCount": 2})
    write_json(directory / "validation.json", {"issues": [], "issueCounts": {}})
    write_json(
        directory / "clades" / "index.json",
        {"version": 1, "entries": [{"shardId": "root-aves", "file": shard_filename}]},
    )
    write_json(
        directory / "clades" / shard_filename,
        {"version": 1, "rootId": "root-aves", "taxa": taxa},
    )


def make_inputs(directory: Path) -> dict[str, Path]:
    inputs = {}
    for name in ("avilist", "clements", "sheet"):
        path = directory / f"{name}.input"
        path.write_text(name, encoding="utf-8")
        inputs[name] = path
    return inputs


def make_preflight_inputs(directory: Path) -> tuple[Path, Path, Path]:
    avilist = directory / "avilist.xlsx"
    clements = directory / "clements.xlsx"
    sheet = directory / "sheet.json"
    avilist.write_bytes(b"dummy")
    clements.write_bytes(b"dummy")
    write_json(sheet, {"values": [["header"]]})
    return avilist, clements, sheet


def preflight_kwargs(
    avilist: Path, clements: Path, sheet: Path, output: Path
) -> dict[str, object]:
    return {
        "avilist": str(avilist),
        "clements": str(clements),
        "sheet": sheet,
        "environment": None,
        "output_dir": output,
        "publish": False,
        "angular_tests": False,
        "build": False,
        "chrome_bin": None,
    }


class PipelineTests(unittest.TestCase):
    def test_provenance_and_validation_use_content_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dataset = root / "dataset"
            make_dataset(dataset, "root-aves.json", "Taxon")
            inputs = make_inputs(root)

            manifest = write_provenance(dataset, inputs)
            result = validate_dataset(dataset, require_provenance=True)

            self.assertEqual(result["provenance"], "valid")
            self.assertEqual(result["taxonCount"], 2)
            self.assertEqual(
                manifest["inputs"]["sheet"], file_record(inputs["sheet"])
            )
            self.assertNotIn(str(inputs["sheet"]), json.dumps(manifest))
            self.assertTrue((dataset / PROVENANCE_FILE).is_file())

    def test_provenance_detects_changed_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dataset = root / "dataset"
            make_dataset(dataset, "root-aves.json", "Taxon")
            write_provenance(dataset, make_inputs(root))
            structure_path = dataset / "structure.json"
            structure = json.loads(structure_path.read_text(encoding="utf-8"))
            structure["taxa"][1]["name"] = "Changed"
            write_json(structure_path, structure)

            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                validate_dataset(dataset, require_provenance=True)

    def test_publish_preserves_unrelated_files_and_removes_old_shard(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            target = root / "target"
            make_dataset(source, "new.json", "New")
            make_dataset(target, "old.json", "Old")
            (target / "keep.txt").write_text("keep", encoding="utf-8")
            write_provenance(source, make_inputs(root))

            result = publish_dataset(source, target)

            self.assertEqual(result["provenance"], "valid")
            self.assertEqual((target / "keep.txt").read_text(encoding="utf-8"), "keep")
            self.assertTrue((target / "clades" / "new.json").is_file())
            self.assertFalse((target / "clades" / "old.json").exists())
            self.assertEqual(
                json.loads((target / "structure.json").read_text(encoding="utf-8"))["taxa"][1]["name"],
                "New",
            )

    def test_validation_requires_provenance_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            dataset = Path(temporary) / "dataset"
            make_dataset(dataset, "root-aves.json", "Taxon")
            with self.assertRaisesRegex(ValueError, "Missing pipeline-manifest"):
                validate_dataset(dataset, require_provenance=True)

    def test_preflight_rejects_invalid_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            avilist, clements, sheet = make_preflight_inputs(root)
            sheet.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "values"):
                preflight(**preflight_kwargs(avilist, clements, sheet, root / "out"))
            sheet.write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Ongeldige JSON"):
                preflight(**preflight_kwargs(avilist, clements, sheet, root / "out"))

    def test_preflight_rejects_output_inside_assets(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            avilist, clements, sheet = make_preflight_inputs(root)
            assets = root / "assets"
            assets.mkdir()
            with patch("scripts.data.pipeline.DEFAULT_ASSET_DIR", assets):
                with self.assertRaisesRegex(ValueError, "overlappen"):
                    preflight(
                        **preflight_kwargs(avilist, clements, sheet, assets / "out")
                    )

    def test_publish_requires_yes_and_confirms_publication(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            avilist, clements, sheet = make_preflight_inputs(root)
            assets = root / "assets"
            assets.mkdir()
            with (
                patch("scripts.data.pipeline.DEFAULT_ASSET_DIR", assets),
                patch("scripts.data.pipeline.run_checks", return_value={}) as checks_mock,
                patch(
                    "scripts.data.pipeline.write_provenance",
                    return_value={"datasetId": "abc"},
                ),
                patch("scripts.data.pipeline.validate_dataset", return_value={}),
                patch("scripts.data.pipeline.publish_dataset") as publish_mock,
            ):
                result = run_pipeline(
                    avilist=str(avilist),
                    clements=str(clements),
                    sheet=sheet,
                    output_dir=root / "out",
                    avilist_sheet="AviList v2027",
                    clements_sheet="Clements v2027",
                    publish=True,
                    run_python_tests=False,
                )
                publish_mock.assert_not_called()
                self.assertEqual(result["publishStatus"], "dry-run")
                self.assertIsNone(result["published"])
                self.assertEqual(
                    checks_mock.call_args.kwargs["avilist_sheet"], "AviList v2027"
                )
                self.assertEqual(
                    checks_mock.call_args.kwargs["clements_sheet"], "Clements v2027"
                )

                publish_mock.return_value = {"assetDir": str(assets)}
                confirmed = run_pipeline(
                    avilist=str(avilist),
                    clements=str(clements),
                    sheet=sheet,
                    output_dir=root / "out",
                    publish=True,
                    confirm_publish=True,
                    run_python_tests=False,
                )
                publish_mock.assert_called_once()
                self.assertEqual(confirmed["publishStatus"], "published")

    def test_yes_without_publish_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            avilist, clements, sheet = make_preflight_inputs(root)
            with self.assertRaisesRegex(ValueError, "--yes"):
                run_pipeline(
                    avilist=str(avilist),
                    clements=str(clements),
                    sheet=sheet,
                    output_dir=root / "out",
                    confirm_publish=True,
                    run_python_tests=False,
                )

    def test_command_error_contains_useful_context(self) -> None:
        completed = SimpleNamespace(returncode=2, stderr="eerste\\ntweede", stdout="")
        with patch("scripts.data.pull_and_check.subprocess.run", return_value=completed):
            with self.assertRaises(RuntimeError) as context:
                run_command(["python", "-m", "example"])
        self.assertIn("exit 2", str(context.exception))
        self.assertIn("eerste", str(context.exception))
        self.assertIn("tweede", str(context.exception))


if __name__ == "__main__":
    unittest.main()
