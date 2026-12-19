#!/usr/bin/env python3
"""Audit AviList/Clements exports and a local Google Sheet snapshot.

Only the Python standard library is used. No network access or API key is needed.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile
import json
import unicodedata
import xml.etree.ElementTree as ET

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def column_number(reference: str) -> int:
    number = 0
    for char in "".join(char for char in reference if char.isalpha()):
        number = number * 26 + ord(char.upper()) - 64
    return number


def read_xlsx_rows(path: str | Path, sheet_name: str) -> list[list[str]]:
    """Read one worksheet from an XLSX file using only the standard library."""
    with ZipFile(path) as archive:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared_strings = [
                "".join(item.itertext()) for item in root.findall("m:si", NS)
            ]

        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        relationship_map = {
            relationship.attrib["Id"]: relationship.attrib["Target"]
            for relationship in relationships
        }

        target = None
        available = []
        for sheet in workbook.findall(".//m:sheets/m:sheet", NS):
            name = sheet.attrib["name"]
            available.append(name)
            if name == sheet_name:
                relationship_id = sheet.attrib["{" + NS["r"] + "}id"]
                target = relationship_map[relationship_id]
                break

        if target is None:
            raise ValueError(
                f"Sheet {sheet_name!r} not found in {path}; available: {available}"
            )

        if target.startswith("/"):
            target = target.lstrip("/")
        elif not target.startswith("xl/"):
            target = "xl/" + target

        root = ET.fromstring(archive.read(target))
        result: list[list[str]] = []
        for row in root.findall(".//m:sheetData/m:row", NS):
            values: dict[int, str] = {}
            for cell_element in row.findall("m:c", NS):
                cell_type = cell_element.attrib.get("t")
                if cell_type == "inlineStr":
                    value = "".join(cell_element.itertext())
                else:
                    value_element = cell_element.find("m:v", NS)
                    value = "" if value_element is None else (value_element.text or "")
                    if cell_type == "s" and value:
                        value = shared_strings[int(value)]
                values[column_number(cell_element.attrib.get("r", ""))] = value
            if values:
                result.append(
                    [values.get(index, "") for index in range(1, max(values) + 1)]
                )
        return result


def read_json_rows(path: str | Path) -> list[list[object]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload.get("values", [])
    if not isinstance(rows, list):
        raise ValueError(f"No values array found in {path}")
    return rows


def cell(row: list[object], index: int | None) -> str:
    if index is None or index >= len(row) or row[index] is None:
        return ""
    return str(row[index]).strip()


def normalize_name(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.replace("’", "'").replace("‘", "'").casefold()
    return " ".join(text.split())


def loose_name(value: object) -> str:
    return "".join(char for char in normalize_name(value) if char.isalnum())


def build_name_index(
    rows: list[list[object]], name_column: int, id_column: int, rank_column: int = 0
) -> dict[str, dict[str, list[dict[str, str]]]]:
    exact: dict[str, list[dict[str, str]]] = defaultdict(list)
    loose: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows[1:]:
        name = cell(row, name_column)
        if not name:
            continue
        item = {
            "avibase_id": cell(row, id_column),
            "rank": cell(row, rank_column),
        }
        exact[normalize_name(name)].append(item)
        loose[loose_name(name)].append(item)
    return {"exact": exact, "loose": loose}


def matching_ids(index: dict[str, dict[str, list[dict[str, str]]]], name: str) -> set[str]:
    items = list(index["exact"].get(normalize_name(name), []))
    items += index["loose"].get(loose_name(name), [])
    return {item["avibase_id"] for item in items if item["avibase_id"]}


def name_exists(
    index: dict[str, dict[str, list[dict[str, str]]]], name: str
) -> bool:
    """Check a name independently of whether the export row has an ID."""
    return bool(
        index["exact"].get(normalize_name(name))
        or index["loose"].get(loose_name(name))
    )


def _ending_variant(name: str) -> tuple[str, str, str] | None:
    normalized = normalize_name(name)
    if "[undescribed" in normalized or "sp. nov" in normalized:
        return None
    parts = normalized.split()
    if not parts:
        return None
    last = parts[-1]
    for ending in ("um", "us", "a"):
        if len(last) > len(ending) + 1 and last.endswith(ending):
            return (" ".join(parts[:-1]), last[: -len(ending)], ending)
    return None


def _ending_mismatch(left: str, right: str) -> dict[str, str] | None:
    left_variant = _ending_variant(left)
    right_variant = _ending_variant(right)
    if not left_variant or not right_variant:
        return None
    left_prefix, left_stem, left_ending = left_variant
    right_prefix, right_stem, right_ending = right_variant
    if left_prefix != right_prefix or left_stem != right_stem:
        return None
    if left_ending == right_ending:
        return None
    return {"leftEnding": left_ending, "rightEnding": right_ending}


def name_ending_audit(current_rows: list[list[object]]) -> dict[str, object]:
    """Find D/G/H names that differ only in a us/a/um ending."""
    checked = 0
    items: list[dict[str, object]] = []
    for row_number, row in enumerate(current_rows[1:], start=2):
        names = {"D": cell(row, 3), "G": cell(row, 6), "H": cell(row, 7)}
        present = {column: name for column, name in names.items() if name}
        if len(present) < 2:
            continue
        checked += 1
        mismatches = []
        for left, right in (("D", "G"), ("D", "H"), ("G", "H")):
            if left not in present or right not in present:
                continue
            difference = _ending_mismatch(present[left], present[right])
            if difference:
                mismatches.append({"columns": [left, right], **difference})
        if mismatches:
            items.append(
                {
                    "sourceRow": row_number,
                    "name": names["D"],
                    "avilistName": names["G"] or None,
                    "clementsName": names["H"] or None,
                    "mismatches": mismatches,
                }
            )
    return {
        "checked": checked,
        "mismatchCount": len(items),
        "items": items,
    }


def clements_name_audit(
    current_rows: list[list[object]], clements_rows: list[list[object]]
) -> dict[str, object]:
    """Find non-empty H values that are absent from the Clements export."""
    index = build_name_index(
        clements_rows, name_column=7, id_column=2, rank_column=5
    )
    checked = 0
    not_found: list[dict[str, object]] = []
    for row_number, row in enumerate(current_rows[1:], start=2):
        clements_name = cell(row, 7)
        if not clements_name:
            continue
        checked += 1
        if name_exists(index, clements_name):
            continue
        sheet_name = cell(row, 3)
        avilist_name = cell(row, 6)
        fallback_names = {
            candidate
            for candidate in (sheet_name, avilist_name)
            if candidate and candidate != clements_name
        }
        likely_outdated = any(
            name_exists(index, candidate) for candidate in fallback_names
        )
        not_found.append(
            {
                "sourceRow": row_number,
                "name": sheet_name,
                "rank": cell(row, 0) or None,
                "avilistName": avilist_name or None,
                "clementsName": clements_name,
                "likelyOutdated": likely_outdated,
            }
        )
    likely_outdated_items = [item for item in not_found if item["likelyOutdated"]]
    return {
        "checked": checked,
        "notFoundCount": len(not_found),
        "likelyOutdatedCount": len(likely_outdated_items),
        "notFound": not_found,
        "likelyOutdated": likely_outdated_items,
    }


def missing_from_both_exports(
    current_rows: list[list[object]],
    avilist_rows: list[list[object]],
    clements_rows: list[list[object]],
) -> dict[str, object]:
    """Find checklist-linked, non-fossil taxa absent from both exports."""
    avilist_index = build_name_index(
        avilist_rows, name_column=4, id_column=19, rank_column=1
    )
    clements_index = build_name_index(
        clements_rows, name_column=7, id_column=2, rank_column=5
    )
    items: list[dict[str, object]] = []
    reviewed_ranks = {
        "species",
        "ssp",
        "subspecies",
        "group (monotypic)",
    }
    for row_number, row in enumerate(current_rows[1:], start=2):
        rank = cell(row, 0).lower()
        if rank not in reviewed_ranks or cell(row, 16).upper() == "FO":
            continue
        sheet_name = cell(row, 3)
        if not (cell(row, 6) or cell(row, 7)):
            continue
        if "[undescribed" in sheet_name.lower() or "sp. nov" in sheet_name.lower():
            continue
        names = {
            candidate
            for candidate in (sheet_name, cell(row, 6), cell(row, 7))
            if candidate
        }
        if not names:
            continue
        if any(
            name_exists(avilist_index, name) or name_exists(clements_index, name)
            for name in names
        ):
            continue
        items.append(
            {
                "sourceRow": row_number,
                "name": cell(row, 3),
                "rank": rank or None,
                "avilistName": cell(row, 6) or None,
                "clementsName": cell(row, 7) or None,
            }
        )
    return {"count": len(items), "items": items}


def duplicate_values(values: list[str]) -> int:
    counts = Counter(value for value in values if value)
    return sum(1 for count in counts.values() if count > 1)


def source_summary(
    rows: list[list[object]], name_column: int, id_column: int, rank_column: int
) -> dict[str, object]:
    data = [row for row in rows[1:] if cell(row, name_column)]
    ranks = Counter((cell(row, rank_column).lower() or "empty") for row in data)
    species_rows = [
        row
        for row in data
        if cell(row, rank_column).lower()
        in {"species", "subspecies", "ssp", "group (monotypic)"}
    ]
    ids = [cell(row, id_column) for row in data]
    names = [cell(row, name_column) for row in data]
    return {
        "data_rows": len(data),
        "ranks": dict(ranks),
        "species_and_subspecies": len(species_rows),
        "species_and_subspecies_with_avibase_id": sum(
            bool(cell(row, id_column)) for row in species_rows
        ),
        "duplicate_avibase_ids": duplicate_values(ids),
        "duplicate_names": duplicate_values(names),
    }


def audit(
    avilist_path: str | Path,
    clements_path: str | Path,
    sheet_path: str | Path,
    avilist_sheet: str = "AviList v2026",
    clements_sheet: str = "Clements v2026",
) -> dict[str, object]:
    avilist_rows = read_xlsx_rows(avilist_path, avilist_sheet)
    clements_rows = read_xlsx_rows(clements_path, clements_sheet)
    current_rows = read_json_rows(sheet_path)

    avilist_index = build_name_index(
        avilist_rows, name_column=4, id_column=19, rank_column=1
    )
    clements_index = build_name_index(
        clements_rows, name_column=7, id_column=2, rank_column=5
    )

    fossils = [
        row for row in current_rows[1:] if cell(row, 16).upper() == "FO"
    ]
    match_counts = Counter()
    ranks = Counter()
    unmatched_examples: list[dict[str, str]] = []

    for row in fossils:
        name = cell(row, 3)
        rank = cell(row, 0) or "empty"
        avilist_name = cell(row, 6)
        clements_name = cell(row, 7)
        if not avilist_name and not clements_name:
            avilist_name = clements_name = name
        avilist_ids = matching_ids(avilist_index, avilist_name)
        clements_ids = matching_ids(clements_index, clements_name)
        if avilist_ids and clements_ids:
            match = "both"
        elif avilist_ids:
            match = "avilist_only"
        elif clements_ids:
            match = "clements_only"
        else:
            match = "none"
        match_counts[match] += 1
        ranks[rank] += 1
        if match == "none" and len(unmatched_examples) < 25:
            unmatched_examples.append(
                {"name": name, "rank": rank, "parent": cell(row, 2)}
            )

    return {
        "sources": {
            "avilist": source_summary(avilist_rows, 4, 19, 1),
            "clements": source_summary(clements_rows, 7, 2, 5),
        },
        "fossils": {
            "total": len(fossils),
            "match_counts": dict(match_counts),
            "ranks": dict(ranks),
            "unmatched_examples": unmatched_examples,
        },
        "clementsNameAudit": clements_name_audit(current_rows, clements_rows),
        "missingFromBothExports": missing_from_both_exports(
            current_rows, avilist_rows, clements_rows
        ),
        "nameEndingAudit": name_ending_audit(current_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avilist", required=True)
    parser.add_argument("--clements", required=True)
    parser.add_argument("--sheet", required=True, help="Local Google Sheet JSON snapshot")
    parser.add_argument("--avilist-sheet", default="AviList v2026")
    parser.add_argument("--clements-sheet", default="Clements v2026")
    parser.add_argument("--output", help="Optional JSON report path")
    args = parser.parse_args()

    report = audit(
        args.avilist,
        args.clements,
        args.sheet,
        avilist_sheet=args.avilist_sheet,
        clements_sheet=args.clements_sheet,
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
