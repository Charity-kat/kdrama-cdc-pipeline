import json
import os
from datetime import datetime, timezone
from dotenv import load_dotenv
import requests

load_dotenv()

TMDB_API_KEY = os.getenv("TMDB_API_KEY", "").strip()
BASE_URL = "https://api.themoviedb.org/3"
REGIONS = ["ZA", "KR", "US"]

# Add or swap any TMDB TV IDs you want in your tracker
KDRAMA_IDS = [
    230923,  # Lovely Runner
    93405,   # Squid Game
]


def get_tv_snapshot(tv_id: int) -> dict:
    params = {"api_key": TMDB_API_KEY}

    details_res = requests.get(f"{BASE_URL}/tv/{tv_id}", params=params, timeout=15)
    details_res.raise_for_status()
    details = details_res.json()

    providers_res = requests.get(f"{BASE_URL}/tv/{tv_id}/watch/providers", params=params, timeout=15)
    providers_res.raise_for_status()
    results = providers_res.json().get("results", {})

    regional_providers = {}
    for region in REGIONS:
        region_block = results.get(region, {})
        flatrate = region_block.get("flatrate", [])
        streaming_names = sorted({
            item.get("provider_name").strip()
            for item in flatrate
            if item.get("provider_name")
        })
        regional_providers[region] = streaming_names

    return {
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "tmdb_id": tv_id,
        "name": details.get("name"),
        "original_name": details.get("original_name"),
        "first_air_date": details.get("first_air_date"),
        "vote_average": details.get("vote_average"),
        "vote_count": details.get("vote_count"),
        "popularity": details.get("popularity"),
        "streaming_by_region": regional_providers,
    }


def main() -> None:
    if not TMDB_API_KEY or TMDB_API_KEY == "PASTE_YOUR_KEY_HERE":
        raise RuntimeError("Missing TMDB_API_KEY in .env file.")

    snapshots = [get_tv_snapshot(tv_id) for tv_id in KDRAMA_IDS]
    print(json.dumps(snapshots, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()