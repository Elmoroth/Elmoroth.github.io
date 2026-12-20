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


def select_worksheet_name(available: list[str], requested: str) -> str:
    """Select an exact worksheet or one unambiguous versioned prefix match."""
    if requested in available:
        return requested
    matches = [
        name for name in available if name.casefold().startswith(requested.casefold())
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(
            f"Multiple worksheets match {requested!r}: {matches}; "
            "use an exact worksheet name"
        )
    raise ValueError(f"Sheet {requested!r} not found; available: {available}")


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

        sheet_elements = workbook.findall(".//m:sheets/m:sheet", NS)
        available = [sheet.attrib["name"] for sheet in sheet_elements]
        selected_name = select_worksheet_name(available, sheet_name)
        selected_sheet = next(
            sheet for sheet in sheet_elements if sheet.attrib["name"] == selected_name
        )
        relationship_id = selected_sheet.attrib["{" + NS["r"] + "}id"]
        target = relationship_map[relationship_id]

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


GROUP_RANKS = {"group (monotypic)", "group (polytypic)"}


def _normalize_rank(value: object) -> str:
    rank = normalize_name(value)
    return {
        "ssp": "subspecies",
        "group (monotypic)": "subspecies",
    }.get(rank, rank)


def _sheet_source_name(row: list[object], source: str) -> str:
    """Return the source-specific sheet name, with the documented D fallback."""
    avilist_name = cell(row, 6)
    clements_name = cell(row, 7)
    fallback = cell(row, 3) if not avilist_name and not clements_name else ""
    return (avilist_name if source == "avilist" else clements_name) or fallback


def _sheet_name_index(
    current_rows: list[list[object]], source: str
) -> dict[str, dict[str, list[dict[str, object]]]]:
    exact: dict[str, list[dict[str, object]]] = defaultdict(list)
    loose: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row_number, row in enumerate(current_rows[1:], start=2):
        name = _sheet_source_name(row, source)
        if not name:
            continue
        item = {"sourceRow": row_number, "rank": cell(row, 0)}
        exact[normalize_name(name)].append(item)
        loose[loose_name(name)].append(item)
    return {"exact": exact, "loose": loose}


def _matching_sheet_rows(
    index: dict[str, dict[str, list[dict[str, object]]]], name: str
) -> list[dict[str, object]]:
    items = list(index["exact"].get(normalize_name(name), []))
    items += index["loose"].get(loose_name(name), [])
    unique = {item["sourceRow"]: item for item in items}
    return [unique[row_number] for row_number in sorted(unique)]


def _member_keys(names: list[str], *, loose: bool = False) -> frozenset[str]:
    normalize = loose_name if loose else normalize_name
    return frozenset(normalize(name) for name in names if name)


def _export_group_members(
    rows: list[list[object]], rank_column: int, name_column: int
) -> dict[int, list[str]]:
    """Map export group row numbers to their subspecies names."""
    result: dict[int, list[str]] = {}
    for index in range(1, len(rows)):
        row = rows[index]
        rank = normalize_name(cell(row, rank_column))
        if rank not in GROUP_RANKS:
            continue
        if rank == "group (monotypic)":
            result[index + 1] = [cell(row, name_column)]
            continue
        names: list[str] = []
        for child in rows[index + 1 :]:
            if normalize_name(cell(child, rank_column)) not in {"subspecies", "ssp"}:
                break
            names.append(cell(child, name_column))
        result[index + 1] = names
    return result


def _sheet_group_member_index(
    current_rows: list[list[object]],
) -> dict[str, dict[frozenset[str], list[int]]]:
    """Index sheet polytypic groups by their contiguous subspecies members."""
    exact: dict[frozenset[str], list[int]] = defaultdict(list)
    loose: dict[frozenset[str], list[int]] = defaultdict(list)
    for index in range(1, len(current_rows)):
        row = current_rows[index]
        if normalize_name(cell(row, 0)) != "group (polytypic)":
            continue
        names: list[str] = []
        for child in current_rows[index + 1 :]:
            if normalize_name(cell(child, 0)) not in {"subspecies", "ssp"}:
                break
            name = _sheet_source_name(child, "clements")
            if name:
                names.append(name)
        if not names:
            continue
        row_number = index + 1
        exact[_member_keys(names)].append(row_number)
        loose[_member_keys(names, loose=True)].append(row_number)
    return {"exact": exact, "loose": loose}


def _matching_group_rows(
    index: dict[str, dict[frozenset[str], list[int]]], names: list[str]
) -> list[int]:
    rows = list(index["exact"].get(_member_keys(names), []))
    rows += index["loose"].get(_member_keys(names, loose=True), [])
    return sorted(set(rows))


def _coverage_for_export_rows(
    current_rows: list[list[object]],
    export_rows: list[list[object]],
    *,
    source: str,
    rank_column: int,
    name_column: int,
    id_column: int,
    accepted_ranks: set[str],
    include_groups: bool = False,
) -> dict[str, object]:
    sheet_index = _sheet_name_index(current_rows, source)
    sheet_groups = (
        _sheet_group_member_index(current_rows)
        if include_groups
        else {"exact": {}, "loose": {}}
    )
    export_groups = (
        _export_group_members(export_rows, rank_column, name_column)
        if include_groups
        else {}
    )
    checked = 0
    missing: list[dict[str, object]] = []
    match_counts: Counter[str] = Counter()

    for row_number, row in enumerate(export_rows[1:], start=2):
        rank = normalize_name(cell(row, rank_column))
        if rank not in accepted_ranks:
            continue
        checked += 1
        name = cell(row, name_column)
        candidates = _matching_sheet_rows(sheet_index, name) if name else []
        compatible = [
            item
            for item in candidates
            if _normalize_rank(item["rank"]) == _normalize_rank(rank)
        ]
        if compatible:
            match_counts["direct-name"] += 1
            continue

        matched_groups: list[int] = []
        if include_groups and rank == "group (polytypic)" and name:
            members = export_groups.get(row_number, [])
            if members:
                matched_groups = _matching_group_rows(sheet_groups, members)
        if matched_groups:
            match_counts["member-set"] += 1
            continue

        reason = (
            "empty-name"
            if not name
            else "rank-mismatch"
            if candidates
            else "not-in-sheet"
        )
        missing.append(
            {
                "source": source,
                "sourceRow": row_number,
                "name": name,
                "rank": rank,
                "avibaseId": cell(row, id_column) or None,
                "reason": reason,
                "sheetRows": [item["sourceRow"] for item in candidates],
                "members": export_groups.get(row_number, []),
            }
        )

    return {
        "checked": checked,
        "covered": checked - len(missing),
        "missingCount": len(missing),
        "matchCounts": dict(match_counts),
        "missing": missing,
    }


def avilist_subspecies_coverage(
    current_rows: list[list[object]], avilist_rows: list[list[object]]
) -> dict[str, object]:
    """Check that every AviList subspecies is represented in the sheet."""
    return _coverage_for_export_rows(
        current_rows,
        avilist_rows,
        source="avilist",
        rank_column=1,
        name_column=4,
        id_column=19,
        accepted_ranks={"subspecies", "ssp"},
    )


def clements_group_coverage(
    current_rows: list[list[object]], clements_rows: list[list[object]]
) -> dict[str, object]:
    """Check both Clements group ranks, using member sets for polytypic groups."""
    return _coverage_for_export_rows(
        current_rows,
        clements_rows,
        source="clements",
        rank_column=5,
        name_column=7,
        id_column=2,
        accepted_ranks=GROUP_RANKS,
        include_groups=True,
    )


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
    avilist_sheet: str = "AviList",
    clements_sheet: str = "Clements",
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
        "avilistSubspeciesCoverage": avilist_subspecies_coverage(
            current_rows, avilist_rows
        ),
        "clementsGroupCoverage": clements_group_coverage(
            current_rows, clements_rows
        ),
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
    parser.add_argument("--avilist-sheet", default="AviList")
    parser.add_argument("--clements-sheet", default="Clements")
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
