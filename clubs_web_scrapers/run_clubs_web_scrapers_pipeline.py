import subprocess
import sys
from pathlib import Path

# ----------------------------
# PATH CONFIG
# ----------------------------
HOME = Path.home()
PROJECT_DIR = HOME / "webscrapers" / "clubs_web_scrapers"

scripts = [
"melodka/melodka_pipeline.py"
,"klub007/klub007_pipeline.py"
,"roxy/roxy_pipeline.py"
,"podlampou/podlampou_pipeline.py"]

for script in scripts:
	result = subprocess.run(
	["python3", script],
        cwd=PROJECT_DIR
	)
	if result.returncode != 0:
		print(f"\n ERROR: {script} failed.")
		sys.exit(1)

