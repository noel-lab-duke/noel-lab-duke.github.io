#!/usr/bin/env python3
"""Look up map coordinates for every talk location that doesn't have them yet.

Reads _data/talks.yml, and for each `location:` that is neither in _data/geocodes.yml
nor given explicit lat/lon, asks OpenStreetMap's Nominatim service (one request per
second, as its usage policy asks) and appends the answer to _data/geocodes.yml.
Existing entries are never changed, so you can correct one by hand.

    python scripts/geocode_talks.py
Needs PyYAML.
"""

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TALKS = ROOT / "_data" / "talks.yml"
GEO = ROOT / "_data" / "geocodes.yml"
UA = "noel-lab-website-talk-map/1.0 (static site build; one-off lookups)"

HEADER = """\
# Map coordinates for talk locations, filled in by scripts/geocode_talks.py.
# Keys must match `location:` in _data/talks.yml exactly. Fix a wrong pin by editing
# its lat/lon here; the script never overwrites an existing entry.
"""


def lookup(place: str):
    q = urllib.parse.urlencode({"q": place, "format": "json", "limit": 1})
    req = urllib.request.Request(f"https://nominatim.openstreetmap.org/search?{q}", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        hits = json.loads(r.read().decode())
    if not hits:
        return None
    return {"lat": round(float(hits[0]["lat"]), 4), "lon": round(float(hits[0]["lon"]), 4)}


def main() -> int:
    talks = yaml.safe_load(TALKS.read_text()) or []
    geo = (yaml.safe_load(GEO.read_text()) if GEO.exists() else None) or {}
    online = {"online", "virtual", "remote"}
    missing = sorted({t["location"] for t in talks
                      if t.get("location") and t["location"].strip().lower() not in online
                      and t["location"] not in geo and not ("lat" in t and "lon" in t)})
    if not missing:
        print("All talk locations already have coordinates.")
        return 0
    failed = []
    for place in missing:
        try:
            hit = lookup(place)
        except Exception as e:  # noqa: BLE001
            hit = None
            print(f"  lookup failed for {place!r}: {e}", file=sys.stderr)
        if hit:
            geo[place] = hit
            print(f"  {place}: {hit['lat']}, {hit['lon']}")
        else:
            failed.append(place)
        time.sleep(1.1)
    body = yaml.safe_dump(dict(sorted(geo.items())), allow_unicode=True, sort_keys=False, default_flow_style=None)
    GEO.write_text(HEADER + "\n" + body)
    if failed:
        print("No match for: " + "; ".join(failed) + ". Add lat:/lon: to those talks by hand.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
