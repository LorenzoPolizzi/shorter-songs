# Why Have Songs Gotten Shorter?

A data-driven investigation into why popular songs have shortened over the last decade — testing industry-incentive hypotheses rather than the "goldfish attention span" myth.

## Research Question

Everyone blames shrinking human attention spans for shorter tracks. Media data, however, does not measure human brains — it measures industry incentives. This project tests seven competing hypotheses:

1. **Streaming economics:** Per-stream payouts after 30 seconds incentivize shorter songs and more plays per hour.
2. **Chart rules:** Streaming entered the Billboard Hot 100 formula in 2012–2013 (change-point test).
3. **Genre composition:** Within-genre vs. between-genre decomposition (did genres shorten, or did shorter genres like hip-hop/pop-rap gain share?).
4. **Within-artist effect:** Tracking the same artists before and after the streaming era to isolate generational turnover.
5. **TikTok / short-form social (~2018+):** Songs engineered around a 15-second hook.
6. **Format history:** 45 rpm singles in the 1950s–60s were already ~2:30 before LPs and CDs stretched tracks to their 1990s peak.
7. **Hits vs. full catalog:** Are only charting hits getting shorter (selection), or is all recorded music shortening?

### Natural Control (Difference-in-Differences)
- **US vs. Japan:** Physical CDs remained dominant in Japan until the late 2010s. Comparing US and Japanese charts provides a natural experiment to test whether song length drops only when streaming takes over.

## Data Sources (100% Free, Public & Zero-Auth)

All base datasets can be downloaded reproducibly with zero API keys or paid subscriptions via `scripts/download_raw.py` (exact URLs, download timestamp, and SHA-256 checksums are tracked in `data/raw/manifest.json`):

| Dataset | Local File (`data/raw/`) | Coverage | Rows | Purpose |
|---|---|---|---|---|
| [utdata/rwd-billboard-data](https://github.com/utdata/rwd-billboard-data) | `billboard_hot100_us.csv` | 1958-08-04 to 2026-12-05 | 356,600 (32,837 unique tracks) | Primary US weekly chart time series |
| [TidyTuesday 2025-08-26 (Chris Dalla Riva)](https://github.com/rfordatascience/tidytuesday/tree/main/data/2025/2025-08-26) | `billboard_no1_tidytuesday.csv` | 1958-08-04 to 2025-01-11 | 1,177 #1 hits | Ground-truth validation (`length_sec` 100%, `discogs_genre` 98.6%) |
| [Billboard Japan Year-End Hot 100](https://www.billboard-japan.com/charts/detail?a=hot100_year&year=2024) | `billboard_japan_yearend.csv` | 2008–2025 (18 years) | 1,700 (50/yr in 2009–10; 100/yr otherwise) | Japan natural control panel |

### Planned Enrichment & Context Sources (Next Phase)
- **Track duration & genres (free, no-auth):** Deezer API (US primary) + iTunes Search API (`country=US` / `country=JP`, Japan primary) with strict artist-name matching and cover/remix/karaoke blacklisting + MusicBrainz fallback (for CD-only legacy Japanese acts and *Hits vs. Full Catalog* / *Single vs. Album* checks).
- **Industry streaming share (treatment intensity):** RIAA U.S. Sales Database + RIAJ Japan Statistics Portal.

## Methodological Caveats & Disclaimers

- **No listener-level skip data:** No public streaming API exposes skip rates or 30-second stream completions. This analysis measures **supply-side output** (track duration) and timing around industry shocks, not direct listener attention.
- **Album/Remaster vs. Single/Radio Edit bias:** Streaming catalogs often host album versions of 1960s–1990s hits rather than the shorter 7-inch/radio edits that originally charted. We quantify this bias directly against TidyTuesday's single-verified `length_sec` and MusicBrainz `Single` releases.
- **Cover & karaoke contamination (especially Japan):** Naive top-1 API searches frequently return karaoke, music-box, or remix tracks. Enrichment requires strict artist matching, noise-keyword filtering, and cross-source agreement checks.
- **Japan legacy streaming gaps:** Some pre-streaming Japanese acts (e.g., SMAP) are withheld from streaming platforms; MusicBrainz CD tracklists are used to prevent survivorship bias.

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Download and verify base raw datasets
python3 scripts/download_raw.py
```

## Project Structure

```text
shorter-songs/
├── data/
│   ├── raw/          # Raw downloaded datasets (gitignored; manifest.json tracked)
│   └── processed/    # Cleaned, analysis-ready tables
├── notebooks/        # Exploration, cleaning validation, and analysis notebooks
├── scripts/
│   └── download_raw.py
├── reports/
│   └── figures/      # Publication-ready figures
└── requirements.txt
```

## Status

- [x] Repository scaffold initialized
- [x] Phase 1a: Pre-download API & dataset audit (US + Japan, strict matching filter)
- [x] Phase 1b: Reproducible base chart download (`scripts/download_raw.py`, all quality assertions passed)
- [ ] Phase 1c: Duration & genre enrichment (Deezer + iTunes + MusicBrainz) + RIAA/RIAJ streaming share
- [ ] Phase 2: EDA, cleaning pipeline, and post-cleaning validation
- [ ] Phase 3: Statistical & causal analysis (7 hypotheses + US vs. Japan DiD)
- [ ] Phase 4: Editorial charts, interactive explorer, and blog post
