#!/usr/bin/env python3
"""Build a canonical, flat taxon dataset from the current sheet and exports."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import json
import re

try:
    from .audit_sources import (
        cell,
        loose_name,
        name_ending_audit,
        normalize_name,
        read_json_rows,
        read_xlsx_rows,
    )
except ImportError:  # Allow direct execution as a script.
    from audit_sources import (
        cell,
        loose_name,
        name_ending_audit,
        normalize_name,
        read_json_rows,
        read_xlsx_rows,
    )

ROOT_ID = "root-aves"
EPOCH_COLUMNS = {
    "cretaceous": 17,
    "paleocene": 18,
    "eocene": 19,
    "oligocene": 20,
    "miocene": 21,
    "pliocene": 22,
    "pleistocene": 23,
    "holocene": 24,
}
TEXT_COLUMNS = {
    "avilistName": 6,
    "clementsName": 7,
    "genus": 10,
    "species": 12,
    "englishName": 14,
    "nederlands": 15,
    "category": 16,
    "notes": 25,
    "rangeShort": 26,
    "rangeDescription": 27,
    "picture": 28,
    "asset": 29,
    "ebirdCode": 30,
    "authority": 31,
    "protonym": 32,
}


def clean_name(value: object) -> str:
    return " ".join(str(value or "").split())


def optional_text(value: object) -> str | None:
    text = "" if value is None else str(value).strip()
    return text or None


def is_true(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    return str(value or "").strip().upper() in {"TRUE", "1", "X"}


def normalize_rank(value: object) -> str:
    rank = normalize_name(value)
    return {
        "ssp": "subspecies",
        "family": "family",
        "genus": "genus",
        "species": "species",
        "subspecies": "subspecies",
        # A monotypic group contains exactly one subspecies and is therefore
        # equivalent to that subspecies for matching purposes.
        "group (monotypic)": "subspecies",
    }.get(rank, rank)


def source_match_name(node: dict[str, object], source: str) -> str:
    """Return the checklist-specific name, or D when both G and H are blank."""
    explicit_name = node.get(f"{source}Name")
    if explicit_name:
        return str(explicit_name)
    if not node.get("avilistName") and not node.get("clementsName"):
        return str(node.get("name") or "")
    return ""


def make_root() -> dict[str, object]:
    return {
        "taxonId": ROOT_ID,
        "parentId": None,
        "rank": "Class",
        "name": "Aves",
        "source": "system",
        "sourceRow": 1,
        "sourceParent": None,
        "avibaseId": None,
        "avibaseUrl": None,
        "matchStatus": "not-applicable",
    }


def make_current_node(row: list[object], row_number: int) -> dict[str, object]:
    node: dict[str, object] = {
        "taxonId": "",
        "parentId": None,
        "rank": cell(row, 0),
        "name": clean_name(cell(row, 3)),
        "source": "current-sheet",
        "sourceRow": row_number,
        "sourceParent": clean_name(cell(row, 2)) or None,
        "avibaseId": None,
        "avibaseUrl": None,
        "matchStatus": "unmatched",
    }
    for field, column in TEXT_COLUMNS.items():
        node[field] = optional_text(row[column] if column < len(row) else None)
    for field, column in EPOCH_COLUMNS.items():
        node[field] = is_true(row[column] if column < len(row) else None)
    return node


def create_current_nodes(
    rows: list[list[object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    nodes: list[dict[str, object]] = []
    issues: list[dict[str, object]] = []
    for row_number, row in enumerate(rows[1:], start=2):
        name = clean_name(cell(row, 3))
        if not name:
            if any(cell(row, index) for index in range(len(row))):
                issues.append(
                    {
                        "code": "missing-name",
                        "sourceRow": row_number,
                        "name": "",
                        "message": "Row skipped because its name is empty.",
                    }
                )
            continue
        if not cell(row, 0):
            issues.append(
                {
                    "code": "missing-rank",
                    "sourceRow": row_number,
                    "name": name,
                    "message": "Row has no rank; retained for review.",
                }
            )
        nodes.append(make_current_node(row, row_number))
    return nodes, issues


def build_export_index(
    rows: list[list[object]],
    name_column: int,
    id_column: int,
    rank_column: int,
    source: str,
) -> dict[str, dict[str, list[dict[str, str]]]]:
    exact: dict[str, list[dict[str, str]]] = defaultdict(list)
    loose: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows[1:]:
        name = clean_name(cell(row, name_column))
        avibase_id = cell(row, id_column)
        if not name or not avibase_id:
            continue
        item = {
            "source": source,
            "name": name,
            "rank": cell(row, rank_column),
            "avibase_id": avibase_id,
        }
        exact[normalize_name(name)].append(item)
        loose[loose_name(name)].append(item)
    return {"exact": exact, "loose": loose}


def matching_records(
    index: dict[str, dict[str, list[dict[str, str]]]],
    name: str,
    current_rank: str,
) -> list[dict[str, str]]:
    items = list(index["exact"].get(normalize_name(name), []))
    items += index["loose"].get(loose_name(name), [])
    unique: dict[tuple[str, str, str], dict[str, str]] = {}
    for item in items:
        if normalize_rank(item["rank"]) != normalize_rank(current_rank):
            continue
        key = (item["source"], item["avibase_id"], normalize_rank(item["rank"]))
        unique[key] = item
    return list(unique.values())


def build_subspecies_map(
    rows: list[list[object]],
    name_column: int,
    id_column: int,
    rank_column: int,
    source: str,
) -> dict[tuple[str, str], set[str]]:
    species: list[tuple[str, str]] = []
    subspecies_rows: list[list[object]] = []
    for row in rows[1:]:
        rank = normalize_rank(cell(row, rank_column))
        if rank == "species" and cell(row, id_column):
            name = normalize_name(cell(row, name_column))
            if name:
                species.append((name, cell(row, id_column)))
        elif rank == "subspecies":
            subspecies_rows.append(row)

    result: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in subspecies_rows:
        name = normalize_name(cell(row, name_column))
        candidates = [item for item in species if name.startswith(item[0] + " ")]
        if not candidates:
            continue
        parent = max(candidates, key=lambda item: len(item[0]))
        result[(source, parent[1])].add(name)
    return result


def subspecies_evidence(
    node: dict[str, object],
    nodes: list[dict[str, object]],
    avilist_map: dict[tuple[str, str], set[str]],
    clements_map: dict[tuple[str, str], set[str]],
) -> dict[str, object]:
    children = [
        child
        for child in nodes
        if normalize_name(child["sourceParent"]) == normalize_name(node["name"])
        and normalize_rank(child["rank"]) == "subspecies"
    ]
    current_by_source: dict[str, set[str]] = {
        "avilist": set(),
        "clements": set(),
    }
    unmapped_by_source: dict[str, set[str]] = {
        "avilist": set(),
        "clements": set(),
    }
    for child in children:
        for source in current_by_source:
            match_name = source_match_name(child, source)
            if match_name:
                current_by_source[source].add(normalize_name(match_name))
            else:
                unmapped_by_source[source].add(normalize_name(child["name"]))

    maps = {"avilist": avilist_map, "clements": clements_map}
    candidates = []
    for candidate in node["_candidates"]:
        source = candidate["source"]
        current_names = current_by_source[source]
        export_names = maps[source].get((source, candidate["avibase_id"]), set())
        intersection = current_names & export_names
        union = current_names | export_names
        candidates.append(
            {
                "source": source,
                "avibaseId": candidate["avibase_id"],
                "exportSubspecies": sorted(export_names),
                "matchedCount": len(intersection),
                "missingFromCurrent": sorted(export_names - current_names),
                "extraInCurrent": sorted(current_names - export_names),
                "score": round(len(intersection) / len(union), 4) if union else 0,
                "exact": bool(current_names)
                and not unmapped_by_source[source]
                and current_names == export_names,
            }
        )
    return {
        "type": "subspecies-set",
        "currentSubspecies": sorted(
            normalize_name(child["name"]) for child in children
        ),
        "currentBySource": {
            source: sorted(names) for source, names in current_by_source.items()
        },
        "unmappedCurrent": {
            source: sorted(names) for source, names in unmapped_by_source.items()
        },
        "candidates": candidates,
    }


def add_conflict_evidence(
    nodes: list[dict[str, object]],
    avilist_rows: list[list[object]],
    clements_rows: list[list[object]],
    issues: list[dict[str, object]],
) -> None:
    avilist_map = build_subspecies_map(avilist_rows, 4, 19, 1, "avilist")
    clements_map = build_subspecies_map(clements_rows, 7, 2, 5, "clements")

    for node in nodes:
        if node["matchStatus"] != "conflict":
            continue
        if normalize_rank(node["rank"]) == "species":
            node["matchEvidence"] = subspecies_evidence(
                node, nodes, avilist_map, clements_map
            )

        ids = sorted({record["avibase_id"] for record in node["_candidates"]})
        add_issue(
            issues,
            "avibase-conflict",
            node,
            f"Multiple avibase ids match this taxon: {', '.join(ids)}; subspecies evidence requires review.",
        )


def avibase_url(avibase_id: str) -> str:
    if avibase_id.startswith("avibase-"):
        return "https://avibase.ca/" + avibase_id.split("-", 1)[1]
    return "https://avibase.bsc-eoc.org/species.jsp?avibaseid=" + avibase_id


def custom_id(node: dict[str, object], disambiguate: bool = False) -> str:
    key = "|".join(
        [
            str(node["source"]),
            normalize_rank(node["rank"]),
            normalize_name(node["name"]),
            normalize_name(node["sourceParent"]),
        ]
    )
    if disambiguate:
        key += "|row=" + str(node["sourceRow"])
    return "custom-" + sha256(key.encode("utf-8")).hexdigest()[:16]


def add_issue(
    issues: list[dict[str, object]], code: str, node: dict[str, object], message: str
) -> None:
    issues.append(
        {
            "code": code,
            "sourceRow": node["sourceRow"],
            "name": node["name"],
            "parent": node["sourceParent"],
            "message": message,
        }
    )


def is_custom_taxon_name(value: object) -> bool:
    text = normalize_name(value)
    return "[undescribed" in text or "sp. nov" in text


def validate_nominate_subspecies(
    nodes: list[dict[str, object]], issues: list[dict[str, object]]
) -> None:
    """Warn when a species with subspecies lacks its nominate subspecies."""
    children_by_parent: dict[str, list[dict[str, object]]] = defaultdict(list)
    for node in nodes:
        children_by_parent[normalize_name(node["sourceParent"])].append(node)

    for node in nodes:
        if normalize_rank(node["rank"]) != "species":
            continue
        if is_custom_taxon_name(node["name"]):
            continue
        children = [
            child
            for child in children_by_parent.get(normalize_name(node["name"]), [])
            if normalize_rank(child["rank"]) == "subspecies"
            and not is_custom_taxon_name(child["name"])
        ]
        if not children:
            continue
        species_name = clean_name(node["name"])
        parts = species_name.split()
        if len(parts) < 2 or not parts[-1].isalpha():
            continue
        expected = f"{species_name} {parts[-1]}"
        child_names = {normalize_name(child["name"]) for child in children}
        if normalize_name(expected) in child_names:
            continue
        add_issue(
            issues,
            "missing-nominate-subspecies",
            node,
            f"No nominate subspecies named {expected!r} found among its subspecies.",
        )


def add_name_ending_issues(
    nodes: list[dict[str, object]],
    current_rows: list[list[object]],
    issues: list[dict[str, object]],
) -> None:
    nodes_by_row = {node["sourceRow"]: node for node in nodes}
    for item in name_ending_audit(current_rows)["items"]:
        node = nodes_by_row.get(item["sourceRow"])
        if node is None:
            continue
        details = "; ".join(
            f"{'/'.join(mismatch['columns'])}: "
            f"{mismatch['leftEnding']} vs {mismatch['rightEnding']}"
            for mismatch in item["mismatches"]
        )
        add_issue(
            issues,
            "name-ending-mismatch",
            node,
            f"D/G/H names differ only in a us/a/um ending ({details}). "
            "Review grammatical gender; no automatic correction.",
        )


def assign_ids(
    nodes: list[dict[str, object]], root: dict[str, object], issues: list[dict[str, object]]
) -> None:
    usage = Counter(
        str(node["avibaseId"]) for node in nodes if node["avibaseId"]
    )
    used = {ROOT_ID}
    for node in nodes:
        avibase_id = node["avibaseId"]
        if avibase_id and usage[str(avibase_id)] == 1:
            candidate = str(avibase_id)
            node["avibaseUrl"] = avibase_url(str(avibase_id))
        else:
            if avibase_id:
                add_issue(
                    issues,
                    "duplicate-avibase-id",
                    node,
                    f"AviBase id {avibase_id} is used by multiple current rows.",
                )
            candidate = custom_id(node, disambiguate=bool(avibase_id))

        if candidate in used:
            candidate = custom_id(node, disambiguate=True)
        suffix = 2
        base_candidate = candidate
        while candidate in used:
            candidate = f"{base_candidate}-{suffix}"
            suffix += 1
        node["taxonId"] = candidate
        used.add(candidate)


def would_create_cycle(
    node: dict[str, object],
    parent: dict[str, object],
    parent_objects: dict[int, dict[str, object]],
) -> bool:
    visited: set[int] = set()
    current = parent
    while current is not None:
        if current is node or id(current) in visited:
            return True
        visited.add(id(current))
        current = parent_objects.get(id(current))
    return False


def link_parents(
    nodes: list[dict[str, object]],
    root: dict[str, object],
    issues: list[dict[str, object]],
) -> None:
    by_name: dict[str, list[dict[str, object]]] = defaultdict(list)
    by_name[normalize_name(root["name"])].append(root)
    for node in nodes:
        by_name[normalize_name(node["name"])].append(node)

    parent_objects: dict[int, dict[str, object]] = {}
    for node in nodes:
        parent_name = normalize_name(node["sourceParent"])
        candidates = [
            candidate
            for candidate in by_name.get(parent_name, [])
            if candidate is not node
        ]
        parent = root
        if not parent_name:
            pass
        elif len(candidates) == 1:
            parent = candidates[0]
        elif len(candidates) > 1:
            add_issue(
                issues,
                "ambiguous-parent",
                node,
                f"Parent {node['sourceParent']!r} matches multiple nodes; attached to Aves.",
            )
        else:
            code = (
                "self-parent"
                if parent_name == normalize_name(node["name"])
                else "missing-parent"
            )
            add_issue(
                issues,
                code,
                node,
                f"Parent {node['sourceParent']!r} could not be resolved; attached to Aves.",
            )

        if parent is not root and would_create_cycle(node, parent, parent_objects):
            add_issue(
                issues,
                "cycle",
                node,
                "Parent reference creates a cycle; attached to Aves.",
            )
            parent = root

        node["parentId"] = parent["taxonId"]
        parent_objects[id(node)] = parent


def assign_shards(
    taxa: list[dict[str, object]], max_shard_size: int = 2000
) -> list[dict[str, object]]:
    if max_shard_size < 1:
        raise ValueError("max_shard_size must be at least 1")

    children: dict[str, list[dict[str, object]]] = defaultdict(list)
    for node in taxa:
        if node["parentId"]:
            children[str(node["parentId"])].append(node)

    sizes: dict[int, int] = {}
    visiting: set[int] = set()

    def subtree_size(node: dict[str, object]) -> int:
        node_key = id(node)
        if node_key in sizes:
            return sizes[node_key]
        if node_key in visiting:
            raise ValueError("Cannot shard a cyclic taxon graph")
        visiting.add(node_key)
        sizes[node_key] = 1 + sum(
            subtree_size(child) for child in children.get(str(node["taxonId"]), [])
        )
        visiting.remove(node_key)
        return sizes[node_key]

    root = next(node for node in taxa if node["taxonId"] == ROOT_ID)
    root["shardId"] = ROOT_ID
    subtree_size(root)
    entries: list[dict[str, object]] = []

    def make_shard(
        node: dict[str, object], *, include_descendants: bool = True
    ) -> None:
        shard_id = str(node["taxonId"])
        stack = [node] if include_descendants else []
        count = 0
        if not include_descendants:
            node["shardId"] = shard_id
            count = 1
        while stack:
            current = stack.pop()
            current["shardId"] = shard_id
            count += 1
            stack.extend(children.get(str(current["taxonId"]), []))
        entries.append(
            {
                "taxonId": shard_id,
                "parentId": node["parentId"],
                "name": node["name"],
                "rank": node["rank"],
                "file": re.sub(r"[^A-Za-z0-9_-]", "_", shard_id) + ".json",
                "taxonCount": count,
            }
        )

    def visit(node: dict[str, object], *, is_root: bool = False) -> None:
        node_children = children.get(str(node["taxonId"]), [])
        if is_root:
            for child in node_children:
                visit(child)
            return
        if sizes[id(node)] <= max_shard_size or not node_children:
            make_shard(node)
            return
        make_shard(node, include_descendants=False)
        for child in node_children:
            visit(child)

    visit(root, is_root=True)
    unassigned = [node["name"] for node in taxa if "shardId" not in node]
    if unassigned:
        raise ValueError(f"Taxa not connected to a shard: {unassigned[:10]}")
    return entries


def make_summary(taxa: list[dict[str, object]]) -> dict[str, object]:
    data = [node for node in taxa if node["taxonId"] != ROOT_ID]
    species = [node for node in data if normalize_rank(node["rank"]) == "species"]
    with_avibase = sum(bool(node["avibaseId"]) for node in data)
    return {
        "version": 1,
        "rootId": ROOT_ID,
        "taxonCount": len(taxa),
        "rootChildren": sum(node["parentId"] == ROOT_ID for node in data),
        "rankCounts": dict(Counter(node["rank"] or "empty" for node in data)),
        "categoryCounts": dict(Counter(node.get("category") or "empty" for node in data)),
        "avibaseIdCoverage": {
            "withId": with_avibase,
            "total": len(data),
            "percentage": round(with_avibase / len(data) * 100, 2) if data else 0,
        },
        "speciesCounts": {
            "species": len(species),
            "fossil": sum(node.get("category") == "FO" for node in species),
            "extinct": sum(node.get("category") == "EX" for node in species),
            "extant": sum(node.get("category") not in {"FO", "EX"} for node in species),
        },
    }


def build_dataset(
    avilist_path: str | Path,
    clements_path: str | Path,
    sheet_path: str | Path,
    avilist_sheet: str = "AviList v2026",
    clements_sheet: str = "Clements v2026",
    max_shard_size: int = 2000,
) -> dict[str, object]:
    avilist_rows = read_xlsx_rows(avilist_path, avilist_sheet)
    clements_rows = read_xlsx_rows(clements_path, clements_sheet)
    current_rows = read_json_rows(sheet_path)

    root = make_root()
    nodes, issues = create_current_nodes(current_rows)
    avilist_index = build_export_index(avilist_rows, 4, 19, 1, "avilist")
    clements_index = build_export_index(clements_rows, 7, 2, 5, "clements")

    for node in nodes:
        records = matching_records(
            avilist_index, source_match_name(node, "avilist"), str(node["rank"])
        )
        records += matching_records(
            clements_index, source_match_name(node, "clements"), str(node["rank"])
        )
        unique_records = {
            (record["source"], record["avibase_id"], normalize_rank(record["rank"])): record
            for record in records
        }
        records = list(unique_records.values())
        ids = sorted({record["avibase_id"] for record in records})
        node["_candidates"] = records
        if len(ids) == 1:
            node["avibaseId"] = ids[0]
            node["matchStatus"] = "matched"
        elif len(ids) > 1:
            node["matchStatus"] = "conflict"
        else:
            node["matchStatus"] = "unmatched"

    add_conflict_evidence(nodes, avilist_rows, clements_rows, issues)
    assign_ids(nodes, root, issues)
    link_parents(nodes, root, issues)
    validate_nominate_subspecies(nodes, issues)
    add_name_ending_issues(nodes, current_rows, issues)

    crosswalk = []
    for node in nodes:
        crosswalk.append(
            {
                "taxonId": node["taxonId"],
                "sourceRow": node["sourceRow"],
                "name": node["name"],
                "rank": node["rank"],
                "avilistName": node.get("avilistName"),
                "clementsName": node.get("clementsName"),
                "matchNames": {
                    "avilist": source_match_name(node, "avilist"),
                    "clements": source_match_name(node, "clements"),
                },
                "status": node["matchStatus"],
                "avibaseId": node["avibaseId"],
                "candidates": node["_candidates"],
                "matchEvidence": node.get("matchEvidence"),
            }
        )
        del node["_candidates"]

    taxa = [root] + nodes
    shard_index = assign_shards(taxa, max_shard_size)
    summary = make_summary(taxa)
    summary["shardCount"] = len(shard_index)
    summary["maxShardSize"] = max_shard_size
    issue_counts = Counter(issue["code"] for issue in issues)
    return {
        "taxa": {"version": 1, "rootId": ROOT_ID, "taxa": taxa},
        "crosswalk": {"version": 1, "entries": crosswalk},
        "clades": {"version": 1, "entries": shard_index},
        "summary": summary,
        "validation": {
            "version": 1,
            "issueCounts": dict(issue_counts),
            "issues": issues,
        },
    }


def write_json(path: Path, payload: object, *, pretty: bool = False) -> None:
    options: dict[str, object] = {"ensure_ascii": False}
    if pretty:
        options["indent"] = 2
    else:
        options["separators"] = (",", ":")
    path.write_text(json.dumps(payload, **options) + "\n", encoding="utf-8")


def write_dataset(dataset: dict[str, object], output_directory: str | Path) -> None:
    output = Path(output_directory)
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "taxa.json", dataset["taxa"])
    write_json(output / "crosswalk.json", dataset["crosswalk"])
    write_json(output / "summary.json", dataset["summary"], pretty=True)
    write_json(output / "validation.json", dataset["validation"], pretty=True)

    taxa_by_shard: dict[str, list[dict[str, object]]] = defaultdict(list)
    for node in dataset["taxa"]["taxa"]:
        taxa_by_shard[str(node["shardId"])].append(node)

    clades_directory = output / "clades"
    clades_directory.mkdir(parents=True, exist_ok=True)
    for entry in dataset["clades"]["entries"]:
        shard_id = str(entry["taxonId"])
        write_json(
            clades_directory / str(entry["file"]),
            {"version": 1, "rootId": shard_id, "taxa": taxa_by_shard[shard_id]},
        )
    write_json(clades_directory / "index.json", dataset["clades"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avilist", required=True)
    parser.add_argument("--clements", required=True)
    parser.add_argument("--sheet", required=True, help="Local Google Sheet JSON snapshot")
    parser.add_argument("--avilist-sheet", default="AviList v2026")
    parser.add_argument("--clements-sheet", default="Clements v2026")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--max-shard-size", type=int, default=2000)
    args = parser.parse_args()

    dataset = build_dataset(
        args.avilist,
        args.clements,
        args.sheet,
        avilist_sheet=args.avilist_sheet,
        clements_sheet=args.clements_sheet,
        max_shard_size=args.max_shard_size,
    )
    write_dataset(dataset, args.output_dir)
    print(json.dumps(dataset["summary"], ensure_ascii=False, indent=2))
    print(json.dumps(dataset["validation"]["issueCounts"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
