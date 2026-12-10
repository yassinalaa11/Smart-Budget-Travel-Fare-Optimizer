<p align="center">
  <img src="assets/smartfare-poster.png" alt="SmartFare project poster: Medallion data warehouse on Neon, daily GitHub Actions pipeline, ML forecasting, Telegram price alerts and Q&A bot" width="900">
</p>

# SmartFare — Smart Budget Travel & Fare Optimizer

## Submission contents

| Required item | Where to find it |
| --- | --- |
| **Project source code** | This repository: `ingestion/`, `transform/`, `ml/`, `api/`, `dashboard/`, `db/`, `bot.py` (see [Project structure](#project-structure)) |
| **Presentation** | [`docs/SmartFare Defense Slides.pptx`](<docs/SmartFare Defense Slides.pptx>) |
| **Infographic** | [`docs/SmartFare_Infographic.png`](docs/SmartFare_Infographic.png) (also shown at the top of this page) |
| **Project documentation** | This README, plus [`docs/`](docs/): Requirements Gathering, Literature Review, Project Planning & Management, Warehouse Design, Demo walkthrough (see [Project documents](#project-documents)) |

## Try it live

| | Link |
| --- | --- |
| **Live site** | **<https://smartfare.streamlit.app>** |
| **Telegram bot** (SmartFare Helper) | **<https://t.me/smartfare_alerts_bot>** |

> The live site runs on **real data**. Every day at **4 AM Cairo time** (02:00 UTC) a GitHub Actions pipeline collects Google Flights and Google Hotels prices through SerpApi, loads them into a **Neon PostgreSQL** warehouse, rebuilds it with dbt, checks price alerts and retrains the models. The Streamlit site runs the FastAPI service in-process and reads the warehouse directly. Creating a price alert sends a real Telegram message. See [How the live site runs](#how-the-live-site-runs). The same stack runs locally with Docker Compose.

**SmartFare** analyzes flight and hotel prices from **Cairo** to popular international destinations and helps travelers decide **where to go, when to travel and when to book**. Behind the dashboard sits a complete data-engineering pipeline: automated daily ingestion (GitHub Actions in the cloud, Prefect locally), a **Bronze → Silver → Gold** PostgreSQL warehouse built with dbt, ML fare-drop forecasting with a model registry, a FastAPI service and a five-tab Streamlit app.

The project was built by **Team 1** for the **DEPI (Digital Egypt Pioneers Initiative) Data Engineering track**, group **ALX5_AIS5_S3**. It is a course project prototype, not a commercial fare-search or booking service.

---

## At a glance

| Item | Value |
| --- | --- |
| Origin | Cairo (CAI) |
| Routes | 15 seeded Cairo routes (London, Paris, Frankfurt, Rome, Istanbul, Athens, Dubai, Doha, Abu Dhabi, Jeddah, Riyadh, Amman, New York, Toronto, Mumbai) |
| Live data | Daily SerpApi Google Flights + Google Hotels collection into the cloud warehouse |
| Real data | Real SerpApi Google Flights and Google Hotels prices for 12 destinations: the base files (~475 flight rows, ~240 hotel rows) plus the 6 Dec 2026 snapshot (~1,400 flight rows, ~710 hotel rows) |
| Historical data | 3-year synthetic series, ~89.9K flight rows + ~89.9K hotel rows (flagged `is_synthetic`) |
| Warehouse | PostgreSQL Medallion (Neon in the cloud, Docker locally): partitioned Bronze raw JSON, dbt Silver dedup & QA, dbt Gold star schema |
| ML | Fare-drop classifier + p10/p50/p90 quantile regressors, leakage-free backtest, per-route promotion gate |
| Orchestration | Cloud: GitHub Actions daily pipeline at 4 AM Cairo time (ingest, dbt, alerts, training). Local: Prefect daily ingest and weekly training |
| API | FastAPI with recommendation, booking-curve, heatmap, alerts and affiliate endpoints |
| Dashboard | Streamlit, 5 tabs: Plan your trip, Flight deals, Hotel deals, Price history, Price alerts |
| Alerts & Q&A | One Telegram bot, [SmartFare Helper](https://t.me/smartfare_alerts_bot): price-drop alerts plus Gemini travel Q&A; Slack only when a webhook is configured |
| Hosting | [smartfare.streamlit.app](https://smartfare.streamlit.app) on Streamlit Community Cloud + Neon + GitHub Actions, all on free plans |
| Local stack | 5 Docker services: `postgres`, `prefect`, `api`, `ingestion-runner`, `streamlit` |
| Quality | dbt tests, pytest suite, Ruff, GitHub Actions CI |

> **No API keys are needed to run it locally.** Every collector has a `mock` mode, so the Docker stack runs end to end without any provider credentials.

---

## How it works

```mermaid
flowchart LR
    A[Sources<br/>SerpApi Google Flights & Hotels<br/>Travelpayouts · CSVs] --> B[Collectors<br/>Python + FX rates]
    B --> C[Bronze<br/>raw JSON, partitioned]
    C --> D[dbt Silver<br/>dedup & QA]
    D --> E[dbt Gold<br/>star schema]
    E --> F[FastAPI<br/>ML & alerts]
    F --> G[Streamlit<br/>5-tab UI]
    P[GitHub Actions daily<br/>or Prefect locally] -.schedules.-> B
    P -.-> D
    F -.price drops / failures.-> S[Telegram / Slack]
```

1. **Ingest.** Every day the pipeline (GitHub Actions in the cloud, Prefect locally) runs the flight and hotel collectors (`serpapi`, `travelpayouts`, `mock`) and pulls daily USD exchange rates. HTTP calls retry with exponential backoff and jitter on `429`, `5xx` and timeouts.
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
| **Price alerts** | Set a target price and get a Telegram message when the fare drops to it. Slack appears as an option only when a Slack webhook is configured |

**Plan your trip** also shows the estimated chance of a fare drop and a likely low-price range from the trained models. Alerts are stored in the warehouse and checked by the daily pipeline, which sends the Telegram message when a fare reaches the target.

---

## Screenshots

Taken from the live site and the live Telegram bot.

**Plan your trip: BOOK / WAIT forecast** (Cairo to Doha, 6 days before departure)

![SmartFare live site: Book now recommendation for Cairo to Doha](assets/screenshots/site-book-now.png)

| Cheapest dates (flight + hotel) | Price alerts |
| --- | --- |
| ![Cheapest dates to go, flight plus hotel, lowest total first](assets/screenshots/site-cheapest-dates.png) | ![Price alert form and saved alerts](assets/screenshots/site-price-alerts.png) |

**SmartFare Helper on Telegram**

| Hotel question | Flight question + price alert |
| --- | --- |
| <img src="assets/screenshots/bot-hotels-qa.png" alt="Bot answering best hotels in Istanbul under 3000 EGP" width="320"> | <img src="assets/screenshots/bot-flight-and-alert.png" alt="Bot answering best flight to Istanbul, then a SmartFare price alert" width="320"> |

---

## Quick start

### 1. Requirements

- **Docker** and **Docker Compose**
- Python **3.12+** (only for the optional scripts and local tests)
- Internet access for the FX rates and, optionally, live provider APIs

### 2. Configure

```bash
git clone https://github.com/nhahub/NHA-5-029.git
cd NHA-5-029
cp .env.example .env        # Windows: copy .env.example .env
```

Edit `.env` and set a strong `POSTGRES_PASSWORD`. Leave the providers on `mock`, or add keys to collect live prices:

```dotenv
SMARTFARE_PROVIDER=mock            # mock | serpapi | travelpayouts
SMARTFARE_HOTEL_PROVIDER=mock      # mock | serpapi
SERPAPI_API_KEY=
TRAVELPAYOUTS_TOKEN=
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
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

A step-by-step presentation script is in [`docs/INSTRUCTOR_DEMO.md`](docs/INSTRUCTOR_DEMO.md).

---

## Project structure

```text
NHA-5-029/
├─ ingestion/               collectors, FX rates, retries, partitions, alerts
│  ├─ clients/              serpapi_flights, hotels (SerpApi), travelpayouts, mock, amadeus (reference)
│  ├─ flows/                Prefect flows: daily_ingest, train_models
│  ├─ run_pipeline.py       one-shot daily pipeline used by GitHub Actions
│  └─ bootstrap_db.py       prepares the cloud database (migrations, dimensions, snapshots)
├─ db/
│  ├─ migrations/           raw schema, dimensions, FX rates, clicks & alerts
│  └─ seed/                 routes, hotels and calendar seed data
├─ transform/               dbt project
│  └─ models/
│     ├─ staging/           Silver: stg_* models
│     ├─ intermediate/      Silver: dedup and price-quality checks
│     └─ marts/             Gold: star schema, ML features, ops metrics
├─ ml/                      features, training, backtesting, registry, artifact store
├─ api/                     FastAPI app
│  └─ routers/              predictions, recommendations, analytics, alerts, affiliate
├─ dashboard/               Streamlit app (runs the API in-process on the live site)
├─ scripts/                 3-year historical dataset builders
├─ data/                    SerpApi snapshots and synthetic datasets
│  └─ snapshots/            dated snapshots, e.g. 2026-12-06
├─ notebooks/               SerpApi live snapshot collection
├─ tests/                   ingestion, API and ML tests
├─ .github/workflows/       CI (Ruff, pytest, dbt parse) and the daily pipeline
├─ bot.py                   SmartFare Helper Q&A (Gemini + DuckDB)
├─ requirements-bot.txt     packages for the Q&A bot
├─ docker-compose.yml
├─ Dockerfile
├─ pyproject.toml
├─ docs/                    project documents
│  ├─ WAREHOUSE_DESIGN.md   schema details
│  ├─ INSTRUCTOR_DEMO.md    live demo walkthrough
│  ├─ SmartFare Defense Slides.pptx   defense presentation
│  ├─ SmartFare_Infographic.png       project infographic
│  └─ *.pdf                 Requirements Gathering, Literature Review, Project Planning & Management
├─ assets/                  infographic and screenshots/ of the live site and bot
└─ README.md
```

### Project documents

| Document | File |
| --- | --- |
| Defense presentation (17 slides, PowerPoint) | [`docs/SmartFare Defense Slides.pptx`](<docs/SmartFare Defense Slides.pptx>) |
| **Project infographic** | [`docs/SmartFare_Infographic.png`](docs/SmartFare_Infographic.png) |
| Requirements Gathering | [`docs/Requirements Gathering - Smart Budget Travel & Fare Optimizer.pdf`](<docs/Requirements Gathering - Smart Budget Travel & Fare Optimizer.pdf>) |
| Literature Review | [`docs/Literature Review - Smart Budget Travel & Fare Optimizer.pdf`](<docs/Literature Review - Smart Budget Travel & Fare Optimizer.pdf>) |
| Project Planning & Management | [`docs/Project Planning & Management - Smart Budget Travel & Fare Optimizer.pdf`](<docs/Project Planning & Management - Smart Budget Travel & Fare Optimizer.pdf>) |
| Warehouse design | [`docs/WAREHOUSE_DESIGN.md`](docs/WAREHOUSE_DESIGN.md) |
| Live demo walkthrough | [`docs/INSTRUCTOR_DEMO.md`](docs/INSTRUCTOR_DEMO.md) |

---

## Data

| File | Contents |
| --- | --- |
| `data/cai_international_flights.csv` | Real SerpApi Google Flights snapshot from Cairo |
| `data/destination_hotels.csv` | Real SerpApi Google Hotels snapshot for the same destinations |
| `data/snapshots/cai_flights_2026-12-06.csv` | Real Google Flights snapshot taken on 6 Dec 2026 |
| `data/snapshots/dest_hotels_2026-12-06.csv` | Real Google Hotels snapshot taken on 6 Dec 2026 |
| `data/historical_flights_3yrs.csv` | 3-year synthetic flight series built from the snapshot baseline |
| `data/historical_hotels_3yrs.csv` | 3-year synthetic hotel series built from the snapshot baseline |
| `data/synthetic_*` | Calibrated synthetic data for engineering and backtesting |

Data quality rules enforced in the warehouse:

- every price is normalized to USD with the daily FX rate;
- duplicate and codeshare itineraries are removed;
- anomalous prices and spikes are flagged and moved to `quarantined_observations`;
- dbt tests must pass before the Gold layer is used;
- synthetic rows are flagged and never presented as live market prices.

More detail: [`docs/WAREHOUSE_DESIGN.md`](docs/WAREHOUSE_DESIGN.md).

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
| Data sources | SerpApi (Google Flights / Hotels), Travelpayouts, open.er-api.com FX |
| Ingestion & orchestration | Python, httpx, GitHub Actions (daily pipeline), Prefect 2 (local) |
| Storage | PostgreSQL with monthly range partitions (Neon in the cloud) |
| Transformation | dbt-core, dbt-postgres |
| ML | scikit-learn, pandas, NumPy, joblib |
| Backend | FastAPI, Uvicorn, Pydantic, asyncpg |
| Frontend | Streamlit, Plotly |
| Alerts | Telegram Bot API, Slack webhooks (optional) |
| Q&A bot | Gemini + DuckDB (`bot.py`) |
| Testing & CI | pytest, Ruff, dbt tests, GitHub Actions |
| Deployment | Streamlit Community Cloud, Neon, GitHub Actions, Docker Compose (local) |

---

## Telegram bot: SmartFare Helper

One Telegram bot, **SmartFare Helper** ([@smartfare_alerts_bot](https://t.me/smartfare_alerts_bot)), does two jobs:

1. **Price alerts.** It delivers the alert messages from the site and the daily pipeline when a fare reaches your target.
2. **Travel Q&A.** It answers plain-language questions about flights and hotels from Cairo.

To use one bot for both, set the same token as `TELEGRAM_BOT_TOKEN` (alerts) and `QA_BOT_TELEGRAM_TOKEN` (Q&A).

### Q&A

`bot.py` answers plain-language questions about the project's flight and hotel CSVs. Gemini turns the question into read-only DuckDB SQL, the bot runs it and replies with the answer. It reads the base snapshot plus every dated file in `data/snapshots/`, and the 3-year history files for trend questions. Snapshot answers say which day the prices were seen and include booking links; answers from the history files say they are synthetic.

Get a Gemini key at <https://aistudio.google.com/apikey> and a bot token from [@BotFather](https://t.me/BotFather) (`/newbot`), then run from the repository root:

```bash
pip install -r requirements-bot.txt
export GEMINI_API_KEY=your-gemini-key
export QA_BOT_TELEGRAM_TOKEN=your-bot-token
python bot.py
```

On Windows `cmd` use `set NAME=value` instead of `export`. Optionally set `GEMINI_MODEL` (for example `gemini-2.5-flash`) to skip the start-up model search. The bot answers only while the script runs, and only one copy can run per token.

---

## How the live site runs

Everything runs on free plans and needs no server of your own.

| Part | Where it runs | What it does |
| --- | --- | --- |
| Warehouse | [Neon](https://neon.com) PostgreSQL | Bronze, Silver and Gold schemas, alerts, click events and the trained model files |
| Pipeline | GitHub Actions, [`daily-pipeline.yml`](.github/workflows/daily-pipeline.yml), daily at 4 AM Cairo time (02:00 UTC) | Partitions, FX rates, flight and hotel collectors, `dbt run` + `dbt test`, price-drop alert check, model training |
| Site + API | Streamlit Community Cloud | With `DATABASE_URL` in its secrets, the site runs the FastAPI service in-process and reads the warehouse directly |

Flights come from Google Flights through SerpApi (or Travelpayouts when `TRAVELPAYOUTS_TOKEN` is set); hotels come from Google Hotels through SerpApi. A normal day makes 2 flight searches and 1 hotel search, to stay inside SerpApi's free monthly allowance. A manual run from the Actions tab can backfill several dates per route (`flight_searches`, `flight_lead_days`, `hotel_searches` inputs) or only rebuild the warehouse (`skip_collection`).

Set-up, once:

1. **Database.** Create a Neon project and copy its connection string.
2. **GitHub.** In *Settings → Secrets and variables → Actions*, add `DATABASE_URL`, `SERPAPI_API_KEY`, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (optional: `TRAVELPAYOUTS_TOKEN`, `SLACK_WEBHOOK_URL`). Run **SmartFare daily pipeline** once from the Actions tab. Its first step, `python -m ingestion.bootstrap_db`, creates the tables, loads the dimensions and imports every SerpApi snapshot (insert-only, safe to rerun); then it collects, builds the warehouse and trains the models.
3. **Site.** On [Streamlit Community Cloud](https://share.streamlit.io/), create an app from this repository with `dashboard/app.py` as the app file, and add to its secrets:

   ```toml
   DATABASE_URL = "postgresql://user:password@ep-xxxx.neon.tech/neondb?sslmode=require"
   TELEGRAM_BOT_TOKEN = "your-bot-token"
   TELEGRAM_CHAT_ID = "your-chat-id"
   # SLACK_WEBHOOK_URL = ""   # set to also offer Slack alerts
   ```

   A separately hosted API also works: set `SMARTFARE_API_URL` instead of `DATABASE_URL`. Packages come from `dashboard/requirements.txt`, pinned to match the pipeline so the trained models load on the site.

Keep all of these values in GitHub and Streamlit secrets, never in the repository.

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
- Price alerts are stored in the warehouse's `public.price_alerts` table and sent only to the configured Telegram chat (or Slack webhook).

---

## Known limitations

- Live prices depend on provider free-plan quotas; without provider keys the collectors use mock data.
- Historical data is synthetic, generated from real snapshot baselines. ML results are for demonstration and backtesting, not real market forecasts.
- ML promotion stays gated until enough real daily provider history accumulates.
- Live collection depends on provider API quotas (Travelpayouts, SerpApi limits). Amadeus closed its self-service APIs in 2026, so its collector is kept only for reference.
- Affiliate tracking is API-only and not shown in the dashboard.

---

## Future work

SmartFare works end to end today, on real daily data, but it is a course prototype. These are the next steps to turn it into a real product.

### 1. Real revenue

The affiliate tracking engine already exists in the API (`sub_id` click logging, conversions, commission and RPM in `/api/v1/affiliate/stats`). To earn real money:

- **Affiliate commission on every booking.** Register a real Travelpayouts partner account, replace the demo `TRAVELPAYOUTS_MARKER`, and send every *Book* button in the dashboard through `/api/v1/redirect/book`, so each click is tracked and each booking pays a commission. Add hotel affiliate links the same way.
- **Trip bundles.** Combine the flight and the hotel with the lowest *total* trip cost (the trip-cost heatmap already computes this) into one bookable package, earning a commission on both parts.
- **Premium alerts (freemium).** Free users get a few price alerts; a small monthly plan gives unlimited routes, instant alerts and flexible-date alerts ("tell me the cheapest weekend in March").
- **Sponsored hotel listings**, clearly marked *Sponsored*, while the BOOK_NOW / WAIT recommendation stays neutral and data-driven.
- **B2B forecasts API.** Travel agencies and tour operators can pay for API access to the price forecasts, the price history, booking curves and cheapest-window analytics.
- **Partner promo codes or cashback** shared from the commission, so travelers have a reason to book through SmartFare.

### 2. More cities, in both directions

Today every route starts in Cairo. Routes are configuration (`ingestion/config.py`) and `dim_route` already stores an origin and a destination, so growing is mostly configuration and API quota:

- **More Egyptian origins**, such as Alexandria, Hurghada and Sharm El Sheikh.
- **Inbound routes into Cairo** (for example London → Cairo or Riyadh → Cairo) for tourists, expats and Egyptians abroad coming home.
- **Any origin to any destination** for users outside Egypt.
- **Spend the quota where demand is**: rank routes by searches and alerts, and move to a paid SerpApi plan or a bulk data source to cover more routes per day.

### 3. From local to global

| Local today | Global next |
| --- | --- |
| Origin fixed to Cairo | The user picks any origin |
| Price alerts go to one configured Telegram chat | Per-user alerts: each user links their own chat with `/start`, plus WhatsApp and email alerts |
| Prices compared in USD | Shown in the user's own currency (EGP, EUR, SAR, …) using the daily FX table already in the warehouse |
| English interface | Arabic and English, including Arabic answers from the Q&A bot |
| Seasons and holidays tuned to Egypt | Public and school holidays for every origin and destination country |
| One free-plan deployment | User accounts, saved trips and hosting that scales |
| Web site only | Mobile app (Android/iOS) with push notifications for price alerts |

### 4. Data, streaming and ML

- **Real-time streaming with Kafka.** Today prices are collected once a day in a batch. Next, collectors publish price events to Kafka topics, a stream consumer writes them to Bronze within seconds, and alerts fire as soon as a fare drops instead of waiting for the 4 AM run. The daily dbt build stays for the Silver and Gold layers.
- Re-train and re-validate the models on months of real daily history, and promote ML route by route once it beats the baseline.
- Add more providers to widen coverage and cross-check prices.
- Let the Q&A bot read the live Neon warehouse instead of the CSV files.
- Show the ingestion completeness SLA and data-quality results on an ops dashboard.

---

## Team

**Team 1 · DEPI Data Engineering track · ALX5_AIS5_S3**

| Member | Role |
| --- | --- |
| **Yassin Alaa El Din** (Team Leader) | Architecture, data collection and the cloud pipeline |
| **Mohamed Khaled** | FastAPI service and Streamlit dashboard |
| **Jana Elnagey** | dbt Silver and Gold layers and the star schema |
| **Peter Fadel** | ML models and the Telegram bot |

Instructor: **Mohamed Hamed**

Built for the DEPI (Digital Egypt Pioneers Initiative) graduation project.

## Credits

- Flight and hotel data: SerpApi (Google Flights, Google Hotels) and Travelpayouts.
- Cloud warehouse: Neon PostgreSQL. Scheduling: GitHub Actions. Hosting: Streamlit Community Cloud.
- Exchange rates: open.er-api.com.
- Booking search links: Aviasales, Google Flights, Skyscanner.
- AI for the SmartFare Helper Q&A: Google Gemini.
