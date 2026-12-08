#!/usr/bin/env python3
"""Download raw chart datasets for the 'Why Have Songs Gotten Shorter?' project.

Sources (all 100% free, public, zero-auth):
1. US Billboard Hot 100 (weekly, 1958-present):
   https://github.com/utdata/rwd-billboard-data
2. US Billboard Hot 100 #1s (1958-2025, ground-truth validation with curated
   length_sec and Discogs genres, compiled by Chris Dalla Riva / TidyTuesday):
   https://github.com/rfordatascience/tidytuesday/tree/main/data/2025/2025-08-26
3. Billboard Japan Year-End Hot 100 (2008-2025):
   https://www.billboard-japan.com/charts/detail?a=hot100_year&year=YYYY

Outputs written to data/raw/:
- billboard_hot100_us.csv
- billboard_no1_tidytuesday.csv
- billboard_japan_yearend.csv
- manifest.json (URLs, UTC timestamp, row counts, SHA-256 checksums)
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"

HEADERS = {
    "User-Agent": "ShorterSongsResearch/0.1 (open data-journalism project; github.com/LorenzoPolizzi/shorter-songs)"
}

US_HOT100_URL = (
    "https://raw.githubusercontent.com/utdata/rwd-billboard-data/main/data-out/hot-100-current.csv"
)
TIDYTUESDAY_NO1_URL = (
    "https://raw.githubusercontent.com/rfordatascience/tidytuesday/main/data/2025/2025-08-26/billboard.csv"
)
BILLBOARD_JAPAN_URL_TMPL = (
    "https://www.billboard-japan.com/charts/detail?a=hot100_year&year={year}"
)
JAPAN_YEARS = range(2008, 2026)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_bytes(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def download_direct(url: str, dest: Path) -> dict:
    print(f"Downloading {dest.name} ...")
    raw = fetch_bytes(url)
    dest.write_bytes(raw)
    df = pd.read_csv(dest)
    print(f"  -> saved {len(df):,} rows, {len(df.columns)} cols ({dest.stat().st_size / 1e6:.2f} MB)")
    return {
        "file": dest.name,
        "url": url,
        "rows": int(len(df)),
        "columns": list(df.columns),
        "sha256": sha256_file(dest),
    }


def download_billboard_japan_yearend(dest: Path) -> dict:
    print(f"Downloading Billboard Japan Year-End Hot 100 ({JAPAN_YEARS.start}-{JAPAN_YEARS.stop - 1}) ...")
    records: list[dict] = []
    per_year_counts: dict[str, int] = {}

    for year in JAPAN_YEARS:
        url = BILLBOARD_JAPAN_URL_TMPL.format(year=year)
        html = fetch_bytes(url).decode("utf-8", errors="replace")
        soup = BeautifulSoup(html, "html.parser")
        year_count = 0

        for tr in soup.select("table tbody tr"):
            title_el = tr.select_one("p.musuc_title")
            artist_el = tr.select_one("p.artist_name")
            rank_el = tr.select_one("td.rank_td span")
            if not (title_el and artist_el):
                continue

            rank_text = rank_el.get_text(strip=True) if rank_el else ""
            if not rank_text.isdigit():
                continue

            records.append(
                {
                    "chart_year": year,
                    "rank": int(rank_text),
                    "title": title_el.get_text(strip=True),
                    "artist": artist_el.get_text(strip=True),
                }
            )
            year_count += 1

        per_year_counts[str(year)] = year_count
        print(f"  {year}: {year_count} tracks")
        time.sleep(0.25)

    df = pd.DataFrame(records).sort_values(["chart_year", "rank"]).reset_index(drop=True)
    df.to_csv(dest, index=False)
    print(f"  -> saved {len(df):,} total rows across {df['chart_year'].nunique()} years")

    return {
        "file": dest.name,
        "url_template": BILLBOARD_JAPAN_URL_TMPL,
        "years": f"{JAPAN_YEARS.start}-{JAPAN_YEARS.stop - 1}",
        "rows": int(len(df)),
        "per_year_counts": per_year_counts,
        "columns": list(df.columns),
        "sha256": sha256_file(dest),
    }


def verify_outputs() -> None:
    print("\nRunning post-download quality assertions...")

    df_us = pd.read_csv(RAW_DIR / "billboard_hot100_us.csv")
    assert len(df_us) > 350_000, f"Unexpected US Hot 100 row count: {len(df_us)}"
    assert df_us["title"].isna().sum() == 0, "Null titles in US Hot 100"
    assert df_us["performer"].isna().sum() == 0, "Null performers in US Hot 100"

    df_tt = pd.read_csv(RAW_DIR / "billboard_no1_tidytuesday.csv")
    assert len(df_tt) >= 1_170, f"Unexpected TidyTuesday row count: {len(df_tt)}"
    assert df_tt["length_sec"].isna().sum() == 0, "Null length_sec in TidyTuesday"

    df_jp = pd.read_csv(RAW_DIR / "billboard_japan_yearend.csv")
    assert df_jp["chart_year"].nunique() == len(JAPAN_YEARS), "Missing years in Billboard Japan"
    assert df_jp["title"].isna().sum() == 0, "Null titles in Billboard Japan"
    assert df_jp["artist"].isna().sum() == 0, "Null artists in Billboard Japan"
    assert (df_jp["title"].str.len() > 0).all(), "Empty titles in Billboard Japan"

    print("All quality assertions PASSED.")


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "datasets": [],
    }

    manifest["datasets"].append(
        download_direct(US_HOT100_URL, RAW_DIR / "billboard_hot100_us.csv")
    )
    manifest["datasets"].append(
        download_direct(TIDYTUESDAY_NO1_URL, RAW_DIR / "billboard_no1_tidytuesday.csv")
    )
    manifest["datasets"].append(
        download_billboard_japan_yearend(RAW_DIR / "billboard_japan_yearend.csv")
    )

    verify_outputs()

    manifest_path = RAW_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nManifest written to {manifest_path}")


if __name__ == "__main__":
    main()
