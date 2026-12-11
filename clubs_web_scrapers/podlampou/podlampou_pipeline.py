import subprocess
import sys
import time
from datetime import datetime
import os
from pathlib import Path
from dotenv import load_dotenv


# =========================================================
# LOAD ENVIRONMENT
# =========================================================
HOME = Path.home()
env_path = (
	HOME
	/"webscrapers"
	/"bands_fb_scrapers"
	/"ma_bands_fb_scrapers"
	/".env"
)
load_dotenv()
load_dotenv(dotenv_path=env_path)


# =========================================================
# PY SCRIPTS CONFIG
# =========================================================
scripts = [
    "podlampou_events.py",
    "podlampou_events_inject.py"
]


print("=" * 80)
print("PIPELINE START")
print(
    "Started:",
    datetime.now().strftime("%Y-%m-%d %H:%M:%S")
)
print("=" * 80)

pipeline_start = time.time()


# =========================================================
# RUN PYTHON SCRIPTS
# =========================================================
for script in scripts:

    print("\n" + "-" * 80)
    print(f"Running {script}")

    script_start = time.time()

    print(
        "Started:",
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )

    result = subprocess.run(
        [sys.executable, script],
        cwd="/home/deploy/webscrapers/clubs_web_scrapers/podlampou/",
    )

    script_end = time.time()
    duration = script_end - script_start

    print(
        "Finished:",
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )

    print(f"Duration: {duration:.1f} seconds")

    if result.returncode != 0:

        print(f"\nERROR: {script} failed.")

        sys.exit(1)

# =========================================================
# SUMMARY
# =========================================================
pipeline_end = time.time()
total = pipeline_end - pipeline_start

hours = int(total // 3600)
minutes = int((total % 3600) // 60)
seconds = int(total % 60)

print("\n" + "=" * 80)
print("DIVADLO POD LAMPOU PIPELINE COMPLETE")
print(
    "Finished:",
    datetime.now().strftime("%Y-%m-%d %H:%M:%S")
)
print(
    f"Total runtime: {hours:02d}:{minutes:02d}:{seconds:02d}"
)
print("=" * 80)
