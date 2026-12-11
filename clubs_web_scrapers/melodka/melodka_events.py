from datetime import datetime
import re
import time
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import pandas as pd
from playwright.sync_api import sync_playwright
import requests
from pathlib import Path

# ----------------------------
# PATH CONFIG
# ----------------------------
HOME = Path.home()
DATA_DIR = HOME / "data" / "scrapers" / "cz_clubs_web_events" / "melodka"
OUTPUT_DIR=DATA_DIR
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "melodka_events.csv"

# =========================
# CONFIGURATION
# =========================
timestamp = datetime.now().strftime("%Y-%m-%d")
current_month = datetime.now().strftime("%m")
current_year = datetime.now().strftime("%Y")
domain = "https://www.melodka.cz"
base_url = f"{domain}/program/default/"
target_url = f"{base_url}{current_year}-{current_month}"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    )
}

# =========================
# 1. COLLECT EVENT URLS
# =========================
session = requests.Session()
session.headers.update(HEADERS)

response_pages = session.get(target_url, timeout=30)
response_pages.encoding = "utf-8"
response_pages.raise_for_status()

soup_pages = BeautifulSoup(response_pages.text, "lxml")
paginator = soup_pages.find("div", class_="paginator")

# Start with target_url so the current month is never skipped
urls = [target_url]
if paginator:
  for link in paginator.find_all("a", href=True):
    if "/program/default/" in link["href"]:
      full_url = urljoin(domain, link["href"])
      urls.append(full_url)

urls = list(dict.fromkeys(urls))

event_urls = []
for url in urls:
  response = session.get(url, timeout=30)
  response.encoding = "utf-8"
  response.raise_for_status()
  soup = BeautifulSoup(response.text, "lxml")
  program = soup.find_all("div", class_="program_line2")

  for product in program:
    nazev_div = product.find("div", class_="nazev")
    a_tag = nazev_div.find("a") if nazev_div else None
    if a_tag:
      link = a_tag.get("href", "").strip()
      if link:
        event_urls.append(urljoin(domain, link))

# Deduplicate once after all pages are processed
event_urls = list(dict.fromkeys(event_urls))
counts = len(event_urls)
print(f"Found {counts} unique event URLs across {len(urls)} month pages.")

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
      # domcontentloaded is much faster than networkidle if content is in initial HTML
      page.goto(url, wait_until="domcontentloaded", timeout=30000)
      soup = BeautifulSoup(page.content(), "lxml")

      # 1. Facebook link
      a_tag = soup.find(
          "a", string=lambda t: t and "Tato událost na Facebooku" in t
      )
      if a_tag and a_tag.get("href"):
        raw_fb_link = a_tag.get("href").strip()
        fb_link = re.sub(
            r"(facebook\.com/events/)(?:.+/)?(\d+)/?.*",
            r"\1\2/",
            raw_fb_link,
        )

      # 2. Title, Date, Time, Price
      title_div = soup.find("div", class_="title")
      if title_div:
        h2 = title_div.find("h2")
        if h2:
          event_title = h2.get_text(strip=True)

        p_tags = title_div.find_all("p")
        if len(p_tags) >= 1:
          spans = p_tags[0].find_all("span")
          if len(spans) >= 1:
            raw_date = spans[0].get_text(strip=True)
            # Normalize spacing around dots before parsing
            clean_date = re.sub(r"\s*\.\s*", ".", raw_date)
            try:
              event_date = datetime.strptime(clean_date, "%d.%m.%Y").strftime(
                  "%Y-%m-%d"
              )
            except ValueError:
              event_date = raw_date  # Fallback to raw string if format varies
          if len(spans) >= 2:
            event_time = spans[1].get_text(strip=True)

        if len(p_tags) >= 2:
          raw_price = p_tags[1].get_text(strip=True)
          event_price = raw_price.replace("CENA:", "").strip()

      print(
          f"  -> {event_date} | {event_time} | {event_title} | {event_price} |"
          f" {fb_link}"
      )

    except Exception as e:
      print(f"ERROR processing {url}: {e}")

    results.append({
        "event_name": event_title,
        "event_date": event_date,
        "event_time": event_time,
        "entrance_fee": event_price,
        "event_url": fb_link,
        "web_link": url,
        "snapshot_date": timestamp,
    })

    time.sleep(1)

  browser.close()


# =========================
# 3. SAVE TO CSV
# =========================

df = pd.DataFrame(results)
df['title']=df["event_name"]
df['date']=df["event_date"]
df['venue_id']=9
df['status']='ok'
df['duration']=''
df['location']='Pisárecká 7a 60300 Brno, Czech Republic'
# ===== COLUMN ORDER CONFIG =====
column_order = [
    "venue_id",
    "event_url",
    "date",
    "title",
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

df = df.dropna(subset=['event_url'])
df.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")
print(f"\nSaved {len(df)} events to {OUTPUT_FILE}")
