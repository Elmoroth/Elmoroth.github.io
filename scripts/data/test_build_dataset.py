import unittest
from unittest.mock import patch

from scripts.data.build_dataset import ROOT_ID, build_dataset, write_dataset


def current_row(
    rank: str,
    name: str,
    parent: str = "",
    category: str = "",
    range_description: str = "",
) -> list[str]:
    row = [""] * 33
    row[0] = rank
    row[2] = parent
    row[3] = name
    row[16] = category
    row[27] = range_description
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

    def test_range_lines_include_ssp_and_monotypic_groups(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row(
                    "species", "Genus species", "Aves", "LC", "Species range"
                ),
                current_row(
                    "ssp",
                    "Genus species alpha",
                    "Genus species",
                    range_description="Alpha range",
                ),
                current_row(
                    "group (monotypic)",
                    "Genus species beta",
                    "Genus species",
                    range_description="Beta range",
                ),
                current_row(
                    "group (polytypic)",
                    "Genus species group",
                    "Genus species",
                    range_description="Polytypic range",
                ),
            ],
            [["header"]],
            [["header"]],
        )

        species = next(
            node
            for node in result["taxa"]["taxa"]
            if node["name"] == "Genus species"
        )
        self.assertEqual(
            species["rangeDescriptionLines"],
            [
                {"text": "Species range"},
                {"name": "Genus species alpha", "text": "Alpha range"},
                {"name": "Genus species beta", "text": "Beta range"},
            ],
        )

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
            len(taxa),
        )

    def test_family_shards_structure_and_precomputed_counts(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("Family", "Family A", "Aves"),
                current_row("genus", "Genus A", "Family A"),
                current_row("species", "Genus A extant", "Genus A", "LC"),
                current_row("species", "Genus A extinct", "Genus A", "EX"),
                current_row("species", "Genus A fossil", "Genus A", "FO"),
            ],
            [["header"]],
            [["header"]],
        )

        taxa = result["taxa"]["taxa"]
        by_name = {node["name"]: node for node in taxa}
        family_id = by_name["Family A"]["taxonId"]
        for name in ("Family A", "Genus A", "Genus A extant", "Genus A extinct", "Genus A fossil"):
            self.assertEqual(by_name[name]["shardId"], family_id)
            self.assertEqual(by_name[name]["familyId"], family_id)

        self.assertEqual(by_name["Family A"]["countExtant"], 1)
        self.assertEqual(by_name["Family A"]["countExtinct"], 1)
        self.assertEqual(by_name["Family A"]["countFossil"], 1)
        self.assertEqual(by_name["Aves"]["countExtant"], 1)

        structure_by_name = {
            node["name"]: node for node in result["structure"]["taxa"]
        }
        self.assertEqual(structure_by_name["Family A"]["countFossil"], 1)
        self.assertEqual(structure_by_name["Family A"]["familyId"], family_id)

        shard_ids = {entry["shardId"] for entry in result["clades"]["entries"]}
        self.assertIn(ROOT_ID, shard_ids)
        self.assertTrue(all(node["shardId"] in shard_ids for node in taxa))

    def test_large_family_is_split_without_losing_family_id(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("family", "Family A", "Aves"),
                current_row("genus", "Genus A", "Family A"),
                current_row("species", "Genus A one", "Genus A"),
                current_row("species", "Genus A two", "Genus A"),
            ],
            [["header"]],
            [["header"]],
            max_shard_size=3,
        )

        by_name = {node["name"]: node for node in result["taxa"]["taxa"]}
        family_id = by_name["Family A"]["taxonId"]
        genus_id = by_name["Genus A"]["taxonId"]
        entries = {entry["shardId"]: entry for entry in result["clades"]["entries"]}
        self.assertEqual(entries[family_id]["taxonCount"], 1)
        self.assertEqual(entries[genus_id]["taxonCount"], 3)
        self.assertEqual(by_name["Genus A"]["shardId"], genus_id)
        self.assertEqual(by_name["Genus A one"]["shardId"], genus_id)
        self.assertEqual(by_name["Genus A two"]["shardId"], genus_id)
        self.assertEqual(by_name["Genus A one"]["familyId"], family_id)

    def test_higher_clade_does_not_absorb_family_shard(self) -> None:
        header = [""] * 33
        result = self.build(
            [
                header,
                current_row("order", "Order A", "Aves"),
                current_row("family", "Family A", "Order A"),
                current_row("genus", "Genus A", "Family A"),
                current_row("species", "Genus A species", "Genus A"),
            ],
            [["header"]],
            [["header"]],
        )

        by_name = {node["name"]: node for node in result["taxa"]["taxa"]}
        entries = {entry["shardId"]: entry for entry in result["clades"]["entries"]}
        order_id = by_name["Order A"]["taxonId"]
        family_id = by_name["Family A"]["taxonId"]
        self.assertEqual(entries[order_id]["taxonCount"], 1)
        self.assertEqual(entries[family_id]["taxonCount"], 3)
        self.assertNotEqual(by_name["Family A"]["shardId"], order_id)

    def test_structure_contains_filter_metadata(self) -> None:
        fossil = current_row("species", "Species A", "Aves", "FO")
        fossil[17] = "X"
        result = self.build(
            [[""] * 33, fossil],
            [["header"]],
            [["header"]],
        )
        species = next(
            node for node in result["structure"]["taxa"] if node["name"] == "Species A"
        )
        self.assertEqual(species["category"], "FO")
        self.assertEqual(species["epochMask"], 1)

    def test_write_dataset_outputs_structure_and_root_shard(self) -> None:
        import json
        import tempfile
        from pathlib import Path

        result = self.build(
            [
                [""] * 33,
                current_row("family", "Family A", "Aves"),
                current_row("species", "Species A", "Family A"),
            ],
            [["header"]],
            [["header"]],
        )
        with tempfile.TemporaryDirectory() as directory:
            write_dataset(result, directory)
            output = Path(directory)
            structure = json.loads((output / "structure.json").read_text(encoding="utf-8"))
            manifest = json.loads(
                (output / "clades" / "index.json").read_text(encoding="utf-8")
            )
            self.assertEqual(structure["rootId"], ROOT_ID)
            self.assertTrue((output / "clades" / "root-aves.json").exists())
            self.assertIn(ROOT_ID, {entry["shardId"] for entry in manifest["entries"]})
            root_entry = next(entry for entry in manifest["entries"] if entry["shardId"] == ROOT_ID)
            self.assertEqual(
                root_entry["bytes"],
                (output / "clades" / "root-aves.json").stat().st_size,
            )


if __name__ == "__main__":
    unittest.main()
