# SmartFare

SmartFare is a course project prototype that analyzes flight and hotel prices from Cairo to help travelers compare options and decide when to travel or book. It demonstrates data collection, ETL, a data warehouse, analytics, and a travel-planning dashboard; it is not a commercial product, and its public demo uses sample data, so it does not provide reliable live-price predictions.

Technically, SmartFare is a Docker-based travel-price analytics prototype. It includes a PostgreSQL warehouse, dbt transformations, Prefect ingestion flows, a FastAPI backend, and a Streamlit dashboard. The dashboard currently has five sections: trip planning, flight deals, hotel deals, price history, and price alerts. Its public demo can use sample data; it is not a live fare-search or booking service.

## Architecture Overview

- **Automated Ingestion & Resilience (`ingestion/`):**
  - Flight collectors supporting `mock`, `amadeus`, and `travelpayouts`.
  - Hotel collectors supporting `mock`, `serpapi` (Google Hotels), and `amadeus` (v3 Hotel Offers).
  - Daily USD-base exchange rate ingestion (`open.er-api.com`) into `public.fx_rates`.
  - Shared exponential backoff with jitter (`ingestion/http_retry.py`) on HTTP `429`, `5xx`, and network timeouts.
  - Automated monthly partition maintenance (`ingestion/partitions.py`) on `raw.api_responses`.
  - Slack webhook and Telegram bot alerting (`ingestion/alerts.py`) for pipeline failures and price-drop triggers (`ingestion/alert_checker.py`).
- **Bronze → Silver → Gold Warehouse (`transform/`):**
  - **Bronze:** `raw.api_responses` (monthly range-partitioned), `public.ingestion_request_log`, `public.fx_rates`, `public.click_events`, `public.price_alerts`.
  - **Silver:** `stg_flight_responses`, `stg_hotel_price_observations`, `stg_fx_rates`, `int_deduplicated_flights` (exact + codeshare itinerary deduplication), and `int_flight_price_quality` (USD-normalized anomaly & spike flagging).
  - **Gold:** `dim_date` (Egypt/destination holidays, school breaks, days-to-holiday), `dim_route`, `dim_hotel`, incremental `fct_flight_price_observations`, incremental `fct_hotel_price_observations`, `quarantined_observations`, `ml_features_flight_pricing`, and `ops_ingestion_completeness` (95% route coverage SLA).
- **Decision-Focused ML & Model Registry (`ml/`):**
  - Binary classifier (`y_will_drop`: probability of a >=7% fare drop in the next 14 days) and `p10` / `p50` / `p90` quantile regressors (`HistGradientBoosting`), plus flight and hotel lead-time curve models.
  - Leakage-free expanding-window backtesting (`observed_date + 14d < validation_start`) evaluating Brier score, ROC-AUC, Precision, P50 MAE, and **Simulated Traveler Regret ($)**.
  - Automatic per-route promotion gate (`>=5%` gain over statistical baseline) keeping the live warehouse safely in Phase 1 cold-start baseline until sufficient daily history accumulates.
  - Serialized `.joblib` artifacts and `scorecard.json` loaded by FastAPI at startup with hot-reload (`POST /api/v1/models/reload`).
- **API & Dashboard (`api/`, `dashboard/`):**
  - Interactive Plotly **Booking Curve** (25th–75th percentile price range by days before departure) and **Total Trip Cost Heatmap** (Flight + Hotel USD matrix across stay lengths).
  - Direct search links from the dashboard to Aviasales, Google Flights, and Skyscanner for the selected route and dates.
  - **Price Drop Alerts** (`POST /api/v1/alerts`, `POST /api/v1/alerts/check`) checked in the daily Prefect flow and posted to the installation's Slack or Telegram channel.
  - API-only extras not shown in the dashboard: affiliate redirect logging with `sub_id` (`GET /api/v1/redirect/book`), conversion attribution (`POST /api/v1/affiliate/conversions`), and the ML model scorecard (`GET /api/v1/models/status`).

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` and set a strong local `POSTGRES_PASSWORD`.
2. Start the full stack:

   ```cmd
   docker compose up --build -d
   ```

3. If upgrading an existing PostgreSQL volume, apply migrations `003` and `004`:

   ```cmd
   docker compose exec -T postgres psql -U smartfare -d smartfare < db\migrations\003_fx_rates.sql
   docker compose exec -T postgres psql -U smartfare -d smartfare < db\migrations\004_click_events_and_alerts.sql
   ```

4. Populate FX rates, SerpApi snapshots, and build/test the dbt warehouse:

   ```cmd
   docker compose exec ingestion-runner python -m ingestion.partitions
   docker compose exec ingestion-runner python -m ingestion.fx_rates
   docker compose exec ingestion-runner python -m ingestion.import_serpapi_snapshots /app/data/cai_international_flights.csv /app/data/destination_hotels.csv
   docker compose exec api dbt run --full-refresh --project-dir /app/transform --profiles-dir /app/transform
   docker compose exec api dbt test --project-dir /app/transform --profiles-dir /app/transform
   ```

5. *(Optional)* Generate the 3-year synthetic historical datasets from the SerpApi baselines (`scripts/build_historical_flights.py` and `scripts/build_historical_hotels.py`), train the ML registry inside Docker, and reload FastAPI:

   ```cmd
   python scripts\build_historical_flights.py --baseline data\cai_international_flights.csv --out data\historical_flights_3yrs.csv --rows-per-year 30000
   python scripts\build_historical_hotels.py --baseline data\destination_hotels.csv --out data\historical_hotels_3yrs.csv --rows-per-year 30000
   docker compose exec ingestion-runner python -m ml.train
   curl -X POST http://localhost:8000/api/v1/models/reload
   ```

6. Open the services:
   - **Streamlit Dashboard:** <http://localhost:8501>
   - **FastAPI OpenAPI Docs:** <http://localhost:8000/docs>
   - **Prefect UI:** <http://localhost:4200>

## Dashboard Sections

The current `dashboard/app.py` interface has five sections:

1. **Plan your trip:** Select a destination and travel date; view the fare recommendation, booking-search links (Aviasales, Google Flights, Skyscanner), cheapest sample/observed travel dates, and charts.
2. **Flight deals:** Compare available fares by travel date.
3. **Hotel deals:** Browse hotel-price observations for the selected destination and stay dates.
4. **Price history:** Review recorded fare observations for the selected route and travel dates.
5. **Price alerts:** Create and remove a target-price alert. Alerts go to the installation's Slack or Telegram channel. In public demo mode the page states that alerts are not saved.

With the full stack running, **Plan your trip** also shows an estimated chance of a fare drop and a possible low price range; the public demo hides these because its values are sample numbers.

The sample-data mode is marked in the interface. Sample values are illustrative and must not be presented as live market prices or validated predictions. Some views require the API and database to be running with matching data; the standalone public Streamlit demo does not include those services.

## Public Dashboard Demo (Streamlit Community Cloud)

The Streamlit dashboard can be hosted as a **sample-data demonstration** without exposing a local computer or database. Live demo: <https://smartfare.streamlit.app/>. This mode uses deterministic illustrative responses from `dashboard/demo_data.py`; it does not fetch live prices, hides the fare-drop estimates, and does not save alerts.

1. Push the SmartFare repository to GitHub, then open [Streamlit Community Cloud](https://share.streamlit.io/) and choose **Create app**.
2. Select the SmartFare repository, the branch to publish, and `dashboard/app.py` as the app file.
3. In **Advanced settings → Secrets**, add:

   ```toml
   SMARTFARE_DEMO = "1"
   ```

4. Deploy. `dashboard/requirements.txt` contains the dashboard packages. The `.streamlit/secrets.toml` local secrets file is ignored by Git; enter deployment secrets in Streamlit's settings instead.

The public demo does not host the FastAPI service, PostgreSQL warehouse, Prefect, or dbt. Consequently its sample figures are not live fares and alerts are not saved or sent. The flight search links still open the real search sites. To show live warehouse results, deploy the API and database separately, then configure the dashboard with a reachable API URL and secure credentials.

## Telegram Q&A Bot (`bot.py`)

An optional Telegram bot answers questions about the project's flight and hotel CSV data. It uses Gemini to turn a question into read-only DuckDB SQL over the files in `data/`, runs the query, and replies in plain language. Answers come from the snapshot and synthetic datasets, not live fares.

Get a Gemini key at <https://aistudio.google.com/apikey> and a bot token from [@BotFather](https://t.me/BotFather) (`/newbot`). Then, from the repository root on Windows:

```cmd
pip install -r requirements-bot.txt
set GEMINI_API_KEY=your-gemini-key
set QA_BOT_TELEGRAM_TOKEN=your-bot-token
python bot.py
```

On macOS or Linux use `export NAME=value` instead of `set`. Optionally set `GEMINI_MODEL` (for example `gemini-2.5-flash`) to skip the start-up model search. The bot answers while the script runs; stop it with Ctrl+C. Only one copy can run per token.

Never put the keys in `bot.py` or commit them.

## API Endpoints

Interactive schema documentation is available at <http://localhost:8000/docs>:

| Endpoint | Description |
| :--- | :--- |
| `GET /health` | Service liveness check |
| `GET /api/v1/routes` | Tracked routes with price observations |
| `GET /api/v1/routes/{route_id}/departures` | Available departure/return date pairs |
| `GET /api/v1/routes/{route_id}/price-history` | Observed min and median fare time series |
| `GET /api/v1/routes/{route_id}/recommendation` | Phase 1 statistical or promoted ML **BOOK_NOW / WAIT / NEUTRAL** decision |
| `GET /api/v1/routes/{route_id}/cheapest-windows` | USD-normalized Flight + Hotel travel window rankings |
| `GET /api/v1/routes/{route_id}/booking-curve` | 25th–75th percentile booking curve by lead days |
| `GET /api/v1/routes/{route_id}/trip-heatmap` | Combined Flight + Hotel USD matrix across stay lengths |
| `GET /api/v1/routes/{route_id}/ml-decision` | Direct classifier & quantile regressor decision output |
| `GET /api/v1/models/status` & `POST /api/v1/models/reload` | Inspect scorecards and hot-reload `.joblib` artifacts |
| `GET /api/v1/predict/flight` & `/predict/hotel` | FastAPI lead-time curve predictions |
| `GET /api/v1/redirect/book` | Log `sub_id` click event and `302` redirect to booking partner |
| `POST /api/v1/affiliate/conversions` & `GET /api/v1/affiliate/stats` | Attribute affiliate commission by `sub_id` and compute RPM |
| `POST /api/v1/alerts`, `GET /api/v1/alerts`, `DELETE /api/v1/alerts/{id}`, `POST /api/v1/alerts/check` | Manage and evaluate target-price alerts |
| `GET /api/v1/serpapi/flights` & `/serpapi/hotels` | SerpApi snapshot marts |

## Prefect Orchestration

- **`smartfare-daily-ingest` (02:00 UTC daily):** `maintain-raw-partitions` → `ingest-daily-fx-rates` → `collect-flight-prices` → `collect-hotel-prices` → `dbt run` → `dbt test` → `check-price-drop-alerts`, with Slack/Telegram failure alerts.
- **`smartfare-weekly-train` (04:00 UTC Sunday):** Trains warehouse & prototype ML bundles, writes `scorecard.json`, and calls `POST /api/v1/models/reload`.

## Testing & CI

Run the automated test suite and linter inside Docker or locally:

```cmd
docker compose exec api pip install pytest pytest-asyncio ruff
docker compose exec api ruff check api dashboard ingestion ml tests
docker compose exec api pytest -v
```

GitHub Actions (`.github/workflows/ci.yml`) runs `ruff check`, `pytest -v`, and `dbt parse` automatically on every push and pull request.

## Data Provenance & Safety

- Mock and 3-year synthetic datasets (`data/historical_flights_3yrs.csv`, `data/historical_hotels_3yrs.csv`, `data/synthetic_*`) are strictly for engineering, backtesting, and demonstration—never present them as live market forecasts.
- Live warehouse ML promotion remains gated until real daily provider history passes walk-forward out-of-sample thresholds.
- Never commit `.env`, API tokens, webhook URLs, binary `.joblib` artifacts, or large generated CSVs.

See [WAREHOUSE_DESIGN.md](WAREHOUSE_DESIGN.md) and [INSTRUCTOR_DEMO.md](INSTRUCTOR_DEMO.md) for schema details and the live demonstration script.
