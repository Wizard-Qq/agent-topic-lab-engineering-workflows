#!/usr/bin/env python3
"""Summarize bounded-loop episodes into a non-applying improvement proposal."""
from __future__ import annotations

import argparse
from collections import Counter
import datetime as dt
import json
from pathlib import Path
import sys
import uuid

from harness_common import atomic_json, project_root


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--min-occurrences", type=int, default=2)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm-project")
    args = parser.parse_args()
    try:
        root = project_root(Path(args.project))
        if args.limit < 1 or args.limit > 10000:
            raise ValueError("--limit must be between 1 and 10000")
        if args.min_occurrences < 1:
            raise ValueError("--min-occurrences must be positive")
        episode_paths = sorted(
            (root / ".harness" / "episodes").glob("*/episode.json"),
            reverse=True,
        )[: args.limit]
        statuses: Counter[str] = Counter()
        failures: Counter[str] = Counter()
        for path in episode_paths:
            data = json.loads(path.read_text(encoding="utf-8"))
            statuses[str(data.get("status", "unknown"))] += 1
            failures.update({str(key): int(value) for key, value in data.get("failure_counts", {}).items()})
        proposal_id = (
            dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            + "-"
            + uuid.uuid4().hex[:12]
        )
        proposal = {
            "schema_version": 2,
            "proposal_id": proposal_id,
            "episodes_analyzed": len(episode_paths),
            "status_counts": dict(statuses),
            "repeated_failures": [
                {"fingerprint": fingerprint, "occurrences": count}
                for fingerprint, count in failures.most_common()
                if count >= args.min_occurrences
            ],
            "next_action": "human_review_and_candidate_evaluation",
            "auto_apply": False,
            "auto_push": False,
        }
        output = root / ".harness" / "proposals" / f"{proposal_id}.json"
        wrote = False
        if args.execute:
            if args.confirm_project != str(root):
                raise ValueError("Exact project confirmation required")
            if output.exists():
                raise FileExistsError(output)
            atomic_json(output, proposal)
            wrote = True
        proposal.update({"output": str(output), "wrote": wrote})
        print(json.dumps(proposal, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"schema_version": 2, "ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
