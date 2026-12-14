import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from extract import KDRAMA_IDS, get_tv_snapshot

STATE_FILE = Path("local_history.json")


def build_state_hash(snapshot: dict) -> str:
    """Create a deterministic hash of tracked attributes (rating + regional streaming)."""
    payload = {
        "name": snapshot.get("name"),
        "vote_average": snapshot.get("vote_average"),
        "streaming_by_region": snapshot.get("streaming_by_region"),
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def apply_scd2(snapshots: list[dict], history_rows: list[dict]) -> tuple[list[dict], dict]:
    """Compare incoming snapshots against current SCD Type 2 rows."""
    now_iso = datetime.now(timezone.utc).isoformat()
    stats = {"unchanged": 0, "changed_or_new": 0, "expired": 0}

    for snap in snapshots:
        tv_id = snap["tmdb_id"]
        new_hash = build_state_hash(snap)

        current_row = next(
            (r for r in history_rows if r["tmdb_id"] == tv_id and r["is_current"]),
            None,
        )

        if current_row and current_row["state_hash"] == new_hash:
            stats["unchanged"] += 1
            continue

        if current_row:
            current_row["effective_to"] = now_iso
            current_row["is_current"] = False
            stats["expired"] += 1

        new_row = {
            "tmdb_id": tv_id,
            "name": snap.get("name"),
            "original_name": snap.get("original_name"),
            "first_air_date": snap.get("first_air_date"),
            "vote_average": snap.get("vote_average"),
            "vote_count": snap.get("vote_count"),
            "popularity": snap.get("popularity"),
            "streaming_by_region": snap.get("streaming_by_region"),
            "state_hash": new_hash,
            "effective_from": now_iso,
            "effective_to": None,
            "is_current": True,
        }
        history_rows.append(new_row)
        stats["changed_or_new"] += 1

    return history_rows, stats


def main() -> None:
    history_rows = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else []
    snapshots = [get_tv_snapshot(tv_id) for tv_id in KDRAMA_IDS]
    updated_rows, stats = apply_scd2(snapshots, history_rows)

    STATE_FILE.write_text(json.dumps(updated_rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print("SCD2 run summary:", stats)
    print(f"Total history rows stored: {len(updated_rows)}")


if __name__ == "__main__":
    main()