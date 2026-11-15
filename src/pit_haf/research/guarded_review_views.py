"""Read a registered reliability report without inference, source replay, or database writes."""

import re

from pit_haf.data.hub import file_sha
from pit_haf.research import guarded_cell_review as review
from pit_haf.research import structured_coverage as archive
from pit_haf.research.calendar_audit import decode

METADATA = "data/development/guarded-review-v0.1/manifest.json"


def registered(root):
    path = root / METADATA
    if not path.exists():
        return None
    meta = decode(path.read_bytes())
    if meta["protocol"] != review.PROTOCOL:
        raise ValueError("Unknown registered reliability report")
    folder = archive.local_path(root, meta["run"]["path"])
    if folder.parent != root / "outputs" / review.NAMESPACE:
        raise ValueError("Registered reliability report is outside its namespace")
    return meta, folder


def history(root):
    root = root.resolve()
    value = registered(root)
    if value is None:
        return []
    meta, folder = value
    return [
        {
            "run_id": folder.name,
            "available": (folder / "integrity.json").is_file(),
            "protocol": meta["protocol"],
            "kind": "registered_automatic_review",
        }
    ]


def detail(root, run_id, *, test_fixture=False):
    root = root.resolve()
    if not re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", run_id):
        raise ValueError("Invalid reliability report ID")
    value = registered(root)
    if value is None or value[1].name != run_id:
        raise FileNotFoundError("Registered reliability report not found")
    meta, folder = value
    if file_sha(folder / "integrity.json") != meta["run"]["integrity_sha256"]:
        raise ValueError("Registered reliability report seal differs")
    review.validate_saved(root, folder, test_fixture=test_fixture)
    result = decode((folder / "result.json").read_bytes())
    rows = [decode(f.read_bytes()) for f in sorted(folder.glob("case-*/result.json"))]
    if result["rows"] != len(rows) or result["generation_calls"] != 0 or result["verified_facts"]:
        raise ValueError("Registered reliability report counters differ")
    if any(
        r["verified_facts"] or r["prediction"] != "ABSTAIN" or r["independent_gold"] is not False
        for r in rows
    ):
        raise ValueError("Registered reliability report incorrectly promotes facts")
    return {
        "run_id": run_id,
        "result": result,
        "cases": rows,
        "archive_integrity_verified": True,
        "source_replay_performed_now": False,
        "verification_scope": "registered saved report and code/policy bindings; source replay was performed when built/replayed",
        "human_reviewed": False,
        "independent_gold": False,
    }
