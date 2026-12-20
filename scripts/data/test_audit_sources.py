import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.data.audit_sources import (
    audit,
    avilist_subspecies_coverage,
    build_name_index,
    clements_group_coverage,
    clements_name_audit,
    matching_ids,
    missing_from_both_exports,
    name_ending_audit,
    normalize_name,
    source_summary,
    select_worksheet_name,
)


def make_row(
    *,
    rank: str = "species",
    name: str = "Genus species",
    avibase_id: str = "",
    rank_column: int = 1,
    name_column: int = 4,
    id_column: int = 19,
) -> list[str]:
    row = [""] * 33
    row[rank_column] = rank
    row[name_column] = name
    row[id_column] = avibase_id
    return row


class AuditSourcesTests(unittest.TestCase):
    def test_worksheet_selection_supports_future_versions_and_rejects_ambiguity(self) -> None:
        self.assertEqual(
            select_worksheet_name(["AviList v2027"], "AviList"), "AviList v2027"
        )
        self.assertEqual(
            select_worksheet_name(["AviList v2026", "Other"], "AviList v2026"),
            "AviList v2026",
        )
        with self.assertRaisesRegex(ValueError, "Multiple worksheets"):
            select_worksheet_name(["AviList v2026", "AviList v2027"], "AviList")
        with self.assertRaisesRegex(ValueError, "not found"):
            select_worksheet_name(["Clements v2027"], "AviList")

    def test_normalize_name_handles_whitespace_and_case(self) -> None:
        self.assertEqual(normalize_name("  Genus   SPECIES "), "genus species")

    def test_matching_ids_uses_normalized_name(self) -> None:
        rows = [
            ["header"],
            make_row(avibase_id="avibase-TEST"),
        ]
        index = build_name_index(rows, name_column=4, id_column=19, rank_column=1)
        self.assertEqual(
            matching_ids(index, " Genus   species "), {"avibase-TEST"}
        )

    def test_source_summary_counts_only_monotypic_groups_as_subspecies(self) -> None:
        rows = [
            ["header"],
            make_row(
                rank="group (monotypic)",
                name="Genus species alpha",
                avibase_id="avibase-A",
            ),
            make_row(
                rank="group (polytypic)",
                name="Genus species [alpha Group]",
                avibase_id="avibase-B",
            ),
        ]

        summary = source_summary(rows, name_column=4, id_column=19, rank_column=1)
        self.assertEqual(summary["species_and_subspecies"], 1)
        self.assertEqual(summary["species_and_subspecies_with_avibase_id"], 1)

    def test_audit_matches_fossils_and_reports_unmatched(self) -> None:
        avilist_rows = [
            ["header"],
            make_row(avibase_id="avibase-A"),
        ]
        clements_rows = [
            ["header"],
            make_row(
                rank_column=5,
                name_column=7,
                id_column=2,
                avibase_id="avibase-B",
            ),
        ]
        header = [""] * 33
        fossil = [""] * 33
        fossil[0] = "species"
        fossil[2] = "Aves"
        fossil[3] = "Genus species"
        fossil[16] = "FO"
        unknown = fossil.copy()
        unknown[3] = "Unknown fossil"

        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / "sheet.json"
            snapshot.write_text(
                json.dumps({"values": [header, fossil, unknown]}),
                encoding="utf-8",
            )

            def fake_read_xlsx(path: str, sheet_name: str) -> list[list[str]]:
                return avilist_rows if "avilist" in str(path) else clements_rows

            with patch(
                "scripts.data.audit_sources.read_xlsx_rows",
                side_effect=fake_read_xlsx,
            ):
                report = audit("avilist.xlsx", "clements.xlsx", snapshot)

        self.assertEqual(report["fossils"]["total"], 2)
        self.assertEqual(report["sources"]["avilist"]["ranks"], {"species": 1})
        self.assertEqual(report["fossils"]["match_counts"]["both"], 1)
        self.assertEqual(report["fossils"]["match_counts"]["none"], 1)
        self.assertEqual(
            report["fossils"]["unmatched_examples"][0]["name"],
            "Unknown fossil",
        )

    def test_audit_uses_checklist_names_for_fossils(self) -> None:
        avilist_rows = [
            ["header"],
            make_row(name="AviList name", avibase_id="avibase-A"),
        ]
        clements_rows = [
            ["header"],
            make_row(
                rank_column=5,
                name_column=7,
                id_column=2,
                name="Clements name",
                avibase_id="avibase-B",
            ),
        ]
        header = [""] * 33
        fossil = [""] * 33
        fossil[0] = "species"
        fossil[3] = "Current fossil"
        fossil[6] = "AviList name"
        fossil[7] = "Clements name"
        fossil[16] = "FO"

        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / "sheet.json"
            snapshot.write_text(
                json.dumps({"values": [header, fossil]}), encoding="utf-8"
            )

            def fake_read_xlsx(path: str, sheet_name: str) -> list[list[str]]:
                return avilist_rows if "avilist" in str(path) else clements_rows

            with patch(
                "scripts.data.audit_sources.read_xlsx_rows",
                side_effect=fake_read_xlsx,
            ):
                report = audit("avilist.xlsx", "clements.xlsx", snapshot)

        self.assertEqual(report["fossils"]["match_counts"]["both"], 1)

    def test_clements_name_audit_distinguishes_missing_from_likely_outdated(self) -> None:
        header = [""] * 33

        def sheet_row(name: str, avilist_name: str = "", clements_name: str = ""):
            row = make_row(
                rank="species", name=name, rank_column=0, name_column=3
            )
            row[6] = avilist_name
            row[7] = clements_name
            return row

        current_rows = [
            header,
            sheet_row("Current species", "Current species", "Current species"),
            sheet_row("Old species", "Old species", "Old clements name"),
            sheet_row("Unknown species", "", "Unknown clements name"),
            sheet_row("Blank species"),
        ]
        clements_rows = [
            ["header"],
            make_row(
                rank="species",
                name="Current species",
                rank_column=5,
                name_column=7,
                id_column=2,
            ),
            make_row(
                rank="species",
                name="Old species",
                avibase_id="avibase-B",
                rank_column=5,
                name_column=7,
                id_column=2,
            ),
        ]

        report = clements_name_audit(current_rows, clements_rows)
        self.assertEqual(report["checked"], 3)
        self.assertEqual(report["notFoundCount"], 2)
        self.assertEqual(report["likelyOutdatedCount"], 1)
        self.assertEqual(
            [item["sourceRow"] for item in report["notFound"]], [3, 4]
        )
        self.assertTrue(report["notFound"][0]["likelyOutdated"])
        self.assertFalse(report["notFound"][1]["likelyOutdated"])

    def test_missing_from_both_exports_flags_taxon_and_skips_fossils(self) -> None:
        header = [""] * 33

        def sheet_row(name: str, *, fossil: bool = False) -> list[str]:
            row = make_row(
                rank="ssp", name=name, rank_column=0, name_column=3
            )
            row[6] = name
            row[7] = name
            if fossil:
                row[16] = "FO"
            return row

        current_rows = [
            header,
            sheet_row("Cacomantis variolosus oreophilus"),
            sheet_row("Cacomantis variolosus infaustus"),
            sheet_row("Genus [undescribed form]"),
            sheet_row("Extinct fossil", fossil=True),
        ]
        avilist_rows = [
            ["header"],
            make_row(name="Cacomantis variolosus infaustus"),
        ]
        clements_rows = [
            ["header"],
            make_row(
                name="Cacomantis variolosus infaustus",
                rank_column=5,
                name_column=7,
                id_column=2,
            ),
        ]

        report = missing_from_both_exports(
            current_rows, avilist_rows, clements_rows
        )
        self.assertEqual(report["count"], 1)
        self.assertEqual(report["items"][0]["sourceRow"], 2)
        self.assertEqual(
            report["items"][0]["name"], "Cacomantis variolosus oreophilus"
        )

    def test_name_ending_audit_detects_only_ending_differences(self) -> None:
        header = [""] * 33

        def row(d: str, g: str = "", h: str = "") -> list[str]:
            result = make_row(rank="species", name=d, rank_column=0, name_column=3)
            result[6] = g
            result[7] = h
            return result

        current_rows = [
            header,
            row(
                "Chloephaga melanopterus",
                "Chloephaga melanoptera",
                "Chloephaga melanopterus",
            ),
            row("Columba larvata", "Aplopelia larvata", "Columba larvata"),
            row(
                "Tauraco macrorhynchus macrorhyncha",
                "Tauraco macrorhynchus macrorhynchus",
                "Tauraco macrorhynchus macrorhynchus",
            ),
            row("Genus alpha", "Genus alpha", "Genus beta"),
        ]

        report = name_ending_audit(current_rows)
        self.assertEqual(report["checked"], 4)
        self.assertEqual(report["mismatchCount"], 2)
        self.assertEqual(
            [item["sourceRow"] for item in report["items"]], [2, 4]
        )
        self.assertTrue(
            any(
                mismatch["columns"] == ["D", "G"]
                for mismatch in report["items"][0]["mismatches"]
            )
        )

    def test_avilist_subspecies_coverage_checks_names_fallback_and_rank(self) -> None:
        header = [""] * 33

        def sheet_row(rank: str, name: str, g: str = "", h: str = "") -> list[str]:
            row = make_row(rank=rank, name=name, rank_column=0, name_column=3)
            row[6] = g
            row[7] = h
            return row

        current_rows = [
            header,
            sheet_row("ssp", "Canonical alpha", "Genus species alpha"),
            sheet_row("ssp", "Genus species beta"),
            sheet_row("ssp", "Genus species delta", h="Clements delta"),
            sheet_row("species", "Genus species epsilon", "Genus species epsilon"),
        ]
        avilist_rows = [
            ["header"],
            make_row(rank="subspecies", name="Genus species alpha"),
            make_row(rank="subspecies", name="Genus species beta"),
            make_row(rank="subspecies", name="Genus species delta"),
            make_row(rank="subspecies", name="Genus species epsilon"),
            make_row(rank="subspecies", name="Genus species missing"),
        ]

        report = avilist_subspecies_coverage(current_rows, avilist_rows)

        self.assertEqual(report["checked"], 5)
        self.assertEqual(report["covered"], 2)
        self.assertEqual(report["missingCount"], 3)
        self.assertEqual(report["matchCounts"], {"direct-name": 2})
        self.assertEqual(
            {item["name"]: item["reason"] for item in report["missing"]},
            {
                "Genus species delta": "not-in-sheet",
                "Genus species epsilon": "rank-mismatch",
                "Genus species missing": "not-in-sheet",
            },
        )

    def test_clements_group_coverage_checks_both_group_ranks_and_members(self) -> None:
        header = [""] * 33

        def sheet_row(rank: str, name: str, g: str = "", h: str = "") -> list[str]:
            row = make_row(rank=rank, name=name, rank_column=0, name_column=3)
            row[6] = g
            row[7] = h
            return row

        def clements_row(rank: str, name: str) -> list[str]:
            return make_row(
                rank=rank,
                name=name,
                rank_column=5,
                name_column=7,
                id_column=2,
            )

        current_rows = [
            header,
            sheet_row("group (monotypic)", "Canonical alpha", h="Genus species alpha"),
            sheet_row("group (polytypic)", "English beta/gamma group"),
            sheet_row("ssp", "Genus species beta", h="Genus species beta"),
            sheet_row("ssp", "Genus species gamma", h="Genus species gamma"),
            sheet_row(
                "group (polytypic)", "Canonical delta", h="Genus species delta Group"
            ),
        ]
        clements_rows = [
            ["header"],
            clements_row("group (monotypic)", "Genus species alpha"),
            clements_row("group (polytypic)", "Genus species [beta/gamma Group]"),
            clements_row("subspecies", "Genus species beta"),
            clements_row("subspecies", "Genus species gamma"),
            clements_row("group (polytypic)", "Genus species delta Group"),
            clements_row("group (monotypic)", "Genus species missing mono"),
            clements_row("group (polytypic)", "Genus species missing Group"),
            clements_row("subspecies", "Genus species missing child"),
        ]

        report = clements_group_coverage(current_rows, clements_rows)

        self.assertEqual(report["checked"], 5)
        self.assertEqual(report["covered"], 3)
        self.assertEqual(report["missingCount"], 2)
        self.assertEqual(
            report["matchCounts"], {"direct-name": 2, "member-set": 1}
        )
        self.assertEqual(
            [item["sourceRow"] for item in report["missing"]], [7, 8]
        )
        self.assertEqual(
            report["missing"][1]["members"], ["Genus species missing child"]
        )

    def test_polytypic_group_members_stop_at_next_monotypic_group(self) -> None:
        header = [""] * 33

        def sheet_row(rank: str, name: str) -> list[str]:
            row = make_row(rank=rank, name=name, rank_column=0, name_column=3)
            row[7] = name
            return row

        def clements_row(rank: str, name: str) -> list[str]:
            return make_row(
                rank=rank,
                name=name,
                rank_column=5,
                name_column=7,
                id_column=2,
            )

        current_rows = [
            header,
            sheet_row("group (polytypic)", "English group"),
            sheet_row("ssp", "Genus species alpha"),
            sheet_row("group (monotypic)", "Genus species beta"),
            sheet_row("ssp", "Genus species gamma"),
        ]
        clements_rows = [
            ["header"],
            clements_row("group (polytypic)", "Genus species group"),
            clements_row("subspecies", "Genus species alpha"),
            clements_row("group (monotypic)", "Genus species beta"),
            clements_row("subspecies", "Genus species gamma"),
        ]

        report = clements_group_coverage(current_rows, clements_rows)

        self.assertEqual(report["checked"], 2)
        self.assertEqual(report["covered"], 2)
        self.assertEqual(report["missingCount"], 0)
        self.assertEqual(
            report["matchCounts"], {"direct-name": 1, "member-set": 1}
        )


if __name__ == "__main__":
    unittest.main()
