import unittest
from unittest.mock import patch

from scripts.data.build_dataset import ROOT_ID, build_dataset


def current_row(rank: str, name: str, parent: str = "", category: str = "") -> list[str]:
    row = [""] * 33
    row[0] = rank
    row[2] = parent
    row[3] = name
    row[16] = category
    return row


def export_row(
    rank: str, name: str, avibase_id: str = "", *, avilist: bool = True
) -> list[str]:
    row = [""] * 33
    if avilist:
        row[1] = rank
        row[4] = name
        row[19] = avibase_id
    else:
        row[5] = rank
        row[7] = name
        row[2] = avibase_id
    return row


class BuildDatasetTests(unittest.TestCase):
    def build(
        self,
        current_rows: list[list[str]],
        avilist_rows: list[list[str]],
        clements_rows: list[list[str]],
        max_shard_size: int = 2000,
    ) -> dict[str, object]:
        def fake_read_xlsx(path: str, sheet_name: str) -> list[list[str]]:
            return avilist_rows if "avilist" in str(path) else clements_rows

        with (
            patch(
                "scripts.data.build_dataset.read_xlsx_rows",
                side_effect=fake_read_xlsx,
            ),
            patch("scripts.data.build_dataset.read_json_rows", return_value=current_rows),
        ):
            return build_dataset(
                "avilist.xlsx",
                "clements.xlsx",
                "sheet.json",
                max_shard_size=max_shard_size,
            )

    def test_forward_reference_and_avibase_enrichment(self) -> None:
        header = [""] * 33
        species = current_row("species", "Genus species", "Genus", "LC")
        genus = current_row("genus", "Genus", "Aves")
        result = self.build(
            [header, species, genus],
            [
                ["header"],
                export_row("genus", "Genus"),
                export_row("species", "Genus species", "avibase-A"),
            ],
            [["header"]],
        )

        taxa = result["taxa"]["taxa"]
        species_node = next(node for node in taxa if node["name"] == "Genus species")
        genus_node = next(node for node in taxa if node["name"] == "Genus")
        self.assertEqual(species_node["avibaseId"], "avibase-A")
        self.assertEqual(species_node["parentId"], genus_node["taxonId"])
        self.assertEqual(genus_node["parentId"], ROOT_ID)
        self.assertEqual(species_node["shardId"], genus_node["taxonId"])
        self.assertEqual(genus_node["shardId"], genus_node["taxonId"])
        self.assertEqual(result["summary"]["rootChildren"], 1)

    def test_ambiguous_parent_uses_root_and_reports_issue(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("genus", "Duplicate", "Aves"),
                current_row("genus", "Duplicate", "Aves"),
                current_row("species", "Child", "Duplicate"),
            ],
            [["header"]],
            [["header"]],
        )

        child = next(
            node for node in result["taxa"]["taxa"] if node["name"] == "Child"
        )
        self.assertEqual(child["parentId"], ROOT_ID)
        self.assertIn(
            "ambiguous-parent", result["validation"]["issueCounts"]
        )

    def test_conflicting_avibase_ids_are_not_guessed(self) -> None:
        header = [""] * 33
        result = self.build(
            [header, current_row("species", "Genus species", "Aves")],
            [["header"], export_row("species", "Genus species", "avibase-A")],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-B", avilist=False),
            ],
        )

        node = result["taxa"]["taxa"][1]
        self.assertEqual(node["matchStatus"], "conflict")
        self.assertIsNone(node["avibaseId"])
        self.assertIn("avibase-conflict", result["validation"]["issueCounts"])

    def test_species_conflict_keeps_evidence_for_review(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("species", "Genus species", "Aves"),
                current_row("ssp", "Genus species alpha", "Genus species"),
            ],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-A"),
                export_row("subspecies", "Genus species alpha", "avibase-A1"),
            ],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-B", avilist=False),
                export_row("subspecies", "Genus species beta", "avibase-B1", avilist=False),
            ],
        )

        species = next(
            node for node in result["taxa"]["taxa"] if node["name"] == "Genus species"
        )
        self.assertEqual(species["matchStatus"], "conflict")
        self.assertIsNone(species["avibaseId"])
        self.assertIn("avibase-conflict", result["validation"]["issueCounts"])
        crosswalk_species = next(
            entry
            for entry in result["crosswalk"]["entries"]
            if entry["name"] == "Genus species" and entry["rank"] == "species"
        )
        self.assertEqual(len(crosswalk_species["matchEvidence"]["candidates"]), 2)
        self.assertEqual(
            sum(
                candidate["exact"]
                for candidate in crosswalk_species["matchEvidence"]["candidates"]
            ),
            1,
        )

    def test_group_monotypic_rows_are_subspecies_evidence(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("species", "Genus species", "Aves"),
                current_row(
                    "group (monotypic)", "Genus species alpha", "Genus species"
                ),
            ],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-A"),
                export_row("group (monotypic)", "Genus species alpha", "avibase-A1"),
            ],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-B", avilist=False),
                export_row(
                    "subspecies", "Genus species beta", "avibase-B1", avilist=False
                ),
            ],
        )

        crosswalk_species = next(
            entry
            for entry in result["crosswalk"]["entries"]
            if entry["name"] == "Genus species" and entry["rank"] == "species"
        )
        evidence = crosswalk_species["matchEvidence"]
        self.assertEqual(evidence["currentSubspecies"], ["genus species alpha"])
        avilist = next(c for c in evidence["candidates"] if c["source"] == "avilist")
        self.assertTrue(avilist["exact"])
        self.assertEqual(avilist["missingFromCurrent"], [])

    def test_group_monotypic_matches_export_subspecies(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("species", "Genus species", "Aves"),
                current_row(
                    "group (monotypic)", "Genus species alpha", "Genus species"
                ),
            ],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-A"),
                export_row("subspecies", "Genus species alpha", "avibase-A1"),
            ],
            [["header"]],
        )

        child = next(
            node
            for node in result["taxa"]["taxa"]
            if node["name"] == "Genus species alpha"
        )
        self.assertEqual(child["matchStatus"], "matched")
        self.assertEqual(child["avibaseId"], "avibase-A1")

    def test_checklist_name_columns_drive_source_matching(self) -> None:
        header = [""] * 33
        current = current_row("species", "Current name", "Aves")
        current[6] = "AviList name"
        current[7] = "Clements name"
        result = self.build(
            [header, current],
            [
                ["header"],
                export_row("species", "AviList name", "avibase-A"),
            ],
            [
                ["header"],
                export_row("species", "Clements name", "avibase-B", avilist=False),
            ],
        )

        node = next(
            node for node in result["taxa"]["taxa"] if node["name"] == "Current name"
        )
        self.assertEqual(node["matchStatus"], "conflict")
        self.assertEqual(node["avilistName"], "AviList name")
        self.assertEqual(node["clementsName"], "Clements name")
        entry = next(
            entry
            for entry in result["crosswalk"]["entries"]
            if entry["name"] == "Current name"
        )
        self.assertEqual(
            entry["matchNames"],
            {"avilist": "AviList name", "clements": "Clements name"},
        )

    def test_blank_source_column_does_not_fall_back_to_sheet_name(self) -> None:
        header = [""] * 33
        current = current_row("species", "Genus species", "Aves")
        current[6] = "Genus species"
        result = self.build(
            [header, current],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-A"),
            ],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-B", avilist=False),
            ],
        )

        node = next(
            node for node in result["taxa"]["taxa"] if node["name"] == "Genus species"
        )
        self.assertEqual(node["matchStatus"], "matched")
        self.assertEqual(node["avibaseId"], "avibase-A")
        entry = next(
            entry
            for entry in result["crosswalk"]["entries"]
            if entry["name"] == "Genus species"
        )
        self.assertEqual(entry["matchNames"]["clements"], "")

    def test_evidence_uses_checklist_specific_child_names(self) -> None:
        header = [""] * 33
        species = current_row("species", "Genus species", "Aves")
        species[6] = "Genus species"
        species[7] = "Genus species"
        child = current_row("ssp", "Current species alpha", "Genus species")
        child[6] = "Genus species alpha"
        child[7] = "Genus species alpha"
        result = self.build(
            [header, species, child],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-A"),
                export_row("subspecies", "Genus species alpha", "avibase-A1"),
            ],
            [
                ["header"],
                export_row("species", "Genus species", "avibase-B", avilist=False),
                export_row(
                    "subspecies", "Genus species beta", "avibase-B1", avilist=False
                ),
            ],
        )

        entry = next(
            entry
            for entry in result["crosswalk"]["entries"]
            if entry["name"] == "Genus species" and entry["rank"] == "species"
        )
        evidence = entry["matchEvidence"]
        self.assertEqual(evidence["currentSubspecies"], ["current species alpha"])
        self.assertEqual(
            evidence["currentBySource"]["avilist"], ["genus species alpha"]
        )
        avilist = next(c for c in evidence["candidates"] if c["source"] == "avilist")
        self.assertTrue(avilist["exact"])

    def test_missing_nominate_subspecies_is_reported(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("species", "Genus alpha", "Aves"),
                current_row("ssp", "Genus alpha beta", "Genus alpha"),
            ],
            [["header"]],
            [["header"]],
        )

        issues = [
            issue
            for issue in result["validation"]["issues"]
            if issue["code"] == "missing-nominate-subspecies"
        ]
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["sourceRow"], 2)
        self.assertIn("Genus alpha alpha", issues[0]["message"])

    def test_nominate_group_and_custom_exceptions_are_not_reported(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("species", "Genus alpha", "Aves"),
                current_row(
                    "group (monotypic)", "Genus alpha alpha", "Genus alpha"
                ),
                current_row("species", "Genus beta", "Aves"),
                current_row(
                    "ssp", "Genus beta [undescribed form]", "Genus beta"
                ),
                current_row("species", "Genus gamma", "Aves"),
            ],
            [["header"]],
            [["header"]],
        )

        self.assertNotIn(
            "missing-nominate-subspecies", result["validation"]["issueCounts"]
        )

    def test_name_ending_mismatch_is_reported(self) -> None:
        header = [""] * 33
        current = current_row("species", "Chloephaga melanopterus", "Aves")
        current[6] = "Chloephaga melanoptera"
        current[7] = "Chloephaga melanopterus"
        result = self.build(
            [header, current], [["header"]], [["header"]]
        )

        issues = [
            issue
            for issue in result["validation"]["issues"]
            if issue["code"] == "name-ending-mismatch"
        ]
        self.assertEqual(len(issues), 1)
        self.assertIn("us vs a", issues[0]["message"])

    def test_cycle_is_broken_and_reported(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("genus", "A", "B"),
                current_row("genus", "B", "A"),
            ],
            [["header"]],
            [["header"]],
        )

        self.assertIn("cycle", result["validation"]["issueCounts"])
        for node in result["taxa"]["taxa"]:
            self.assertNotEqual(node["taxonId"], node["parentId"])

    def test_oversized_intermediate_nodes_get_singleton_shards(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("genus", "A", "Aves"),
                current_row("genus", "B", "A"),
                current_row("species", "C", "B"),
            ],
            [["header"]],
            [["header"]],
            max_shard_size=1,
        )

        taxa = result["taxa"]["taxa"]
        by_name = {node["name"]: node for node in taxa}
        self.assertEqual(by_name["A"]["shardId"], by_name["A"]["taxonId"])
        self.assertEqual(by_name["B"]["shardId"], by_name["B"]["taxonId"])
        self.assertEqual(by_name["C"]["shardId"], by_name["C"]["taxonId"])
        self.assertEqual(result["summary"]["maxShardSize"], 1)
        self.assertEqual(
            sum(entry["taxonCount"] for entry in result["clades"]["entries"]),
            len(taxa) - 1,
        )


if __name__ == "__main__":
    unittest.main()
