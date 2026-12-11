from bs4 import BeautifulSoup
import pandas as pd
import requests
from playwright.sync_api import sync_playwright
import time
from datetime import datetime
import re
from pathlib import Path

# ----------------------------
# PATH CONFIG
# ----------------------------
HOME = Path.home()
DATA_DIR = HOME / "data" / "scrapers" / "cz_clubs_web_events" / "rockcafe"
OUTPUT_DIR=DATA_DIR
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "rockcafe_events.csv"

# =========================
# CONFIGURATION
# =========================
timestamp = datetime.now().strftime("%Y-%m-%d")
base_url = "https://rockcafe.cz/en/hudba/"

# =========================
# 1. GET EVENT URLS
# =========================
print("Fetching event list...")
event_urls = []

response = requests.get(base_url, timeout=30)
response.encoding = "utf-8"
response.raise_for_status()

soup = BeautifulSoup(response.text, "lxml")
articles = [article.get("href") for article in soup.find_all("a", class_="list-item")]  # Limit to the first 5 articles
for article in articles:
    if article:
        event_urls.append(article)
        # print(article)

# Remove duplicate URLs while preserving order
event_urls = list(dict.fromkeys(event_urls))
counts = len(event_urls)
print(f"Found {counts} event URLs.")

# =========================
# 2. SCRAPE EVENT DETAILS
# =========================
results = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    for idx, url in enumerate(event_urls, start=1):
        print(f"Checking ({idx}/{counts}): {url}")

        fb_link = None
        event_title = None
        event_date = None
        event_time = None
        event_price = None

        try:
            page.goto(url, wait_until="networkidle", timeout=30000)
            soup = BeautifulSoup(page.content(), "lxml")

            # 1. Facebook link (safe lookup)
            fb_tag = soup.find("a", class_="facebook-link")
            if fb_tag and fb_tag.get("href"):
                fb_link = re.sub(r'(facebook\.com/events/)(?:.+/)?(\d+)/?.*', r'\1\2/', fb_tag["href"].strip())

            # 2. Title, Date, Time, Price
            right_div = soup.find("div", class_="right")
            if right_div:
                h1 = right_div.find("h1")
                if h1:
                    event_title = h1.get_text(strip=True)

                h3_tags = right_div.find_all("h3")
                if len(h3_tags) >= 1:
                    raw_dt = h3_tags[0].get_text(strip=True)  # e.g., "Pátek 11.9.2026, 19:00"
                    match = re.search(r'(\d{1,2}\.\d{1,2}\.\d{4})(?:,\s*(\d{1,2}:\d{2}))?', raw_dt)
                    if match:
                        event_date = datetime.strptime(match.group(1), "%d.%m.%Y").strftime("%Y-%m-%d")
                        event_time = match.group(2)
                    else:
                        event_date = raw_dt

                if len(h3_tags) >= 2:
                    event_price = h3_tags[1].get_text(strip=True)

            # print(f"  -> {event_date} | {event_time} | {event_title} | {event_price} | {fb_link}")

        except Exception as e:
            print(f"ERROR processing {url}: {e}")

        results.append({
            "event_name": event_title,
            "event_date": event_date,
            "event_time": event_time,
            "entrance_fee": event_price,
            "event_url": fb_link,
            "web_link": url,
            "snapshot_date": timestamp
        })

        time.sleep(1)

    browser.close()

df = pd.DataFrame(results)
df["title"]=df["event_name"]
df["date"]=df["event_date"]
df["venue_id"]=78
df["duration"]=""
df["status"]="ok"
df["location"]="Národní 20, Praha 1, Prague, Czech Republic, 110 00"
# ===== COLUMN ORDER CONFIG =====
column_order = [
    "venue_id",
    "event_url",
    "date",
    "title",
    "event_name",
    "location",
    "status",
    "event_date",
    "event_time",
    "entrance_fee",
    "web_link",
    "duration",
    "snapshot_date"
]
# Reorder the DataFrame columns
df = df[column_order]
# Export to CSV
df.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")
print(f"\nSaved {len(df)} events to {OUTPUT_FILE}")
