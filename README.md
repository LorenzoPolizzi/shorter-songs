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

## Project Structure

```text
shorter-songs/
├── data/
│   ├── raw/          # Raw downloaded datasets (gitignored)
│   └── processed/    # Cleaned, analysis-ready tables
├── notebooks/        # Exploration, cleaning validation, and analysis notebooks
├── scripts/          # Data download, processing, and editorial chart styling
├── reports/
│   └── figures/      # Publication-ready figures
└── requirements.txt
```

## Status

- [x] Repository scaffold initialized
- [ ] Phase 1: Data spike (Billboard Hot 100, MusicBrainz, Spotify API limits, Billboard Japan / Oricon)
- [ ] Phase 2: Data collection, cleaning, and validation
- [ ] Phase 3: Statistical & causal analysis
- [ ] Phase 4: Editorial charts, interactive explorer, and blog post
