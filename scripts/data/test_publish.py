from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.data import publish


def first_result() -> dict[str, object]:
    return {
        "pull": {"snapshot": "sheet.json"},
        "validation": {"taxonCount": 1},
        "issueCounts": {},
        "reviewItems": 0,
        "reports": {},
    }


class PublishLauncherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.load_patcher = patch.object(publish, "load_suggestions", return_value={})
        self.save_patcher = patch.object(publish, "save_suggestions")
        self.load_patcher.start()
        self.save_patcher.start()

    def tearDown(self) -> None:
        self.save_patcher.stop()
        self.load_patcher.stop()

    def test_cancel_does_not_publish_or_deploy(self) -> None:
        with (
            patch.object(publish, "_check_prerequisites"),
            patch.object(publish, "_prompt", side_effect=["a.xlsx", "c.xlsx", None]),
            patch.object(publish, "run_pipeline", return_value=first_result()) as run_mock,
            patch.object(publish, "_confirm", return_value=False),
            patch.object(publish, "_run_deploy") as deploy_mock,
            redirect_stdout(io.StringIO()),
        ):
            result = publish.main()

        self.assertEqual(result, 0)
        run_mock.assert_called_once()
        deploy_mock.assert_not_called()

    def test_pipeline_failure_stops_before_deploy(self) -> None:
        with (
            patch.object(publish, "_check_prerequisites"),
            patch.object(publish, "_prompt", side_effect=["a.xlsx", "c.xlsx", None]),
            patch.object(publish, "run_pipeline", side_effect=RuntimeError("kapot")),
            patch.object(publish, "_run_deploy") as deploy_mock,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            result = publish.main()

        self.assertEqual(result, 1)
        deploy_mock.assert_not_called()

    def test_confirmed_flow_publishes_builds_then_deploys(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            deploy_dir = Path(temporary)
            (deploy_dir / "index.html").write_text("ok", encoding="utf-8")
            with (
                patch.dict(os.environ, {"DEPLOY_BRANCH": "gh-pages"}),
                patch.object(publish, "_check_prerequisites"),
                patch.object(publish, "_prompt", side_effect=["a.xlsx", "c.xlsx", None]),
                patch.object(publish, "_chrome_binary", return_value=None),
                patch.object(
                    publish,
                    "run_pipeline",
                    side_effect=[first_result(), {"publishStatus": "published"}],
                ) as run_mock,
                patch.object(publish, "_confirm", return_value=True),
                patch.object(publish, "_run_deploy") as deploy_mock,
                patch.object(publish, "DEPLOY_DIR", deploy_dir),
                redirect_stdout(io.StringIO()),
            ):
                result = publish.main()

        self.assertEqual(result, 0)
        self.assertEqual(run_mock.call_count, 2)
        second_call = run_mock.call_args_list[1].kwargs
        self.assertTrue(second_call["publish"])
        self.assertTrue(second_call["confirm_publish"])
        self.assertTrue(second_call["angular_tests"])
        self.assertTrue(second_call["build"])
        deploy_mock.assert_called_once_with("gh-pages")

    def test_deploy_error_masks_git_credentials(self) -> None:
        completed = SimpleNamespace(
            returncode=1,
            stderr="https://user:secret@example.com/repository.git",
            stdout="",
        )
        with (
            patch.object(publish.shutil, "which", return_value="npx"),
            patch.object(publish.subprocess, "run", return_value=completed) as run_mock,
        ):
            with self.assertRaises(publish.PublishError) as context:
                publish._run_deploy("gh-pages")

        command = run_mock.call_args.args[0]
        self.assertEqual(command[-1], "gh-pages")
        self.assertNotIn("secret", str(context.exception))
        self.assertIn("***@", str(context.exception))


class PathSuggestionTests(unittest.TestCase):
    def test_prompt_accepts_default_and_fresh_word(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sheet.json"
            path.write_text("{}", encoding="utf-8")
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("builtins.input", return_value=""),
            ):
                self.assertEqual(
                    publish._prompt("TEST_PATH", "Pad", default=str(path)), str(path)
                )
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("builtins.input", return_value="verse"),
            ):
                self.assertIsNone(
                    publish._prompt(
                        "TEST_PATH",
                        "Pad",
                        required=False,
                        default=str(path),
                        allow_fresh=True,
                    )
                )

    def test_suggestions_roundtrip_and_ignore_missing_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / "paths.json"
            avilist = root / "avilist.xlsx"
            clements = root / "clements.xlsx"
            sheet = root / "sheet.json"
            for path in (avilist, clements, sheet):
                path.write_text("data", encoding="utf-8")
            with patch.object(publish, "CONFIG_FILE", config):
                publish.save_suggestions(str(avilist), str(clements), str(sheet))
                self.assertEqual(
                    publish.load_suggestions(),
                    {
                        "avilist": str(avilist),
                        "clements": str(clements),
                        "sheet": str(sheet),
                    },
                )
                sheet.unlink()
                self.assertNotIn("sheet", publish.load_suggestions())


if __name__ == "__main__":
    unittest.main()
