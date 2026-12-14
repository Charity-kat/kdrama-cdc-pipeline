# K-Drama CDC Data Engineering Pipeline
![K-Drama CDC Pipeline](banner.png)
A containerized Change Data Capture (CDC) data pipeline that extracts K-Drama metadata and regional streaming availability from the TMDB API, archives raw snapshots to **Azure Blob Storage** (Bronze layer), and maintains **Slowly Changing Dimension (SCD) Type 2** historical tracking in **Azure SQL Database** (Gold layer).

## Architecture Overview

1. **Extract (`extract.py`)**: Fetches TV show metadata and regional watch providers (`ZA`, `KR`, `US`) from the TMDB API for configured K-Drama titles (such as *Lovely Runner* and *Squid Game*).
2. **Bronze Layer (Azure Blob Storage)**: Uploads raw, timestamped JSON snapshots into the `raw-tmdb` container on the Azure storage account.
3. **Transform & Gold Layer (`transform_scd2.py`, `pipeline.py`)**: Compares incoming records against current active rows in `dbo.DimKDramaStreaming` on Azure SQL Database (`KDramaCDCWarehouse`), expiring changed records (`IsCurrent = 0`, setting `ValidTo`) and inserting new or updated versions (`IsCurrent = 1`, setting `ValidFrom`).
4. **Containerization (`Dockerfile`, `requirements.txt`)**: Packages the pipeline on `python:3.12-slim` with `unixodbc`, `unixodbc-dev`, `libgssapi-krb5-2`, and **Microsoft ODBC Driver 18 for SQL Server** for reliable Linux-to-Azure-SQL connectivity.

## Project Structure

```text
kdrama-cdc-pipeline/
├── .dockerignore
├── .gitignore
├── Dockerfile
├── extract.py
├── pipeline.py
├── requirements.txt
└── transform_scd2.py
## Prerequisites

- **Docker** (for containerized execution) or **Python 3.12+** with **Microsoft ODBC Driver 18 for SQL Server** (for local execution)
- **TMDB API Key**
- **Azure Blob Storage** container (`raw-tmdb`)
- **Azure SQL Database** (`KDramaCDCWarehouse`) with `dbo.DimKDramaStreaming` initialized

## Configuration (`.env`)

Create a `.env` file in the project root (excluded from Git via `.gitignore` and Docker build context via `.dockerignore`):

```env
TMDB_API_KEY=your_tmdb_api_key
AZURE_STORAGE_CONNECTION_STRING=your_azure_blob_connection_string
AZURE_STORAGE_CONTAINER=raw-tmdb
AZURE_SQL_SERVER=your-server.database.windows.net
AZURE_SQL_DATABASE=KDramaCDCWarehouse
AZURE_SQL_USERNAME=your_sql_username
AZURE_SQL_PASSWORD=your_sql_password
```

## Running with Docker

Build the image:

```bash
docker build -t kdrama-cdc-pipeline .
```

Run the pipeline end-to-end:

```bash
docker run --rm --env-file .env kdrama-cdc-pipeline
```

## Running Locally (Without Docker)

```bash
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
python pipeline.py
```

## Data Quality & SCD Type 2 Notes

- **Verified TMDB IDs**: Ensures accurate TV series matching (for example, *Lovely Runner* uses TMDB TV ID `230923`).
- **Serverless SQL Wake-Up**: On serverless Azure SQL tiers, an initial connection after idle periods may return transient availability errors (`40613`) while the database resumes; retrying once the database is online completes the SCD Type 2 run.
