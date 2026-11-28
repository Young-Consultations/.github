"""Read a local fixture and write a safe status projection to stdout."""
import argparse
import json
import stat
from pathlib import Path

from .projection import MAX_BYTES, EvidenceError, load_fixture, project


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--as-of", required=True, help="Explicit UTC reference time (Z)")
    parser.add_argument("--format", choices=("json", "summary"), default="summary")
    args = parser.parse_args(argv)
    try:
        if not stat.S_ISREG(args.fixture.stat().st_mode):
            raise EvidenceError("NOT_REGULAR_FILE")
        with args.fixture.open("rb") as file:
            data = load_fixture(file.read(MAX_BYTES + 1))
        result = project(data, args.as_of)
    except (OSError, EvidenceError):
        print("OFFLINE_FIXTURE_INVALID — no authority granted")
        return 2
    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print("SF-001 | Offline historical evidence | as of", result["as_of"])
        for key in ("freshness", "admission", "execution", "verification", "historical_acceptance",
                    "current_acceptance", "integration", "current_authority"):
            print(f"{key}: {result[key]}")
        print("estimated_usd:", result["accounting"]["estimated_usd"])
        print("invoice_verified: false")
        print("problems:", ", ".join(result["problems"]) or "none")
        print("next:", result["safe_next_action"])
        print("source:", result["sources"]["issue"])
        print("draft:", result["sources"]["pr"])
    return 1 if result["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
