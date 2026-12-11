import time
from sqlalchemy import create_engine,text
import pandas as pd
from pathlib import Path
from datetime import datetime
import os
from dotenv import load_dotenv
import requests
import json


env_path = Path("/home/deploy/webscrapers/bands_fb_scrapers/ma_bands_fb_scrapers/.env")

load_dotenv()
load_dotenv(dotenv_path=env_path)

csv_path = (
    "/home/deploy/data/scrapers/cz_clubs_web_events/"
    "garageclub/garageclub_events.csv"
)


df_events = pd.read_csv(csv_path, encoding="utf-8-sig")
# Keep only the part before the first hyphen
df_events["event_name_clean"] = (
    df_events["event_name"]
    .str.split("-", n=1)
    .str[0]
    .str.strip()
    .str.lower()
)

# Website events
website_events = (
    df_events[["event_name_clean", "event_date"]]
    .reset_index(drop=True)
    .copy()
)

website_events["id"] = website_events.index
website_events = website_events.rename(
    columns={"event_name_clean": "event_name"}
)

# =========================================================
# CONFIG
# =========================================================
DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME")

engine = create_engine(
    f"postgresql+psycopg2://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

query = text("""
    SELECT LOWER(TRIM(SPLIT_PART(title, '-', 1))) AS event_name,event_url,event_date from dim_venues_fb_events_contents WHERE venue_id=51;""")

with engine.connect() as conn:
    df_urls = pd.read_sql(query, conn)

db_urls = set(
    df_urls[["event_name","event_date","event_url"]]
    .dropna()
)

# Facebook events
facebook_events = (
    df_urls[["event_name", "event_date"]]
    .reset_index(drop=True)
    .copy()
)

facebook_events["id"] = facebook_events.index

# Convert dates to strings
for df in [website_events, facebook_events]:
    df["event_date"] = pd.to_datetime(
        df["event_date"], errors="coerce"
    ).dt.strftime("%Y-%m-%d")

# Prepare numbered lists
website_list = website_events.to_dict("records")
facebook_list = facebook_events.to_dict("records")

#print(website_list)
#print(facebook_list)
# Join by date
date_candidates = website_events.merge(
    facebook_events,
    on="event_date",
    how="inner",
    suffixes=("_website", "_facebook")
)

print(date_candidates[
    ["event_name_website", "event_name_facebook", "event_date"]
])

# 2. Prepare candidate pairs for Ollama
candidate_events = date_candidates[
    ["id_website", "event_name_website",
     "id_facebook", "event_name_facebook"]
].rename(columns={
    "id_website": "id_a",
    "id_facebook": "id_b"
}).to_dict("records")

# 3. Send all candidates to Ollama in ONE request
# Use the simplified prompt from above.

# --------------------------------------------------
# SETTINGS
# --------------------------------------------------

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen3:0.6b"

results = []

# --------------------------------------------------
# PROCESS EACH CANDIDATE PAIR SEPARATELY
# --------------------------------------------------

for i, pair in enumerate(candidate_events, start=1):

    print("\n" + "=" * 60)
    print(f"PAIR {i}/{len(candidate_events)}")
    print("=" * 60)

    print("Website:", pair["event_name_website"])
    print("Facebook:", pair["event_name_facebook"])

    prompt = f"""
You compare event titles.

Decide whether these two titles describe the SAME event.

WEBSITE EVENT:
{pair["event_name_website"]}

FACEBOOK EVENT:
{pair["event_name_facebook"]}

RULES:
1. Minor wording, punctuation and capitalization differences are allowed.
2. Additional descriptive text is allowed.
3. Different performances, concerts, parties or activities are NOT the same event.
4. Sharing a date or a general event category is NOT enough.
5. Compare the actual identity of the event.

Return exactly this JSON object.
Do not omit any fields.
Do not add explanations or other text.

{{
    "id_a": {int(pair["id_a"])},
    "id_b": {int(pair["id_b"])},
    "match": true
}}

Use false if the events are different.
"""

    try:

        response = requests.post(
            OLLAMA_URL,
            json={
                "model": MODEL,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "options": {
                    "temperature": 0.0,
                    "seed": 42,
                    "num_ctx": 4096,
                    "num_predict": 500
                }
            },
            timeout=300
        )

        print("\nHTTP status:", response.status_code)

        response.raise_for_status()

        data = response.json()

        # Show timing and generation information
        print("Done:", data.get("done"))
        print("Done reason:", data.get("done_reason"))

        if data.get("total_duration") is not None:
            print(
                "Duration:",
                round(data["total_duration"] / 1_000_000_000, 2),
                "seconds"
            )

        # Extract model response
        raw_answer = data.get("response", "").strip()

        print("\nRAW OLLAMA ANSWER:")
        print(repr(raw_answer))

        # Check for empty response
        if not raw_answer:
            print("\nWARNING: Ollama returned an empty response.")

            results.append({
                "id_a": str(pair["id_a"]),
                "id_b": str(pair["id_b"]),
                "match": None,
                "error": "Empty Ollama response"
            })

            continue

        # Parse JSON
        parsed = json.loads(raw_answer)

        # Validate returned IDs and match field
        if not isinstance(parsed, dict):
            raise ValueError("Response is not a JSON object")

        if str(parsed.get("id_a")) != str(pair["id_a"]):
            raise ValueError("Website ID does not match input")

        if str(parsed.get("id_b")) != str(pair["id_b"]):
            raise ValueError("Facebook ID does not match input")

        if not isinstance(parsed.get("match"), bool):
            raise ValueError("Match must be true or false")

        results.append(parsed)

        print("\nPARSED RESULT:")
        print(json.dumps(parsed, indent=4))

    except requests.exceptions.RequestException as e:

        print("\nHTTP / CONNECTION ERROR:", str(e))

        if getattr(e, "response", None) is not None:
            print("Response body:", e.response.text[:3000])

        results.append({
            "id_a": str(pair["id_a"]),
            "id_b": str(pair["id_b"]),
            "match": None,
            "error": str(e)
        })

    except (json.JSONDecodeError, ValueError) as e:

        print("\nJSON / VALIDATION ERROR:", str(e))

        results.append({
            "id_a": str(pair["id_a"]),
            "id_b": str(pair["id_b"]),
            "match": None,
            "error": str(e)
        })

    except Exception as e:

        print("\nUNEXPECTED ERROR:", str(e))

        results.append({
            "id_a": str(pair["id_a"]),
            "id_b": str(pair["id_b"]),
            "match": None,
            "error": str(e)
        })

    time.sleep(0.5)


# --------------------------------------------------
# FINAL RESULTS
# --------------------------------------------------

print("\n" + "=" * 60)
print("FINAL RESULTS")
print("=" * 60)

final_output = {"results": results}

print(json.dumps(
    final_output,
    indent=4,
    ensure_ascii=False
))


# --------------------------------------------------
# SAVE RESULTS
# --------------------------------------------------

with open("ollama_matching_results.json", "w", encoding="utf-8") as f:
    json.dump(
        final_output,
        f,
        indent=4,
        ensure_ascii=False
    )

print("\nResults saved to ollama_matching_results.json")
