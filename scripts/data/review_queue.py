#!/usr/bin/env python3
"""Create a review queue from canonical validation and crosswalk reports."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import json

ACTION_BY_CODE = {
    "avibase-conflict": "review-source-priority",
    "missing-nominate-subspecies": "add-or-review-nominate-subspecies",
    "name-ending-mismatch": "review-gender-ending",
    "duplicate-avibase-id": "review-duplicates",
    "missing-parent": "correct-parent-or-add-taxon",
    "missing-name": "complete-or-remove-row",
    "missing-rank": "complete-rank",
    "ambiguous-parent": "review-parent-candidates",
    "self-parent": "correct-self-reference",
    "cycle": "repair-taxonomy-cycle",
}


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def build_review_queue(
    canonical_directory: str | Path, sources: dict[str, str]
) -> dict[str, object]:
    directory = Path(canonical_directory)
    validation = read_json(directory / "validation.json")
    crosswalk = read_json(directory / "crosswalk.json")
    taxa_payload = read_json(directory / "taxa.json")

    entries_by_row = {
        entry["sourceRow"]: entry for entry in crosswalk["entries"]
    }
    taxa_by_id = {node["taxonId"]: node for node in taxa_payload["taxa"]}
    items: list[dict[str, object]] = []

    for issue in validation["issues"]:
        source_row = issue["sourceRow"]
        entry = entries_by_row.get(source_row, {})
        taxon_id = entry.get("taxonId")
        taxon = taxa_by_id.get(taxon_id, {})
        code = issue["code"]
        item: dict[str, object] = {
            "issueCode": code,
            "sourceRow": source_row,
            "taxonId": taxon_id,
            "name": issue.get("name") or entry.get("name") or taxon.get("name", ""),
            "rank": entry.get("rank") or taxon.get("rank"),
            "parent": issue.get("parent") or taxon.get("sourceParent"),
            "candidates": entry.get("candidates", []),
            "matchEvidence": entry.get("matchEvidence"),
            "suggestedAction": ACTION_BY_CODE.get(code, "review-issue"),
        }

        if code == "duplicate-avibase-id":
            avibase_id = entry.get("avibaseId")
            related = [
                other
                for other in crosswalk["entries"]
                if other.get("avibaseId") == avibase_id
                and other["sourceRow"] != source_row
            ]
            item["relatedRows"] = [other["sourceRow"] for other in related]
            item["relatedTaxonIds"] = [other["taxonId"] for other in related]

        items.append(item)

    return {
        "version": 1,
        "sources": sources,
        "issueCounts": validation["issueCounts"],
        "items": items,
    }


def write_review_queue(
    queue: dict[str, object], output_directory: str | Path
) -> None:
    output = Path(output_directory)
    output.mkdir(parents=True, exist_ok=True)
    (output / "review.json").write_text(
        json.dumps(queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    fieldnames = [
        "issueCode",
        "sourceRow",
        "taxonId",
        "name",
        "rank",
        "parent",
        "suggestedAction",
        "candidates",
        "matchEvidence",
        "relatedRows",
    ]
    with (output / "review.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for item in queue["items"]:
            writer.writerow(
                {
                    "issueCode": item["issueCode"],
                    "sourceRow": item["sourceRow"],
                    "taxonId": item["taxonId"] or "",
                    "name": item["name"],
                    "rank": item["rank"] or "",
                    "parent": item["parent"] or "",
                    "suggestedAction": item["suggestedAction"],
                    "candidates": "; ".join(
                        f"{candidate['source']}:{candidate['avibase_id']}"
                        for candidate in item["candidates"]
                    ),
                    "matchEvidence": json.dumps(
                        item.get("matchEvidence"), ensure_ascii=False
                    )
                    if item.get("matchEvidence")
                    else "",
                    "relatedRows": ";".join(
                        str(row) for row in item.get("relatedRows", [])
                    ),
                }
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--canonical-dir", required=True)
    parser.add_argument("--avilist", required=True)
    parser.add_argument("--clements", required=True)
    parser.add_argument("--sheet", required=True)
    parser.add_argument("--output-dir")
    args = parser.parse_args()

    canonical_dir = Path(args.canonical_dir)
    queue = build_review_queue(
        canonical_dir,
        {
            "avilist": args.avilist,
            "clements": args.clements,
            "currentSheet": args.sheet,
        },
    )
    output_dir = args.output_dir or canonical_dir
    write_review_queue(queue, output_dir)
    print(json.dumps(queue["issueCounts"], ensure_ascii=False, indent=2))
    print(f"Review items: {len(queue['items'])}")
    print(f"Output: {Path(output_dir)}")


if __name__ == "__main__":
    main()
