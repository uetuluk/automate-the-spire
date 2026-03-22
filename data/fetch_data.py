#!/usr/bin/env python3
"""Download game data JSONs from spire-codex.com API."""

import json
import sys
from pathlib import Path

import httpx

BASE_URL = "https://spire-codex.com/api"
OUT_DIR = Path(__file__).parent / "en"

ENDPOINTS = {
    "cards": "/cards?lang=en",
    "relics": "/relics?lang=en",
    "monsters": "/monsters?lang=en",
    "potions": "/potions?lang=en",
    "events": "/events?lang=en",
}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(timeout=30.0)

    for name, path in ENDPOINTS.items():
        url = f"{BASE_URL}{path}"
        print(f"Fetching {name} from {url}...")
        try:
            resp = client.get(url)
            resp.raise_for_status()
            data = resp.json()
            out_path = OUT_DIR / f"{name}.json"
            out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
            count = len(data) if isinstance(data, list) else "?"
            print(f"  -> Saved {count} entries to {out_path}")
        except Exception as e:
            print(f"  -> ERROR: {e}", file=sys.stderr)

    client.close()
    print("Done!")


if __name__ == "__main__":
    main()
