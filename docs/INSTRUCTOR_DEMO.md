# SmartFare — Instructor Demo Walkthrough

A 10–15 minute live walkthrough of the SmartFare course project prototype: ETL orchestration, Bronze → Silver → Gold warehouse testing, decision-focused ML with promotion gates, the interactive dashboard, price alerts, and automated CI tests.

Two ways to show the dashboard:

- **Public sample-data demo:** <https://smartfare.streamlit.app/> runs only the Streamlit app with sample data. Use it for Steps 2 and 3. It does not run the API, database, Prefect, or dbt, so Steps 1, 4, and 5 need the local Docker stack.
- **Local Docker stack:** everything below, with the dashboard at <http://localhost:8501>.

## Pre-Demo Checklist (2 Minutes Before Presenting)

Run from the repository folder on the presenting computer:

```cmd
docker compose ps
curl http://localhost:8000/health
docker compose exec api dbt test --project-dir /app/transform --profiles-dir /app/transform
```

Confirm all five containers (`postgres`, `prefect`, `api`, `ingestion-runner`, `streamlit`) are running, `/health` returns `{"status":"ok"}`, and all dbt tests pass.

Open three browser tabs side-by-side:
1. **Streamlit Dashboard:** <http://localhost:8501>
2. **FastAPI Swagger UI:** <http://localhost:8000/docs>
3. **Prefect UI:** <http://localhost:4200>

---

## Step 1 — Data Engineering & Medallion Warehouse (3 Minutes)

1. Show **Prefect UI** (`http://localhost:4200`) and explain the scheduled `smartfare-daily-ingest` flow:
   - Monthly partition maintenance (`raw.api_responses_yYYYYmMM`)
   - Daily USD FX ingestion (`public.fx_rates`)
   - Flight & Hotel collection with exponential backoff retries (`ingestion/http_retry.py`)
   - `dbt run` + `dbt test` quality gates
   - Nightly price-drop alert evaluation + Slack/Telegram failure alerting
2. Run a quick SQL verification in terminal to show live partitions, FX normalization, and Gold feature engineering:

   ```cmd
   docker compose exec postgres psql -U smartfare -d smartfare -c "SELECT inhrelid::regclass AS partition_name FROM pg_inherits WHERE inhparent = 'raw.api_responses'::regclass ORDER BY 1;"
   docker compose exec postgres psql -U smartfare -d smartfare -c "SELECT route_id, departure_date, currency_code, min_total_price, min_total_price_usd, z_score_vs_route_horizon, days_to_nearest_holiday FROM analytics_marts.ml_features_flight_pricing LIMIT 5;"
   ```

---

## Step 2 — Plan your trip: Recommendation, Booking Curve & Trip Cost (3 Minutes)

1. Open the dashboard, pick **Dubai** at the top, and stay on **Plan your trip**.
2. Choose a travel date in **When do you want to travel?** and read the verdict (**Book now**, **Wait a little**, or **Fair price**) with today's fare vs. the usual fare. Switch to a date further out to show the verdict change.
3. Show **Where to search**: the Aviasales, Google Flights, and Skyscanner buttons open each site's search for the chosen route and dates.
4. Scroll through the three analytics views:
   - **Cheapest dates to go:** flight plus hotel totals, lowest first, normalized via `public.fx_rates`.
   - **When fares are lowest:** the booking curve with the shaded 25th–75th percentile range by days before departure and a marker for the chosen dates.
   - **What a whole trip costs:** the flight + hotel USD heatmap across leaving dates and stays of 3, 5, 7, and 10 nights.
5. On the local stack only, point out the **Chance the fare drops** and **Possible low** tiles, and explain they are estimates (see Step 4). The public demo hides them because its numbers are sample values.

---

## Step 3 — Flight deals, Hotel deals, Price history & Price alerts (3 Minutes)

1. **Flight deals:** the lowest fare for each travel date from the Google Flights (SerpApi) snapshot, and the fares-by-day chart.
2. **Hotel deals:** sort by price or rating, lower the nightly budget slider, and tick **Free cancellation**.
3. **Price history:** pick travel dates to show how the lowest and typical fare moved across the days prices were collected.
4. **Price alerts** (local stack): create an alert for Dubai at a target such as `USD 210`, show it under **Your alerts**, then trigger an immediate check from the terminal:

   ```cmd
   curl -X POST http://localhost:8000/api/v1/alerts/check
   ```

   Matching alerts are posted to the Slack or Telegram channel configured in `.env`. On the public demo the page states that alerts are not saved.
5. *(Optional, API only)* Show affiliate click attribution, which the dashboard no longer uses:

   ```cmd
   curl -i "http://localhost:8000/api/v1/redirect/book?route_id=CAI-DXB&departure_date=YYYY-MM-DD&partner=aviasales&quoted_price=193.42&quoted_currency=USD"
   curl http://localhost:8000/api/v1/affiliate/stats
   ```

---

## Step 4 — Production ML Pipeline & Honest Cold-Start Guardrails (3 Minutes)

1. Open the model scorecard from the API (the dashboard has no ML tab):

   ```cmd
   curl http://localhost:8000/api/v1/models/status
   ```

2. Highlight the engineering separation between **live warehouse readiness** and **synthetic backtesting**:
   - **Live Warehouse Gate:** `cold_start_insufficient_history` (`observation_days: 1`, `0` promoted routes) — proves the system refuses to overfit or serve fake live ML predictions without longitudinal history.
   - **3-Year Synthetic Prototype (12 Cairo routes, 15,249 validation rows):** Leakage-free expanding-window backtest (`observed_date + 14d < validation_start`) achieving **ROC-AUC `0.8231`**, **Precision `85.2%`**, **Brier `0.0691` vs. `0.0837` baseline**, and **P50 MAE `$17.02` vs. `$26.25` baseline**.
3. Run the FastAPI ML decision endpoint live in terminal to show classifier + quantile band consistency:

   ```cmd
   curl "http://localhost:8000/api/v1/routes/CAI-DXB/ml-decision?departure_date=YYYY-MM-DD&allow_synthetic_prototype=true"
   ```

---

## Step 5 — Automated Quality & CI Verification (2 Minutes)

Run the linter and `pytest` suite covering retry/backoff logic, leakage-free backtesting, affiliate URL attribution, and FastAPI routes:

```cmd
docker compose exec api ruff check api dashboard ingestion ml tests
docker compose exec api pytest -v
```

Conclude by noting `.github/workflows/ci.yml` executes `ruff check`, `pytest`, and `dbt parse` automatically on every GitHub push.
