"""Reconcile a review queue with its source manifest and an optional rerun."""
import json
from collections import Counter

from .core import SIDES, digest, evaluate, valid_text
from .example import dump


DECISIONS = ("tts", "asr", "reference", "pipeline", "clear", "uncertain")
RETESTS = ("passed", "failed", "inconclusive")
PROTOCOL = ("mode", "base_id", "normalization", "asr_version", "speaker_version")


def template(result):
    """Preserve the original list format. Bind each annotation to input bytes."""
    return [
        dict(id=row["id"], manifest_sha256=result["manifest_sha256"], hints=row["flags"],
             owner=None, decision=None, evidence=None, criterion=None, retest=None)
        for row in result["records"] if row["flags"]
    ]


def _load(path):
    result = evaluate(path)
    source = path.read_bytes()
    if digest(source) != result["manifest_sha256"]:
        raise ValueError("manifest changed during review")
    items = {p["id"]: {k: v for k, v in p.items() if k not in SIDES}
             for p in json.loads(source)["pairs"]}
    return result, items


def _validate_review(row, original, flags):
    uid = row.get("id")
    if row.get("manifest_sha256") != original["manifest_sha256"] or row.get("hints") != flags:
        raise ValueError(f"{uid}: wrong manifest or changed hints")
    if "decision" not in row:
        raise ValueError(f"{uid}: missing decision field")
    decision = row["decision"]
    if decision is not None and decision not in DECISIONS:
        raise ValueError(f"{uid}: unknown decision")
    if decision is not None and not all(valid_text(row.get(k)) for k in ("owner", "evidence")):
        raise ValueError(f"{uid}: owner and evidence required")
    if decision == "tts" and not valid_text(row.get("criterion")):
        raise ValueError(f"{uid}: regression criterion required")
    if decision != "tts" and row.get("retest") is not None:
        raise ValueError(f"{uid}: retest requires a confirmed TTS issue")


def _retest(row, rerun, later):
    """A change in ASR/SIM is never sufficient to close a listening issue."""
    uid = row["id"]
    verdict = row.get("retest")
    if verdict is None:
        return "pending"
    if not isinstance(verdict, dict) or not rerun or verdict.get("manifest_sha256") != rerun["manifest_sha256"]:
        raise ValueError(f"{uid}: retest requires a matching --rerun manifest")
    if verdict.get("result") not in RETESTS or not valid_text(verdict.get("evidence")):
        raise ValueError(f"{uid}: invalid retest result or missing evidence")
    if verdict["result"] == "passed" and later["trial"]["error"] is not None:
        raise ValueError(f"{uid}: failed generation cannot pass retest")
    return verdict["result"]


def reconcile(manifest, decisions, out, rerun_path=None):
    """Validate provenance, retain all pending cases, and export frozen inputs."""
    original, items = _load(manifest)
    expected = {r["id"]: r["flags"] for r in original["records"]}
    source = decisions.read_bytes()
    rows = json.loads(source.decode("utf8"))
    if not isinstance(rows, list):
        raise ValueError("expected a review array")
    seen = set()
    bank = []
    for row in rows:
        uid = row.get("id") if isinstance(row, dict) else None
        if not isinstance(uid, str) or uid not in expected or uid in seen:
            raise ValueError(f"unknown or duplicate review ID: {uid}")
        seen.add(uid)
        _validate_review(row, original, expected[uid])
        if row["decision"] == "tts":
            bank.append(items[uid])
    omitted = [uid for uid, flags in expected.items() if flags and uid not in seen]
    if omitted:
        raise ValueError(f"missing flagged IDs: {omitted[:5]}")

    rerun, later = None, {}
    if rerun_path:
        rerun, rerun_items = _load(rerun_path)
        old, new = original["protocol"], rerun["protocol"]
        if any(new[k] != old[k] for k in PROTOCOL) or new["trial_id"] == old["trial_id"]:
            raise ValueError("keep the baseline and scoring protocol, change trial_id")
        for item in bank:
            if rerun_items.get(item["id"]) != item:
                raise ValueError(f"{item['id']}: missing or changed regression input")
        later = {r["id"]: r for r in rerun["records"]}

    regression = []
    for row in rows:
        if row["decision"] == "tts":
            record = later.get(row["id"])
            regression.append(dict(id=row["id"], criterion=row["criterion"],
                                   status=_retest(row, rerun, record),
                                   rerun_hints=record["flags"] if record else None))
    summary = dict(
        mode=original["protocol"]["mode"], manifest_sha256=original["manifest_sha256"],
        decisions_sha256=digest(source), rerun_sha256=rerun["manifest_sha256"] if rerun else None,
        batch_size=len(items), flagged=sum(bool(f) for f in expected.values()),
        counts=dict(Counter(r["decision"] or "pending" for r in rows)),
        reviews=rows, regression=regression,
    )
    out.mkdir(parents=True, exist_ok=False)
    dump(out / "summary.json", summary)
    if bank:
        with (out / "items.jsonl").open("w", encoding="utf8", newline="\n") as stream:
            for item in bank:
                stream.write(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n")
    return summary
