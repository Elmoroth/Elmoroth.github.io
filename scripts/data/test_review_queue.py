import json
from pathlib import Path
import tempfile
import unittest

from scripts.data.review_queue import build_review_queue, write_review_queue


class ReviewQueueTests(unittest.TestCase):
    def test_review_queue_contains_actions_and_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            validation = {
                "issueCounts": {
                    "avibase-conflict": 1,
                    "duplicate-avibase-id": 1,
                    "missing-parent": 1,
                },
                "issues": [
                    {"code": "avibase-conflict", "sourceRow": 2, "name": "Species"},
                    {"code": "duplicate-avibase-id", "sourceRow": 3, "name": "Duplicate"},
                    {
                        "code": "missing-parent",
                        "sourceRow": 4,
                        "name": "Orphan",
                        "parent": "Missing",
                    },
                ],
            }
            crosswalk = {
                "entries": [
                    {
                        "sourceRow": 2,
                        "taxonId": "custom-1",
                        "name": "Species",
                        "rank": "species",
                        "avibaseId": None,
                        "candidates": [
                            {"source": "avilist", "avibase_id": "avibase-A"},
                            {"source": "clements", "avibase_id": "avibase-B"},
                        ],
                    },
                    {
                        "sourceRow": 3,
                        "taxonId": "custom-2",
                        "name": "Duplicate",
                        "rank": "species",
                        "avibaseId": "avibase-D",
                        "candidates": [],
                    },
                    {
                        "sourceRow": 4,
                        "taxonId": "custom-3",
                        "name": "Orphan",
                        "rank": "species",
                        "avibaseId": "avibase-D",
                        "candidates": [],
                    },
                ]
            }
            taxa = {
                "taxa": [
                    {"taxonId": "custom-1", "sourceParent": "Aves"},
                    {"taxonId": "custom-2", "sourceParent": "Aves"},
                    {"taxonId": "custom-3", "sourceParent": "Missing"},
                ]
            }
            for filename, payload in [
                ("validation.json", validation),
                ("crosswalk.json", crosswalk),
                ("taxa.json", taxa),
            ]:
                (base / filename).write_text(json.dumps(payload), encoding="utf-8")

            queue = build_review_queue(
                base,
                {"avilist": "a.xlsx", "clements": "c.xlsx", "currentSheet": "sheet.json"},
            )
            self.assertEqual(len(queue["items"]), 3)
            conflict = queue["items"][0]
            self.assertEqual(conflict["suggestedAction"], "review-source-priority")
            self.assertEqual(len(conflict["candidates"]), 2)
            duplicate = queue["items"][1]
            self.assertEqual(duplicate["relatedRows"], [4])
            missing = queue["items"][2]
            self.assertEqual(missing["suggestedAction"], "correct-parent-or-add-taxon")

            write_review_queue(queue, base)
            self.assertTrue((base / "review.json").exists())
            self.assertTrue((base / "review.csv").exists())
            self.assertIn("review-source-priority", (base / "review.csv").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
