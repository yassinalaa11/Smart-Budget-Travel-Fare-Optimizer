<p align="center">
  <img src="assets/smartfare-poster.png" alt="SmartFare project poster: Medallion data warehouse, ML forecasting, price alerts and affiliate tracking pipeline" width="900">
</p>

# SmartFare — Smart Budget Travel & Fare Optimizer

## Live Demo

**<https://smartfare.streamlit.app>**

> The public site runs on the **full pipeline**: a daily GitHub Actions job collects fares and FX rates into a cloud PostgreSQL warehouse, rebuilds it with dbt and checks price alerts, and the site reads it through the FastAPI service. Creating a price alert sends a real Telegram message. See [Running the public site on the full pipeline](#running-the-public-site-on-the-full-pipeline). The same stack runs locally with Docker Compose.

**SmartFare** analyzes flight and hotel prices from **Cairo** to popular international destinations and helps travelers decide **where to go, when to travel and when to book**. Behind the dashboard sits a complete data-engineering pipeline: automated ingestion with Prefect, a **Bronze → Silver → Gold** PostgreSQL warehouse built with dbt, ML fare-drop forecasting with a model registry, a FastAPI service and a five-tab Streamlit app.

The project was built by **Team 1** for the **DEPI (Digital Egypt Pioneers Initiative) Data Engineering track**, group **ALX5_AIS5_S3**. It is a course project prototype, not a commercial fare-search or booking service.

---

## At a glance

| Item | Value |
| --- | --- |
| Origin | Cairo (CAI) |
| Routes | 15 seeded Cairo routes (London, Paris, Frankfurt, Rome, Istanbul, Athens, Dubai, Doha, Abu Dhabi, Jeddah, Riyadh, Amman, New York, Toronto, Mumbai) |
| Real snapshots | SerpApi Google Flights + Google Hotels for 12 destinations (~475 flight rows, ~240 hotel rows) |
| Historical data | 3-year synthetic series, ~89.9K flight rows + ~89.9K hotel rows (flagged `is_synthetic`) |
| Warehouse | PostgreSQL Medallion: partitioned Bronze raw JSON, dbt Silver dedup & QA, dbt Gold star schema |
| ML | Fare-drop classifier + p10/p50/p90 quantile regressors, leakage-free backtest, per-route promotion gate |
| Orchestration | Prefect: daily ingest (02:00 UTC) and weekly training (Sunday 04:00 UTC) |
| API | FastAPI with recommendation, booking-curve, heatmap, alerts and affiliate endpoints |
| Dashboard | Streamlit, 5 tabs: Plan your trip, Flight deals, Hotel deals, Price history, Price alerts |
| Alerts | Slack webhook and Telegram bot for pipeline failures and price drops |
| Stack | 5 Docker services: `postgres`, `prefect`, `api`, `ingestion-runner`, `streamlit` |
| Quality | dbt tests, pytest suite, Ruff, GitHub Actions CI |

> **No API keys are needed for the demo.** Every collector has a `mock` mode, so the full stack runs end to end without any provider credentials.

---

## How it works

```mermaid
flowchart LR
    A[Sources<br/>Amadeus · Travelpayouts<br/>SerpApi · CSVs] --> B[Collectors<br/>Python + FX rates]
    B --> C[Bronze<br/>raw JSON, partitioned]
    C --> D[dbt Silver<br/>dedup & QA]
    D --> E[dbt Gold<br/>star schema]
    E --> F[FastAPI<br/>ML & alerts]
    F --> G[Streamlit<br/>5-tab UI]
    P[Prefect flows] -.schedules.-> B
    P -.-> D
    F -.price drops / failures.-> S[Slack / Telegram]
```

1. **Ingest.** Prefect runs the flight and hotel collectors (`mock`, `amadeus`, `travelpayouts`, `serpapi`) and pulls daily USD exchange rates. HTTP calls retry with exponential backoff and jitter on `429`, `5xx` and timeouts.
2. **Store (Bronze).** Every raw API response lands in `raw.api_responses`, range-partitioned by month for a full audit trail.
3. **Clean (Silver).** dbt deduplicates itineraries (exact and codeshare), normalizes prices to USD and flags anomalies and price spikes.
4. **Model (Gold).** A star schema with `dim_date`, `dim_route`, `dim_hotel`, `fct_flight_price_observations` and `fct_hotel_price_observations`, plus `ml_features_flight_pricing`, `quarantined_observations` and `ops_ingestion_completeness` (95% route-coverage SLA).
5. **Predict.** Models estimate the chance of a ≥7% fare drop in the next 14 days and a p10/p50/p90 price range. A model only replaces the statistical baseline on a route once it beats it by at least 5% in backtesting.
6. **Serve.** FastAPI exposes recommendations (**BOOK_NOW / WAIT / NEUTRAL**), booking curves, trip-cost heatmaps and alerts; the Streamlit dashboard presents them to the traveler.

---

## Dashboard

| Tab | What it shows |
| --- | --- |
| **Plan your trip** | Pick a destination and dates; get a booking recommendation, the cheapest travel dates, a booking curve, a flight + hotel cost heatmap and direct search links to Aviasales, Google Flights and Skyscanner |
| **Flight deals** | Compare available fares by travel date |
| **Hotel deals** | Browse hotel prices for the selected destination and stay dates |
| **Price history** | Review recorded fare observations for a route over time |
| **Price alerts** | Set a target price and get notified on Telegram (or Slack, where a webhook is set up) when the fare drops below it |

With the full stack running, **Plan your trip** also shows the estimated chance of a fare drop and a likely low-price range. The public demo hides these, because its values are sample numbers.

In the public demo, **Price alerts** keeps your alerts for the browser session and immediately sends a Telegram message that compares your target with the current sample fare. Slack is offered only when a Slack webhook is configured in the app's secrets.

---

## Quick start

### 1. Requirements

- **Docker** and **Docker Compose**
- Python **3.12+** (only for the optional scripts and local tests)
- Internet access for the FX rates and, optionally, live provider APIs

### 2. Configure

```bash
git clone https://github.com/yassinalaa11/Smart-Budget-Travel-Fare-Optimizer.git
cd Smart-Budget-Travel-Fare-Optimizer
cp .env.example .env        # Windows: copy .env.example .env
```

Edit `.env` and set a strong `POSTGRES_PASSWORD`. Leave the providers on `mock`, or add keys to collect live prices:

```dotenv
SMARTFARE_PROVIDER=mock            # mock | travelpayouts | amadeus
SMARTFARE_HOTEL_PROVIDER=mock      # mock | serpapi | amadeus
AMADEUS_CLIENT_ID=
AMADEUS_CLIENT_SECRET=
TRAVELPAYOUTS_TOKEN=
SERPAPI_API_KEY=
```

**Never commit `.env`.**

### 3. Run

```bash
docker compose up --build -d
```

### 4. Load data and build the warehouse

```bash
docker compose exec ingestion-runner python -m ingestion.partitions
docker compose exec ingestion-runner python -m ingestion.fx_rates
docker compose exec ingestion-runner python -m ingestion.import_serpapi_snapshots /app/data/cai_international_flights.csv /app/data/destination_hotels.csv
docker compose exec api dbt run --full-refresh --project-dir /app/transform --profiles-dir /app/transform
docker compose exec api dbt test --project-dir /app/transform --profiles-dir /app/transform
```

If you are upgrading an existing PostgreSQL volume, apply migrations `003` and `004` first:

```bash
docker compose exec -T postgres psql -U smartfare -d smartfare < db/migrations/003_fx_rates.sql
docker compose exec -T postgres psql -U smartfare -d smartfare < db/migrations/004_click_events_and_alerts.sql
```

### 5. Train the models (optional)

```bash
python scripts/build_historical_flights.py --baseline data/cai_international_flights.csv --out data/historical_flights_3yrs.csv --rows-per-year 30000
python scripts/build_historical_hotels.py --baseline data/destination_hotels.csv --out data/historical_hotels_3yrs.csv --rows-per-year 30000
docker compose exec ingestion-runner python -m ml.train
curl -X POST http://localhost:8000/api/v1/models/reload
```

### 6. Open

| Service | URL |
| --- | --- |
| Streamlit dashboard | <http://localhost:8501> |
| FastAPI docs (Swagger) | <http://localhost:8000/docs> |
| Prefect UI | <http://localhost:4200> |

### 7. Test

```bash
docker compose exec api pip install pytest pytest-asyncio ruff
docker compose exec api ruff check api dashboard ingestion ml tests
docker compose exec api pytest -v
```

A step-by-step presentation script is in [`INSTRUCTOR_DEMO.md`](INSTRUCTOR_DEMO.md).

---

## Project structure

```text
Smart-Budget-Travel-Fare-Optimizer/
├─ ingestion/               collectors, FX rates, retries, partitions, alerts
│  ├─ clients/              mock, amadeus, travelpayouts, hotels (SerpApi)
│  └─ flows/                Prefect flows: daily_ingest, train_models
├─ db/
│  ├─ migrations/           raw schema, dimensions, FX rates, clicks & alerts
│  └─ seed/                 routes, hotels and calendar seed data
├─ transform/               dbt project
│  └─ models/
│     ├─ staging/           Silver: stg_* models
│     ├─ intermediate/      Silver: dedup and price-quality checks
│     └─ marts/             Gold: star schema, ML features, ops metrics
├─ ml/                      features, training, backtesting, model registry
├─ api/                     FastAPI app
│  └─ routers/              predictions, recommendations, analytics, alerts, affiliate
├─ dashboard/               Streamlit app, theme and sample-data demo mode
├─ scripts/                 3-year historical dataset builders
├─ data/                    SerpApi snapshots and synthetic datasets
├─ notebooks/               SerpApi live snapshot collection
├─ tests/                   ingestion, API and ML tests
├─ .github/workflows/       CI: Ruff, pytest, dbt parse
├─ bot.py                   optional Telegram Q&A bot (Gemini + DuckDB)
├─ docker-compose.yml
├─ Dockerfile
├─ pyproject.toml
├─ WAREHOUSE_DESIGN.md      schema details
├─ INSTRUCTOR_DEMO.md       live demo walkthrough
└─ README.md
```

The project documents (Requirements Gathering, Literature Review, Project Planning & Management) are the PDFs in the repository root.

---

## Data

| File | Contents |
| --- | --- |
| `data/cai_international_flights.csv` | Real SerpApi Google Flights snapshot from Cairo |
| `data/destination_hotels.csv` | Real SerpApi Google Hotels snapshot for the same destinations |
| `data/historical_flights_3yrs.csv` | 3-year synthetic flight series built from the snapshot baseline |
| `data/historical_hotels_3yrs.csv` | 3-year synthetic hotel series built from the snapshot baseline |
| `data/synthetic_*` | Calibrated synthetic data for engineering and backtesting |

Data quality rules enforced in the warehouse:

- every price is normalized to USD with the daily FX rate;
- duplicate and codeshare itineraries are removed;
- anomalous prices and spikes are flagged and moved to `quarantined_observations`;
- dbt tests must pass before the Gold layer is used;
- synthetic rows are flagged and never presented as live market prices.

More detail: [`WAREHOUSE_DESIGN.md`](WAREHOUSE_DESIGN.md).

---

## API

Full interactive docs at <http://localhost:8000/docs>.

| Endpoint | Description |
| :--- | :--- |
| `GET /health` | Service liveness check |
| `GET /api/v1/routes` | Tracked routes with price observations |
| `GET /api/v1/routes/{route_id}/departures` | Available departure/return date pairs |
| `GET /api/v1/routes/{route_id}/price-history` | Observed min and median fare time series |
| `GET /api/v1/routes/{route_id}/recommendation` | **BOOK_NOW / WAIT / NEUTRAL** decision (baseline or promoted ML) |
| `GET /api/v1/routes/{route_id}/cheapest-windows` | Flight + hotel travel windows ranked by total USD cost |
| `GET /api/v1/routes/{route_id}/booking-curve` | 25th–75th percentile price by days before departure |
| `GET /api/v1/routes/{route_id}/trip-heatmap` | Flight + hotel cost matrix across stay lengths |
| `GET /api/v1/routes/{route_id}/ml-decision` | Raw classifier and quantile regressor output |
| `GET /api/v1/models/status` · `POST /api/v1/models/reload` | Model scorecards and hot reload |
| `GET /api/v1/predict/flight` · `/predict/hotel` | Lead-time curve predictions |
| `POST /api/v1/alerts` · `GET` · `DELETE /{id}` · `POST /check` | Manage and evaluate price alerts |
| `GET /api/v1/redirect/book` | Log a `sub_id` click and redirect to the booking partner |
| `POST /api/v1/affiliate/conversions` · `GET /api/v1/affiliate/stats` | Affiliate attribution and RPM |
| `GET /api/v1/serpapi/flights` · `/serpapi/hotels` | SerpApi snapshot marts |

---

## Machine learning

- **Classifier** `y_will_drop`: probability of a ≥7% fare drop within 14 days.
- **Quantile regressors** (`HistGradientBoosting`): p10 / p50 / p90 future price.
- **Lead-time curves** for flights and hotels.
- **Leakage-free backtest**: expanding window with `observed_date + 14d < validation_start`, scored on Brier score, ROC-AUC, precision, P50 MAE and **simulated traveler regret ($)**.
- **Promotion gate**: a route switches from the statistical baseline to ML only after a ≥5% improvement. Until real daily history builds up, the live warehouse stays on the baseline.
- Artifacts are saved as `.joblib` with a `scorecard.json` and loaded by FastAPI at startup.

---

## Tools used

| Layer | Tools |
| --- | --- |
| Data sources | Amadeus, Travelpayouts, SerpApi (Google Flights / Hotels), open.er-api.com FX |
| Ingestion | Python, httpx, Prefect 2 |
| Storage | PostgreSQL (monthly range partitions) |
| Transformation | dbt-core, dbt-postgres |
| ML | scikit-learn, pandas, NumPy, joblib |
| Backend | FastAPI, Uvicorn, Pydantic, asyncpg |
| Frontend | Streamlit, Plotly |
| Alerts | Slack webhooks, Telegram Bot API |
| Q&A bot | Gemini + DuckDB (optional `bot.py`) |
| Testing & CI | pytest, Ruff, dbt tests, GitHub Actions |
| Deployment | Docker, Docker Compose, Streamlit Community Cloud |

---

## Optional: Telegram Q&A bot

`bot.py` answers plain-language questions about the project's flight and hotel CSVs. Gemini turns the question into read-only DuckDB SQL, the bot runs it and replies with the answer. Answers come from the snapshot and synthetic datasets, not live fares.

Get a Gemini key at <https://aistudio.google.com/apikey> and a bot token from [@BotFather](https://t.me/BotFather) (`/newbot`), then run from the repository root:

```bash
pip install -r requirements-bot.txt
export GEMINI_API_KEY=your-gemini-key
export QA_BOT_TELEGRAM_TOKEN=your-bot-token
python bot.py
```

On Windows `cmd` use `set NAME=value` instead of `export`. Optionally set `GEMINI_MODEL` (for example `gemini-2.5-flash`) to skip the start-up model search. The bot answers only while the script runs, and only one copy can run per token.

---

## Deploying the public demo

The dashboard can be hosted on [Streamlit Community Cloud](https://share.streamlit.io/) as a sample-data demo:

1. Choose **Create app**, select this repository and set `dashboard/app.py` as the app file.
2. Under **Advanced settings → Secrets**, add:

   ```toml
   SMARTFARE_DEMO = "1"
   # Optional: send real alert messages from the demo
   TELEGRAM_BOT_TOKEN = "your-bot-token"
   TELEGRAM_CHAT_ID = "your-chat-id"
   SLACK_WEBHOOK_URL = ""   # set to also offer Slack
   ```

3. Deploy. Packages come from `dashboard/requirements.txt`. Keep these values in Streamlit's secrets, never in the repository.

## Running the public site on the full pipeline

Everything runs on free plans and needs no server of your own.

| Part | Where it runs | What it does |
| --- | --- | --- |
| Warehouse | [Neon](https://neon.com) PostgreSQL (free) | Bronze, Silver and Gold schemas, alerts, click events and the trained model files |
| Pipeline | GitHub Actions, [`daily-pipeline.yml`](.github/workflows/daily-pipeline.yml), daily at 02:00 UTC | Partitions, FX rates, flight and hotel collectors, `dbt run` + `dbt test`, price-drop alert check, model training (`python -m ingestion.run_pipeline`, `python -m ml.train`, `python -m ml.artifact_store upload`) |
| Site + API | Streamlit Community Cloud | With `DATABASE_URL` in its secrets, the site runs the FastAPI service in-process and reads the warehouse directly |

Flights come from Travelpayouts when `TRAVELPAYOUTS_TOKEN` is set, otherwise from Google Flights through SerpApi. With SerpApi alone, a day's run makes 2 flight searches and 1 hotel search, to stay inside the free plan's monthly allowance.

Set-up, once:

1. **Database.** Create a Neon project and copy its connection string.
2. **GitHub.** In *Settings → Secrets and variables → Actions*, add `DATABASE_URL`, `SERPAPI_API_KEY`, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (optional: `TRAVELPAYOUTS_TOKEN`, `SLACK_WEBHOOK_URL`). Run **SmartFare daily pipeline** once from the Actions tab: it creates the tables, loads the dimensions and SerpApi snapshots, collects, builds the warehouse and trains the models.
3. **Site.** In the Streamlit app's secrets, remove `SMARTFARE_DEMO` and add `DATABASE_URL` (keep the Telegram lines). A separately hosted API also works: set `SMARTFARE_API_URL` instead of `DATABASE_URL`.

To go back to sample data, set `SMARTFARE_DEMO = "1"` again.

### Databricks data source (optional)

The dashboard can also read the tracked flight and hotel data from Delta tables on Databricks (Free Edition works):

1. Load the CSVs in `data/` into `workspace.smartfare`:
   ```bash
   pip install databricks-sql-connector
   export DATABRICKS_SERVER_HOSTNAME=dbc-xxxx.cloud.databricks.com
   export DATABRICKS_HTTP_PATH=/sql/1.0/warehouses/xxxx
   export DATABRICKS_TOKEN=...   # personal access token, keep it out of Git
   python scripts/load_to_databricks.py
   ```
   This creates `cai_international_flights`, `destination_hotels`, `historical_flights` and `historical_hotels`.
2. Set `SMARTFARE_DATA_SOURCE = "databricks"` plus the three `DATABRICKS_*` values in Streamlit secrets (or `.env`).

In this mode the routes list, the flight and hotel snapshot tabs, price history and booking curves are queried from Databricks. Views that need the API or the ML models (recommendations, cheapest windows, trip heatmap, predictions) keep using sample data, and alerts work as in the demo.

---

## Security and privacy

- API keys, tokens and webhook URLs live only in `.env` or deployment secrets, never in code.
- `.env`, `.streamlit/secrets.toml`, `.joblib` artifacts and large generated files are ignored by Git.
- The Q&A bot asks Gemini for a single `SELECT` query and runs it over local CSV copies in an in-memory DuckDB.
- With `SMARTFARE_DEMO` set, the site keeps alerts only in the browser session; on the full pipeline they are stored in the warehouse's `public.price_alerts` table.

---

## Known limitations

- Live prices depend on provider free-plan quotas; without provider keys the collectors use mock data.
- Historical data is synthetic, generated from real snapshot baselines. ML results are for demonstration and backtesting, not real market forecasts.
- ML promotion stays gated until enough real daily provider history accumulates.
- Live collection depends on provider API quotas (Travelpayouts, SerpApi limits). Amadeus closed its self-service APIs in 2026, so its collector is kept only for reference.
- Affiliate tracking is API-only and not shown in the dashboard.

---

## Team

**Team 1 · DEPI Data Engineering track · ALX5_AIS5_S3**

- **Mohamed Khaled**
- **Yassin Alaa**
- **Jana Elnagey**
- **Peter Fadel**

Instructor: **Mohamed Hamed**

Built for the DEPI (Digital Egypt Pioneers Initiative) graduation project.

## Credits

- Flight and hotel data: SerpApi (Google Flights, Google Hotels), Amadeus and Travelpayouts APIs.
- Exchange rates: open.er-api.com.
- Booking search links: Aviasales, Google Flights, Skyscanner.
- AI for the optional Q&A bot: Google Gemini.
