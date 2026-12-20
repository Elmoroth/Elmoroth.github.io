import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.data.pull_and_check import extract_species_url, pull_snapshot


class PullAndCheckTests(unittest.TestCase):
    def test_extract_species_url_accepts_only_google_sheets(self) -> None:
        url = "https://sheets.googleapis.com/v4/spreadsheets/example/values/Main?alt=json&key=SECRET"
        self.assertEqual(
            extract_species_url(f"speciesApiUrl: '{url}'"),
            url,
        )
        with self.assertRaises(ValueError):
            extract_species_url("speciesApiUrl: 'https://example.com/sheet'")

    def test_pull_snapshot_writes_valid_json(self) -> None:
        payload = json.dumps({"values": [["A", "B"], ["1", "2"]]}).encode()
        url = "https://sheets.googleapis.com/v4/spreadsheets/example/values/Main?key=SECRET"

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def read(self):
                return payload

        with tempfile.TemporaryDirectory() as directory:
            environment = Path(directory) / "environment.ts"
            environment.write_text(f"speciesApiUrl: '{url}'", encoding="utf-8")
            destination = Path(directory) / "snapshot.json"
            with patch(
                "scripts.data.pull_and_check.urlopen", return_value=Response()
            ):
                result = pull_snapshot(environment, destination, timeout=1)

            self.assertEqual(result["rowsIncludingHeader"], 2)
            self.assertEqual(destination.read_bytes(), payload)

    def test_pull_error_does_not_expose_credentials(self) -> None:
        url = "https://sheets.googleapis.com/v4/spreadsheets/example/values/Main?key=SECRET"
        with tempfile.TemporaryDirectory() as directory:
            environment = Path(directory) / "environment.ts"
            environment.write_text(f"speciesApiUrl: '{url}'", encoding="utf-8")
            with patch(
                "scripts.data.pull_and_check.urlopen",
                side_effect=OSError(f"failed to open {url}"),
            ):
                with self.assertRaises(RuntimeError) as context:
                    pull_snapshot(environment, Path(directory) / "snapshot.json")
            self.assertNotIn("SECRET", str(context.exception))


if __name__ == "__main__":
    unittest.main()
