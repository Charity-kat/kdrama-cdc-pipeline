import hashlib
import json
import os
from datetime import datetime, timezone
from azure.storage.blob import BlobServiceClient
from dotenv import load_dotenv
import pyodbc
from extract import KDRAMA_IDS, get_tv_snapshot

load_dotenv()

STORAGE_CONN_STR = os.getenv("AZURE_STORAGE_CONNECTION_STRING", "").strip()
BLOB_CONTAINER = os.getenv("AZURE_BLOB_CONTAINER", "raw-tmdb").strip()

SQL_SERVER = os.getenv("AZURE_SQL_SERVER", "").strip()
SQL_DATABASE = os.getenv("AZURE_SQL_DATABASE", "").strip()
SQL_USERNAME = os.getenv("AZURE_SQL_USERNAME", "").strip()
SQL_PASSWORD = os.getenv("AZURE_SQL_PASSWORD", "").strip()


def format_providers(providers_list: list[str]) -> str:
    """Convert ['Netflix', 'Viki'] into a clean comma-separated string, or 'None'."""
    return ", ".join(providers_list) if providers_list else "None"


def build_state_hash(row_payload: dict) -> str:
    canonical = json.dumps(row_payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def upload_raw_to_blob(snapshots: list[dict], run_ts: datetime) -> str:
    """Bronze Layer: Save raw JSON snapshot partitioned by UTC date."""
    blob_service = BlobServiceClient.from_connection_string(STORAGE_CONN_STR)
    date_folder = run_ts.strftime("%Y-%m-%d")
    time_tag = run_ts.strftime("%H%M%S")
    blob_path = f"bronze/{date_folder}/tmdb_kdrama_{time_tag}.json"

    blob_client = blob_service.get_blob_client(container=BLOB_CONTAINER, blob=blob_path)
    blob_client.upload_blob(
        json.dumps(snapshots, indent=2, ensure_ascii=False).encode("utf-8"),
        overwrite=True,
    )
    return blob_path


def get_sql_connection() -> pyodbc.Connection:
    if not all([SQL_SERVER, SQL_DATABASE, SQL_USERNAME, SQL_PASSWORD]):
        raise RuntimeError(
            "Missing one or more AZURE_SQL_* environment variables in .env."
        )

    conn_str = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={SQL_DATABASE};"
        f"UID={SQL_USERNAME};"
        f"PWD={SQL_PASSWORD};"
        "Encrypt=yes;"
        "TrustServerCertificate=no;"
    )
    
    return pyodbc.connect(conn_str, timeout=30)

def load_scd2_to_azure_sql(snapshots: list[dict], run_ts: datetime) -> dict:
    """Gold Layer: Upsert SCD Type 2 rows into dbo.DimKDramaStreaming."""
    stats = {"unchanged": 0, "inserted_new": 0, "expired_old": 0}
    now_naive_utc = run_ts.replace(tzinfo=None)

    with get_sql_connection() as conn:
        cursor = conn.cursor()

        for snap in snapshots:
            tmdb_id = snap["tmdb_id"]
            regions = snap.get("streaming_by_region", {})
            p_za = format_providers(regions.get("ZA", []))
            p_kr = format_providers(regions.get("KR", []))
            p_us = format_providers(regions.get("US", []))
            vote_avg = round(float(snap.get("vote_average") or 0.0), 2)

            tracked_fields = {
                "title": snap.get("name"),
                "vote_average": vote_avg,
                "providers_za": p_za,
                "providers_kr": p_kr,
                "providers_us": p_us,
            }
            new_hash = build_state_hash(tracked_fields)

            cursor.execute(
                """
                SELECT SurrogateKey, StateHash
                FROM dbo.DimKDramaStreaming
                WHERE TmdbId = ? AND IsCurrent = 1
                """,
                (tmdb_id,),
            )
            existing = cursor.fetchone()

            if existing and existing.StateHash.strip() == new_hash:
                stats["unchanged"] += 1
                continue

            if existing:
                cursor.execute(
                    """
                    UPDATE dbo.DimKDramaStreaming
                    SET EffectiveTo = ?, IsCurrent = 0
                    WHERE SurrogateKey = ?
                    """,
                    (now_naive_utc, existing.SurrogateKey),
                )
                stats["expired_old"] += 1

            cursor.execute(
                """
                INSERT INTO dbo.DimKDramaStreaming (
                    TmdbId, Title, OriginalTitle, FirstAirDate,
                    VoteAverage, VoteCount, Popularity,
                    ProvidersZA, ProvidersKR, ProvidersUS,
                    StateHash, EffectiveFrom, EffectiveTo, IsCurrent
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 1)
                """,
                (
                    tmdb_id,
                    snap.get("name"),
                    snap.get("original_name"),
                    snap.get("first_air_date") or None,
                    vote_avg,
                    snap.get("vote_count"),
                    snap.get("popularity"),
                    p_za,
                    p_kr,
                    p_us,
                    new_hash,
                    now_naive_utc,
                ),
            )
            stats["inserted_new"] += 1

        conn.commit()

    return stats


def main() -> None:
    run_ts = datetime.now(timezone.utc)
    snapshots = [get_tv_snapshot(tv_id) for tv_id in KDRAMA_IDS]

    blob_path = upload_raw_to_blob(snapshots, run_ts)
    print(f"[BRONZE] Uploaded raw snapshot -> {BLOB_CONTAINER}/{blob_path}")

    sql_stats = load_scd2_to_azure_sql(snapshots, run_ts)
    print(f"[GOLD] Azure SQL SCD2 summary -> {sql_stats}")


if __name__ == "__main__":
    main()