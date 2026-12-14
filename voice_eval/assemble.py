"""Join two independent inference exports by sample ID, rejecting silent attrition."""
import argparse
import json
from pathlib import Path

from .core import SIDES, validate
from .example import dump


def _by_id(path):
    rows = {}
    with path.open(encoding="utf8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            uid = row.pop("id")
            if uid in rows:
                raise ValueError(f"{path.name}:{line_number} duplicate id {uid}")
            rows[uid] = row
    return rows


def assemble(folder):
    protocol = json.loads((folder / "protocol.json").read_text(encoding="utf8"))
    items = _by_id(folder / "items.jsonl")
    if "pairs" in protocol or any(set(SIDES).intersection(row) for row in items.values()):
        raise ValueError("input already contains paired records")
    for side in SIDES:
        rows = _by_id(folder / f"{side}.jsonl")
        if rows.keys() != items.keys():
            missing = sorted(items.keys() - rows.keys())
            extra = sorted(rows.keys() - items.keys())
            raise ValueError(f"{side}: missing={missing[:5]}, unexpected={extra[:5]}")
        for uid, row in items.items():
            row[side] = rows[uid]
    doc = dict(protocol, pairs=[dict(id=uid, **row) for uid, row in items.items()])
    validate(doc)
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="UTF-8 protocol.json, items.jsonl, base.jsonl, trial.jsonl")
    folder = parser.parse_args().folder
    output = folder / "pairs.json"
    if output.exists():
        parser.error(f"{output} already exists, use a new run folder")
    doc = assemble(folder)
    dump(output, doc)
    print(f"{len(doc['pairs'])} pairs written to {output}")


if __name__ == "__main__":
    main()
