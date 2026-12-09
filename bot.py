import os, glob, time, requests, duckdb
from datetime import date
from urllib.parse import urlencode
from google import genai
from google.genai import errors, types

# --- config: secrets come from environment variables, never from this file ---
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
TG_TOKEN = os.environ.get("QA_BOT_TELEGRAM_TOKEN", "")
if not GEMINI_API_KEY or not TG_TOKEN:
    raise SystemExit("Set GEMINI_API_KEY and QA_BOT_TELEGRAM_TOKEN in the environment before starting the bot.")
ALLOWED = set()  # empty = public, anyone can use the bot. Add Telegram IDs here to restrict it, e.g. {1364052985}
RATE_LIMIT_SECONDS = 0.5  # minimum gap between one user's messages
DAILY_LIMIT = 40  # max questions per user per day (protects your Gemini quota)
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")  # works if this file sits in the repo root; otherwise set the full path with forward slashes

# 40 s timeout and no silent SDK retries, so one slow Gemini call can't hold up the bot for minutes
client = genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(
    timeout=40_000, retry_options=types.HttpRetryOptions(attempts=1)))

# --- pick a working model ONCE, then stick with it ---
# Set GEMINI_MODEL (e.g. gemini-2.5-flash) to skip the search below.
MODEL = os.environ.get("GEMINI_MODEL") or None
for m in ([] if MODEL else client.models.list()):
    name = m.name.replace("models/", "")
    if "generateContent" not in (m.supported_actions or []) or "flash" not in name:
        continue
    if any(x in name for x in ("image", "tts", "live", "audio", "embedding")):
        continue
    try:
        client.models.generate_content(model=name, contents="Say OK")
        MODEL = name
        break
    except Exception as e:
        print(name, "->", getattr(e, "code", type(e).__name__))
if MODEL is None:
    raise SystemExit("no working Gemini model found: check GEMINI_API_KEY")
print("using model:", MODEL)
# Gemini 2.5 Flash "thinks" before answering by default; off is much faster and plenty for SQL
GEN_CONFIG = types.GenerateContentConfig(thinking_config=types.ThinkingConfig(thinking_budget=0)) if "2.5-flash" in MODEL else None


def ask(prompt):
    for attempt in range(2):
        try:
            return client.models.generate_content(model=MODEL, contents=prompt, config=GEN_CONFIG).text or ""
        except errors.ServerError:
            if attempt:
                raise
            time.sleep(3)

# --- load the repo's CSVs into an in-memory DuckDB, then lock file access ---
con = duckdb.connect()
# flights/hotels: the base snapshot plus every newer one in data/snapshots/,
# keeping only the newest price seen for each flight or hotel stay
files = {
    "flights": (["cai_international_flights.csv", "snapshots/cai_flights_*.csv"],
                "destination, flight_date, airline, flight_number, departure_time"),
    "hotels": (["destination_hotels.csv", "snapshots/dest_hotels_*.csv"], "name, city, check_in, check_out"),
    "flights_history": (["historical_flights_3yrs.csv"], None),
    "hotels_history": (["historical_hotels_3yrs.csv"], None),
}
schema_txt = ""
for tbl, (fnames, key) in files.items():
    paths = [os.path.join(DATA_DIR, f).replace(chr(92), "/") for f in fnames]
    paths = [p for p in paths if "*" not in p or glob.glob(p)]
    src = f"read_csv_auto({paths}, union_by_name=true)"
    if key:
        src += f" QUALIFY row_number() OVER (PARTITION BY {key} ORDER BY collected_at DESC) = 1"
    con.execute(f"CREATE TABLE {tbl} AS SELECT * FROM {src}")
    cols = ", ".join(f"{r[0]} {r[1]}" for r in con.execute(f"DESCRIBE {tbl}").fetchall())
    schema_txt += f"{tbl}({cols})" + chr(10)
con.execute("SET enable_external_access=false")  # generated SQL can no longer read files
con.execute("SET lock_configuration=true")
snap = str(con.execute("SELECT max(collected_at) FROM flights").fetchone()[0])[:10]
print(schema_txt)
print("flight snapshot collected on", snap)

# --- telegram loop ---
api = f"https://api.telegram.org/bot{TG_TOKEN}"


def send(chat_id, text):
    try:
        requests.post(f"{api}/sendMessage", json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True}, timeout=20)
    except requests.exceptions.RequestException as e:
        print("telegram send error:", type(e).__name__)


me = requests.get(f"{api}/getMe", timeout=20).json()
if not me.get("ok"):
    raise SystemExit("Telegram rejected QA_BOT_TELEGRAM_TOKEN: " + str(me.get("description")))
requests.get(f"{api}/deleteWebhook", timeout=20)  # getUpdates does not work while a webhook is set
print("telegram bot: @" + me["result"]["username"])
offset = None
history = {}  # telegram user id -> last few exchanges (question, SQL, answer)
last_msg = {}  # telegram user id -> time of last message
daily = {}  # telegram user id -> (day, questions asked that day)
print("bot running, Ctrl+C to stop")

while True:
    try:
        r = requests.get(f"{api}/getUpdates", params={"timeout": 30, "offset": offset}, timeout=40).json()
    except (requests.exceptions.RequestException, ValueError) as e:
        print("telegram connection error:", type(e).__name__)
        time.sleep(5)
        continue
    if not r.get("ok"):
        print("telegram error:", r.get("description"))  # 409 Conflict = the bot is already running somewhere else
        time.sleep(5)
        continue
    updates = r.get("result", [])

    for u in updates:
        offset = u["update_id"] + 1
        msg = u.get("message")
        if not msg or "text" not in msg:
            continue
        chat_id, uid, question = msg["chat"]["id"], msg["from"]["id"], msg["text"]
        print("msg from", uid, ":", question)

        if ALLOWED and uid not in ALLOWED:
            send(chat_id, f"Not authorized. Your ID: {uid}")
            continue

        if question.strip().lower() == "/reset":
            history.pop(uid, None)
            send(chat_id, "Memory cleared.")
            continue

        if question.strip().lower() == "/start":
            send(chat_id, "Hi! Ask me about flights from Cairo and hotels at the destinations, e.g. 'cheapest flight to Dubai' or 'best hotels in Istanbul under 3000 EGP'. I remember your last few questions. Send /reset to start over.")
            continue

        now = time.time()
        if now - last_msg.get(uid, 0) < RATE_LIMIT_SECONDS:
            continue  # too fast, ignore
        last_msg[uid] = now
        day, count = daily.get(uid, (date.today(), 0))
        if day != date.today():
            day, count = date.today(), 0
        if count >= DAILY_LIMIT:
            send(chat_id, "Daily limit reached, try again tomorrow.")
            continue
        daily[uid] = (day, count + 1)

        try:
            today = date.today().isoformat()
            hist_txt = chr(10).join(f"User: {h['q']}" + chr(10) + f"SQL: {h['sql']}" + chr(10) + f"Answer: {h['a']}" for h in history.get(uid, []))

            # 1. question -> SQL
            retry_hint = ""
            for sql_try in range(2):  # one retry with a broader query if nothing matched
                sql_text = ask(f"""You write DuckDB SQL (read-only).
Tables:
{schema_txt}
Notes:
- flights: REAL Google Flights snapshots from Cairo (CAI); collected_at is when each price was seen (newest {snap}). Prices are in EGP (price_egp).
- hotels: REAL Google Hotels snapshots, EGP. total_price_egp is for the whole stay (check_in to check_out).
- flights_history and hotels_history: SYNTHETIC 3-year data, only for price-trend questions. Never use them for current prices.
- Today is {today}. For flight questions use the flights table and keep only flight_date >= '{today}' unless asked otherwise.
- When returning flights always SELECT destination, flight_date and collected_at. When returning hotels always SELECT name, city and collected_at.
Conversation so far (oldest first):
{hist_txt}
If the question refers to earlier messages (it, that, there, the cheapest one), resolve it using the conversation and the earlier SQL.
Return ONLY one SELECT query, no explanation, no markdown.
Question: {question}{retry_hint}""")
                fence = chr(96) * 3  # three backticks, built in code so copy/paste can't break the line
                query = sql_text.replace(fence + "sql", "").replace(fence, "").strip().rstrip(";")
                assert query.lower().startswith(("select", "with")), query
                print("sql:", query)

                # 2. run on the local data
                cur = con.execute(f"SELECT * FROM ({query}) LIMIT 30")
                cols = [d[0] for d in cur.description]
                data = [dict(zip(cols, r)) for r in cur.fetchall()]
                if data:
                    break
                retry_hint = chr(10) + f"Your previous query returned no rows: {query}" + chr(10) + "Write a broader query: drop extra filters (keep flight_date >= today for flights) and match places by destination code or city name."

            if not data:
                cities = ", ".join(r[0] for r in con.execute("SELECT DISTINCT destination_city FROM flights ORDER BY 1").fetchall())
                send(chat_id, "I couldn't find anything matching that in our data. Flights from Cairo are available to: " + cities + ".")
                print(f"answered in {time.time() - now:.0f}s (no rows)")
                continue

            # 3. rows -> answer
            ans = ask(f"""Answer the question using only this data. Be brief. Prices are in EGP.
Write dates as YYYY-MM-DD. Answer in a full sentence and, for flights, name the airline. Give only the answer itself: no notes, disclaimers or remarks about the data source (the bot adds its own note).
Question: {question}
Data: {data}""")
            reply = ans[:3000]
            # the bot adds the data-source note itself, so drop any the model wrote
            reply = chr(10).join(ln for ln in reply.splitlines()
                                 if not ln.strip() or ("synthetic" not in ln.lower() and "snapshot" not in ln.lower()
                                                       and ln.strip(" *-_"))).strip()
            if "history" in query.lower():
                reply += chr(10) + chr(10) + "Trends come from generated history data, not real fares."
            elif data:
                seen_on = str(data[0].get("collected_at") or snap)[:10]  # snapshot of the top result
                kind = "Hotel" if any(r.get("name") for r in data) and not any(r.get("flight_date") for r in data) else "Flight"
                reply += chr(10) + chr(10) + f"{kind} prices come from a snapshot taken on {seen_on}, so they may have changed."
            history.setdefault(uid, []).append({"q": question, "sql": query, "a": reply[:500]})
            history[uid] = history[uid][-4:]

            # 4. booking links, same patterns as the SmartFare dashboard (skipped for synthetic history)
            links = []
            if "history" not in query.lower():
                seen = set()
                for row in data:
                    dest, fdate = row.get("destination"), str(row.get("flight_date") or "")[:10]
                    if dest and fdate and (dest, fdate) not in seen and len(seen) < 3:
                        seen.add((dest, fdate))
                        orig = row.get("origin") or "CAI"
                        d = date.fromisoformat(fdate)
                        links.append(f"Flights {orig} to {dest} on {fdate}")
                        links.append("Google Flights: https://www.google.com/travel/flights?" + urlencode({"q": f"Flights from {orig} to {dest} on {fdate}"}))
                        links.append(f"Skyscanner: https://www.skyscanner.com/transport/flights/{orig.lower()}/{dest.lower()}/{d:%y%m%d}/")
                        links.append(f"Aviasales: https://www.aviasales.com/search/{orig}{d:%d%m}{dest}1")
                hotels_seen = set()
                for row in data:
                    hn, hc = row.get("name"), row.get("city")
                    if hn and hc and (hn, hc) not in hotels_seen and len(hotels_seen) < 3:
                        hotels_seen.add((hn, hc))
                        links.append(f"{hn}: https://www.google.com/travel/search?" + urlencode({"q": f"{hn} {hc}"}))
            if links:
                reply += chr(10) + chr(10) + "Booking links:" + chr(10) + chr(10).join(links)
        except errors.ClientError as e:
            print("gemini error:", e.code, str(e)[:300])
            reply = "The AI service is busy right now (Gemini rate limit). Please try again in a minute." if e.code == 429 else "Sorry, I couldn't answer that. Try rephrasing."
        except Exception as e:
            print("error:", type(e).__name__, str(e)[:300])
            print("last query:", locals().get("query"))
            reply = "Sorry, I couldn't answer that. Try rephrasing."

        send(chat_id, reply)
        print(f"answered in {time.time() - now:.0f}s")
