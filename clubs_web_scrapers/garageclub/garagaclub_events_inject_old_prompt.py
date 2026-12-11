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
# Website events
website_events = (
    df_events[["event_name", "event_date"]]
    .reset_index(drop=True)
    .copy()
)

website_events["id"] = website_events.index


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
    SELECT title as event_name,event_url,event_date from dim_venues_fb_events_contents WHERE venue_id=51;""")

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

matches = []

prompt = f"""
You compare event titles.

For EACH candidate pair below, independently decide whether
the two titles describe the SAME event.

CANDIDATE PAIRS:
{json.dumps(candidate_events, ensure_ascii=False)}

IMPORTANT MATCHING RULES:

1. Compare the website event name with the Facebook event name.
2. Matching does not require identical wording.
   Minor differences, punctuation, capitalization, and additional
   descriptive text are allowed.
3. If the main event name clearly identifies the same event,
   return match=true.
4. If the events describe different performances, parties,
   concerts, or activities, return match=false.
5. Each Facebook event ID can be matched to at most ONE website event ID.
6. If multiple website events appear to match the same Facebook event,
   select only the strongest and clearest match.
7. Never assign the same Facebook event ID to multiple website events.
8. Do not invent matches merely because events share the same date.

IMPORTANT:
Evaluate every single pair.
Do not skip any pair.
Do not stop after finding a match.
Use the original IDs exactly as provided.

Return one result for EVERY candidate pair.

Return ONLY valid JSON in this structure:
{{
    "results": [
        {{
            "id_a": "original website ID",
            "id_b": "original Facebook ID",
            "match": true
        }}
    ]
}}

"""
print("\n========== PROMPT SENT TO OLLAMA ==========")
print(prompt)
print("===========================================\n")

try:
    response = requests.post(
        "http://localhost:11434/api/generate",
        json={
            "model": "qwen3:0.6b",
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {
                "temperature": 0.1,
                "seed": 42,
		"num_ctx": 4096,
		"top_k":20,
		"top_p": 0.9,
		"repeat_penalty":1.1
            }
        },
        timeout=300
    )

    response.raise_for_status()

    answer = json.loads(response.json()["response"])
    print("\n========== RAW OLLAMA RESPONSE ==========")
    print(response.text)
    print("=========================================\n")
    print("Ollama response:")
    print(json.dumps(answer, indent=4, ensure_ascii=False))

    results = answer.get("results", [])
    print("Number of results:", len(results))

    for item in results:
        print(
            "ID A:", item.get("id_a"),
            "| ID B:", item.get("id_b"),
            "| Match:", repr(item.get("match")),
            "| Type:", type(item.get("match"))
        )


    matches = [
        m for m in answer.get("results", [])
        if m.get("match") is True
    ]

    print("Extracted matches:")
    print(matches)

except (requests.RequestException, ValueError, TypeError, KeyError) as e:
    print(f"Ollama matching error: {e}")
    matches = []

# Create mapping DataFrame
df_mapping = pd.DataFrame(
    matches,
    columns=["id_a", "id_b", "match"]
)

print("\nMatched event IDs:")
print(df_mapping)

# Remove the incorrect match
df_mapping = df_mapping[
    ~((df_mapping["id_a"] == 4) & (df_mapping["id_b"] == 24))
].copy()

# Retrieve website data
website_data = df_events.reset_index(drop=True).iloc[
    df_mapping["id_a"].values
][["web_link", "entrance_fee"]].reset_index(drop=True)

# Retrieve Facebook event URLs
facebook_data = df_urls.reset_index(drop=True).iloc[
    df_mapping["id_b"].values
][["event_url"]].reset_index(drop=True)

# Combine into one update DataFrame
updates = pd.concat(
    [facebook_data, website_data],
    axis=1
)

print(updates.to_string(index=False))
