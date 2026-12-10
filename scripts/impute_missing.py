"""Reproducible entity normalization, missing-value imputation, and enrichment-prep pipeline.

Reads immutable raw CSVs from data/raw/, applies canonical text normalization BEFORE
aggregations, imputes 100% of missing cells without dropping any rows or columns,
and writes clean processed datasets, enrichment track lists, and an audit log to
data/processed/.

Order of operations:
1. Canonical entity normalization (Unicode/CJK-safe) + historical run disambiguation
   (1990 dual 'Unchained Melody' runs & 1958 chart ties preserved via canonical_track_id).
2. Post-normalization deterministic derivations (wks_at_no1, debut_date, debut_year,
   is_catalog_or_holiday_reentry) + safe last_week debut/re-entry flagging.
3. TidyTuesday imputation with codebook-faithful categorical labels (no numeric -1 traps)
   and a single consistent primary_macro_genre across 1958-2025 (no 2020s multi-label artifact).
4. Export deduplicated unique-track lists for Phase 1c duration/genre enrichment.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROC_DIR = ROOT / "data" / "processed"
PROC_DIR.mkdir(parents=True, exist_ok=True)


# Classic duo/band names containing '&' that should NOT be split as collaborations
BAND_AMPERSAND_WHITELIST = {
    "simon & garfunkel",
    "hall & oates",
    "daryl hall & john oates",
    "earth, wind & fire",
    "kool & the gang",
    "kc & the sunshine band",
    "sly & the family stone",
    "brooks & dunn",
    "sonny & cher",
    "ike & tina turner",
    "captain & tennille",
    "ashford & simpson",
    "peaches & herb",
    "england dan & john ford coley",
    "sam & dave",
    "peter & gordon",
    "chad & jeremy",
    "jan & dean",
    "tears for fears",
    "mumford & sons",
    "dan + shay",
    "florence + the machine",
    "the mamas & the papas",
    "simon & garfunkel",
    "bellamy brothers",
    "crosby, stills & nash",
    "crosby, stills, nash & young",
    "emerson, lake & palmer",
    "blood, sweat & tears",
    "peter, paul & mary",
    "ray, goodman & brown",
    "tony! toni! tone!",
    "a taste of honey",
    "o'jays",
    "chase & status",
    "above & beyond",
    "nico & vinz",
    "macklemore & ryan lewis",
    "rae sremmurd",
    "silk sonic",
    "twenty one pilots",
    "of monsters and men",
    "chvrches",
    "c+c music factory",
    "k-ci & jojo",
    "t-pain",
    "r.e.m.",
    "ac/dc",
}

# Regex for splitting explicit collaboration markers (case-insensitive)
COLLAB_SPLIT_RE = re.compile(
    r"\s+(?:featuring|feat\.?|ft\.?|with|versus|vs\.?|x)\s+",
    flags=re.IGNORECASE,
)

# '&' collaboration split, excluding backing-band patterns like '& the ...', '& his ...', '& her ...'
AMP_COLLAB_RE = re.compile(
    r"\s+(?:&|\+|and)\s+(?!(?:the|his|her|their|its)\b)",
    flags=re.IGNORECASE,
)

# Punctuation to strip in canonical matching keys while preserving Unicode letters/digits/CJK
PUNCT_CLEAN_RE = re.compile(r"[^\w\s&+']", flags=re.UNICODE)
WHITESPACE_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """Unicode/CJK-safe canonical normalization (NFKC, lowercase, normalized quotes/spaces)."""
    if pd.isna(text):
        return ""
    s = unicodedata.normalize("NFKC", str(text))
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-")
    s = s.strip().lower()
    s = PUNCT_CLEAN_RE.sub(" ", s)
    s = WHITESPACE_RE.sub(" ", s).strip()
    return s


def normalize_title_for_join(text: str) -> str:
    """Extra-clean title key for cross-dataset matching (drops parenthetical subtitles & apostrophes)."""
    if pd.isna(text):
        return ""
    s = unicodedata.normalize("NFKC", str(text)).lower()
    s = re.sub(r"\([^)]*\)", " ", s)  # drop parenthetical subtitles like (Volare)
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("'", "")
    s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)
    s = WHITESPACE_RE.sub(" ", s).strip()
    return s


def extract_primary_artist(performer: str) -> str:
    """Extract canonical primary artist before collaboration markers (Unicode/CJK-safe)."""
    norm = normalize_text(performer)
    if not norm:
        return ""

    # Step 1: Split on explicit collaboration markers (featuring / feat. / ft. / with / x / vs.)
    head = COLLAB_SPLIT_RE.split(norm, maxsplit=1)[0].strip()

    # Step 2: Check comma-separated collaborations (unless it's a known band like 'earth, wind & fire')
    if "," in head and head not in BAND_AMPERSAND_WHITELIST:
        head = head.split(",", 1)[0].strip()

    # Step 3: Split on '&' / '+' / 'and' only when it indicates a collaboration, not a band name
    if head not in BAND_AMPERSAND_WHITELIST:
        head = AMP_COLLAB_RE.split(head, maxsplit=1)[0].strip()

    return WHITESPACE_RE.sub(" ", head).strip()


def map_primary_macro_genre(discogs_genre: str, discogs_style: str, cdr_genre: str) -> str:
    """Single consistent, style-disambiguated macro-genre rule across 1958-2025.

    Starts from discogs_genre (98.6% complete across all decades), uses discogs_style
    to disambiguate Discogs umbrella multi-labels (e.g. 'Electronic;Pop', 'Rock;Pop',
    'Pop;Folk, World, & Country'), and falls back to cdr_genre if discogs_genre is missing.
    """
    dg_clean = "" if pd.isna(discogs_genre) or str(discogs_genre).strip() == "Unknown" else str(discogs_genre).strip()
    ds_lower = "" if pd.isna(discogs_style) or str(discogs_style).strip() == "Unknown" else str(discogs_style).lower()
    cg_clean = "" if pd.isna(cdr_genre) or str(cdr_genre).strip() == "Unknown" else str(cdr_genre).strip()

    single_map = {
        "Rock": "Rock",
        "Pop": "Pop",
        "Electronic": "Electronic/Dance",
        "Electronic/Dance": "Electronic/Dance",
        "Funk/Soul": "Funk/Soul",
        "Funk / Soul": "Funk/Soul",
        "Hip Hop": "Hip Hop",
        "Folk, World, & Country": "Folk/Country",
        "Folk/Country": "Folk/Country",
    }

    if not dg_clean:
        if not cg_clean:
            return "Unknown"
        first_cg = cg_clean.split(";")[0].strip()
        return single_map.get(first_cg, "Other")

    dg_tokens = [t.strip() for t in dg_clean.split(";") if t.strip()]
    dg_set = set(dg_tokens)

    # Single-label Discogs genre (cleanly mapped, with a Country-style check for Pop)
    if len(dg_tokens) == 1:
        g = dg_tokens[0]
        if g == "Pop" and re.search(r"\bcountry\b", ds_lower):
            return "Folk/Country"
        return single_map.get(g, "Other")

    # Multi-label Discogs genre: disambiguate using discogs_style + genre set
    has_hiphop_style = bool(re.search(r"\b(?:hip[\s-]?hop|rap|trap|hyphy|boom bap|crunk|drill|rnb/swing|rnb swing|gangsta|conscious|pop rap)\b", ds_lower))
    has_country_style = bool(re.search(r"\b(?:country|folk|bluegrass|americana|honky tonk|western)\b", ds_lower))
    has_rnb_soul_style = bool(re.search(r"\b(?:contemporary r&b|rhythm & blues|r&b|soul|funk|disco|motown|neo soul|boogie|new jack swing|quiet storm|gospel)\b", ds_lower))
    has_club_edm_style = bool(re.search(r"\b(?:house|techno|edm|eurodance|trance|dubstep|drum n bass|electro house|club|hi nrg|italo-disco|freestyle|synthwave|electro)\b", ds_lower))
    has_pop_style = bool(re.search(r"\b(?:synth-?pop|indie pop|europop|dance-?pop|teen pop|ballad|vocal|bubblegum|boy band|girl group|schlager|chanson|adult contemporary|soft rock|pop rock|power pop|novelty)\b", ds_lower))
    has_rock_style = bool(re.search(r"\b(?:hard rock|heavy metal|grunge|punk|alternative rock|classic rock|arena rock|blues rock|glam|psychedelic|garage rock|rock & roll|rockabilly|southern rock|prog rock|folk rock)\b", ds_lower))

    # 1. Hip Hop
    if "Hip Hop" in dg_set and (has_hiphop_style or "Pop" not in dg_set):
        return "Hip Hop"
    if has_hiphop_style and "Hip Hop" in dg_set:
        return "Hip Hop"

    # 2. Country / Folk
    if "Folk, World, & Country" in dg_set and (has_country_style or "Pop" not in dg_set):
        return "Folk/Country"

    # 3. Funk / Soul / R&B (when style explicitly points to Soul/Funk/Disco/R&B)
    if ("Funk/Soul" in dg_set or "Funk / Soul" in dg_set) and has_rnb_soul_style and not has_pop_style:
        return "Funk/Soul"

    # 4. Electronic / Dance (true club/EDM/synthwave styles)
    if "Electronic" in dg_set and has_club_edm_style and not has_pop_style:
        return "Electronic/Dance"

    # 5. Pop (disambiguating Electronic;Pop and Rock;Pop umbrella tags via Pop styles)
    if "Pop" in dg_set and has_pop_style and not has_rock_style:
        return "Pop"

    # 6. Rock (explicit rock styles or Rock without Pop umbrella)
    if "Rock" in dg_set and (has_rock_style or "Pop" not in dg_set):
        return "Rock"

    # 7. Remaining genre-set fallbacks in musically coherent priority
    if "Hip Hop" in dg_set:
        return "Hip Hop"
    if "Funk/Soul" in dg_set or "Funk / Soul" in dg_set:
        return "Funk/Soul"
    if "Pop" in dg_set:
        return "Pop"
    if "Electronic" in dg_set:
        return "Electronic/Dance"
    if "Rock" in dg_set:
        return "Rock"
    if "Folk, World, & Country" in dg_set:
        return "Folk/Country"

    return single_map.get(dg_tokens[0], "Other")


def assign_track_run_ids(df: pd.DataFrame) -> pd.Series:
    """Assign track_run_id with weekly continuity chaining for simultaneous dual runs.

    For tracks that never appear twice on the same chart_date (99.99% of tracks),
    track_run_id is 1. For tracks with simultaneous chart runs (e.g. 1990-1991
    The Righteous Brothers 'Unchained Melody': 1965 reissue vs. 1990 re-recording),
    each week is chained to its matching active run via (last_week == prev_current_week
    and wks_on_chart == prev_wks_on_chart + 1), preserving run2 even after run1 exits.
    """
    run_ids = pd.Series(1, index=df.index, dtype="int64")
    dup_mask = df.duplicated(subset=["chart_date", "title_norm", "performer_norm"], keep=False)
    multi_keys = set(zip(df.loc[dup_mask, "title_norm"], df.loc[dup_mask, "performer_norm"]))

    for t_norm, p_norm in multi_keys:
        sub = df[(df["title_norm"] == t_norm) & (df["performer_norm"] == p_norm)].sort_values(
            ["chart_date", "wks_on_chart", "current_week"],
            ascending=[True, False, True],
            kind="mergesort",
        )
        # Track active runs: run_id -> (last_date, last_pos, last_wks)
        active_runs: dict[int, tuple[pd.Timestamp, int, int]] = {}
        next_run_id = 1

        for dt, grp in sub.groupby("chart_date", sort=True):
            used_this_week: set[int] = set()
            for idx, row in grp.iterrows():
                lw = row["last_week"]
                wks = int(row["wks_on_chart"])
                pos = int(row["current_week"])

                matched_run = None
                if pd.notna(lw) and lw > 0:
                    lw_int = int(lw)
                    for rid, (prev_dt, prev_pos, prev_wks) in active_runs.items():
                        if rid in used_this_week:
                            continue
                        day_diff = (dt - prev_dt).days
                        if 1 <= day_diff <= 14 and prev_pos == lw_int and wks == prev_wks + 1:
                            matched_run = rid
                            break

                if matched_run is None:
                    # If only 1 row this week and run 1 exists but is inactive (historical re-entry of original),
                    # keep it as run 1; if a second simultaneous recording debuts while run 1 is active, assign new run_id.
                    if 1 in active_runs and 1 not in used_this_week and len(grp) == 1:
                        matched_run = 1
                    else:
                        matched_run = next_run_id
                        next_run_id += 1

                run_ids.loc[idx] = matched_run
                used_this_week.add(matched_run)
                active_runs[matched_run] = (dt, pos, wks)

    return run_ids


def process_us_hot100() -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    df = pd.read_csv(RAW_DIR / "billboard_hot100_us.csv")
    raw_len = len(df)
    log: list[dict] = []

    # --- STEP 1: Canonical Entity Normalization BEFORE any aggregation ---
    df["title_norm"] = df["title"].map(normalize_text)
    df["performer_norm"] = df["performer"].map(normalize_text)
    df["primary_artist_norm"] = df["performer"].map(extract_primary_artist)
    df["chart_date"] = pd.to_datetime(df["chart_week"])
    df["chart_year"] = df["chart_date"].dt.year

    # Disambiguate simultaneous dual recordings with weekly continuity chaining
    # (keeps the entire 1990-1991 'Unchained Melody' re-recording as run2 even after run1 exits)
    df_ord = df.sort_values(
        ["chart_date", "title_norm", "performer_norm", "wks_on_chart", "current_week"],
        ascending=[True, True, True, False, True],
        kind="mergesort",
    ).copy()
    df_ord["track_run_id"] = assign_track_run_ids(df_ord)
    df_ord["canonical_track_id"] = (
        df_ord["title_norm"] + " || " + df_ord["performer_norm"] + " || run" + df_ord["track_run_id"].astype(str)
    )

    # Preserve historical 1958 chart ties flag
    tie_mask = df_ord.duplicated(subset=["chart_date", "current_week"], keep=False)
    df_ord["is_chart_position_tie"] = tie_mask

    # --- STEP 2: Post-Normalization Deterministic Derivations ---
    # 2a. wks_at_no1: exact cumulative count per canonical_track_id when current_week == 1
    orig_nulls_no1 = int(df_ord["wks_at_no1"].isna().sum())
    is_no1 = (df_ord["current_week"] == 1).astype(int)
    reconstructed_no1 = is_no1.groupby(df_ord["canonical_track_id"]).cumsum()
    reconstructed_no1 = reconstructed_no1.where(df_ord["current_week"] == 1, 0)

    # Verify exact 11/11 match against raw populated rows (Sep-Dec 2026)
    pop_mask = df_ord["wks_at_no1"].notna()
    n_pop = int(pop_mask.sum())
    n_match = int((df_ord.loc[pop_mask, "wks_at_no1"].astype(int) == reconstructed_no1.loc[pop_mask]).sum())
    assert n_match == n_pop and n_pop == 11, (
        f"wks_at_no1 verification failed: matched {n_match}/{n_pop} populated raw rows!"
    )

    df_ord["wks_at_no1_reconstructed"] = df_ord["wks_at_no1"].isna()
    df_ord["wks_at_no1"] = reconstructed_no1.astype("int64")
    log.append({
        "dataset": "billboard_hot100_us.csv",
        "column": "wks_at_no1",
        "nulls_before": orig_nulls_no1,
        "nulls_after": int(df_ord["wks_at_no1"].isna().sum()),
        "method": "Post-normalization deterministic cumulative count per canonical_track_id where current_week == 1 (0 otherwise)",
        "reason": "Raw column was 99.997% empty (only 11 rows populated in Sep-Dec 2026); verified 11/11 exact match after normalization.",
    })

    # 2b. debut_date, debut_year, and is_catalog_or_holiday_reentry
    debut_dates = df_ord.groupby("canonical_track_id")["chart_date"].transform("min")
    df_ord["debut_date"] = debut_dates.dt.strftime("%Y-%m-%d")
    df_ord["debut_year"] = debut_dates.dt.year.astype("int64")

    # Detect end of each track's initial continuous chart run (first gap > 90 days)
    day_gaps = df_ord.groupby("canonical_track_id")["chart_date"].diff().dt.days.fillna(0)
    reentry_after_break = (day_gaps > 90).groupby(df_ord["canonical_track_id"]).cummax()
    holiday_kw = df_ord["title_norm"].str.contains(
        r"\b(?:christmas|xmas|jingle|santa|holly|mistletoe|feliz navidad|sleigh|rudolph|frosty|silent night|white christmas|winter wonderland)\b",
        regex=True,
    )
    df_ord["is_catalog_or_holiday_reentry"] = (
        (reentry_after_break & ((df_ord["chart_date"] - debut_dates).dt.days > 365))
        | (holiday_kw & ((df_ord["chart_date"] - debut_dates).dt.days > 180))
    )

    # 2c. Safe last_week imputation + explicit is_debut_or_reentry boolean flag
    orig_nulls_lw = int(df_ord["last_week"].isna().sum())
    df_ord["last_week_imputed"] = df_ord["last_week"].isna()
    df_ord["is_debut_or_reentry"] = df_ord["last_week"].isna() | (df_ord["last_week"] == 0)
    df_ord["last_week"] = df_ord["last_week"].fillna(0).astype("int64")
    log.append({
        "dataset": "billboard_hot100_us.csv",
        "column": "last_week",
        "nulls_before": orig_nulls_lw,
        "nulls_after": int(df_ord["last_week"].isna().sum()),
        "method": "Fill NaN with 0 (int64) + explicit boolean flags last_week_imputed & is_debut_or_reentry (NaN or 0)",
        "reason": "Prevents last_week == 0 from ever being treated as rank #0 in weekly rank-change calculations.",
    })

    # Restore original row ordering, drop temporary datetime helper
    df_final = df_ord.sort_index().drop(columns=["chart_date"])
    assert len(df_final) == raw_len, "Row count changed in US Hot 100!"
    assert int(df_final.isna().sum().sum()) == 0, "Remaining NaNs in US Hot 100!"
    df_final.to_csv(PROC_DIR / "billboard_hot100_us_imputed.csv", index=False)

    # --- STEP 5: Export deduplicated US unique tracks for Phase 1c enrichment ---
    us_unique = (
        df_ord.groupby("canonical_track_id", as_index=False)
        .agg(
            title=("title", "first"),
            performer=("performer", "first"),
            title_norm=("title_norm", "first"),
            performer_norm=("performer_norm", "first"),
            primary_artist_norm=("primary_artist_norm", "first"),
            track_run_id=("track_run_id", "first"),
            debut_date=("debut_date", "first"),
            debut_year=("debut_year", "first"),
            peak_pos=("current_week", "min"),
            total_weeks=("chart_week", "count"),
            wks_at_no1_total=("wks_at_no1", "max"),
            n_years_charted=("chart_year", "nunique"),
            has_catalog_reentry=("is_catalog_or_holiday_reentry", "any"),
        )
        .sort_values(["debut_year", "peak_pos", "total_weeks"], ascending=[True, True, False])
    )
    us_unique.to_csv(PROC_DIR / "us_unique_tracks_to_enrich.csv", index=False)

    return df_final, us_unique, log


def process_tidytuesday_no1() -> tuple[pd.DataFrame, list[dict]]:
    df = pd.read_csv(RAW_DIR / "billboard_no1_tidytuesday.csv")
    raw_len = len(df)
    log: list[dict] = []

    # Canonical entity normalization keys (consistent with US Hot 100)
    df["title_norm"] = df["song"].map(normalize_text)
    df["title_join_key"] = df["song"].map(normalize_title_for_join)
    df["artist_norm"] = df["artist"].map(normalize_text)
    df["primary_artist_norm"] = df["artist"].map(extract_primary_artist)

    years = pd.to_datetime(df["date"]).dt.year
    decades = (years // 10) * 10

    def record(col: str, before: int, method: str, reason: str) -> None:
        log.append({
            "dataset": "billboard_no1_tidytuesday.csv",
            "column": col,
            "nulls_before": before,
            "nulls_after": int(df[col].isna().sum()),
            "method": method,
            "reason": reason,
        })

    # --- STEP 4: Genre imputation WITHOUT 2020s multi-label contamination ---
    # Compute harmonized, style-disambiguated primary_macro_genre BEFORE filling raw genre columns with 'Unknown'
    df["primary_macro_genre"] = [
        map_primary_macro_genre(dg, ds, cg)
        for dg, ds, cg in zip(df["discogs_genre"], df["discogs_style"], df["cdr_genre"])
    ]
    df["primary_macro_genre_source"] = np.where(
        df["discogs_genre"].notna(),
        "discogs_genre",
        np.where(df["cdr_genre"].notna(), "cdr_genre", "Unknown"),
    )

    for col in ["cdr_genre", "discogs_genre", "cdr_style", "discogs_style"]:
        before = int(df[col].isna().sum())
        if col in ("cdr_genre", "discogs_genre"):
            df[f"{col}_imputed"] = df[col].isna()
        df[col] = df[col].fillna("Unknown")
        record(
            col,
            before,
            f"Fill missing with 'Unknown'" + (f" + flag {col}_imputed" if col in ("cdr_genre", "discogs_genre") else ""),
            "Avoids injecting Discogs multi-label density (45%) into cdr_genre (3.8%) only in 2020-2025; harmonized genres live in primary_macro_genre.",
        )

    # --- Audio features (2 rows missing): (primary_macro_genre, decade) median ---
    audio_cols = ["bpm", "energy", "danceability", "happiness", "loudness_d_b", "acousticness"]
    df["audio_features_imputed"] = df[audio_cols].isna().any(axis=1)
    for col in audio_cols:
        before = int(df[col].isna().sum())
        grp_med = df.groupby([df["primary_macro_genre"], decades])[col].transform("median")
        genre_med = df.groupby(df["primary_macro_genre"])[col].transform("median")
        global_med = df[col].median()
        df[col] = df[col].fillna(grp_med).fillna(genre_med).fillna(global_med)
        record(
            col,
            before,
            "Imputed with same-(primary_macro_genre, decade) median + flag audio_features_imputed",
            "Only 2 songs (1989 Rock, 1998 Funk/Soul) lack audio features; preserves era and genre distributions.",
        )

    # --- front_person_age (22 rows missing): decade median ---
    before_age = int(df["front_person_age"].isna().sum())
    df["front_person_age_imputed"] = df["front_person_age"].isna()
    dec_age_med = df.groupby(decades)["front_person_age"].transform("median")
    df["front_person_age"] = df["front_person_age"].fillna(dec_age_med).fillna(df["front_person_age"].median())
    record(
        "front_person_age",
        before_age,
        "Imputed with decade median + flag front_person_age_imputed",
        "Continuous numeric variable; decade median preserves historical age distribution.",
    )

    # --- STEP 2: Replace numeric -1 trap with codebook-faithful categorical strings ---
    binary_map = {0.0: "No", 1.0: "Yes"}
    tri_map = {0.0: "No", 1.0: "Yes", 2.0: "Mixed"}
    gender_map = {0.0: "No", 1.0: "Yes", 2.0: "Mixed", 3.0: "Includes Non-Binary"}

    codebook_specs = [
        ("artist_black", tri_map, "Codebook: 0=No, 1=Yes, 2=Mixed, NaN=Unknown"),
        ("producer_white", tri_map, "Codebook: 0=No, 1=Yes, 2=Mixed, NaN=Unknown"),
        ("songwriter_white", tri_map, "Codebook: 0=No, 1=Yes, 2=Mixed, NaN=Unknown"),
        ("producer_male", gender_map, "Codebook: 0=No, 1=Yes, 2=Mixed, 3=Includes Non-Binary, NaN=Unknown"),
        ("songwriter_male", gender_map, "Codebook: 0=No, 1=Yes, 2=Mixed, 3=Includes Non-Binary, NaN=Unknown"),
        ("artist_is_a_producer", binary_map, "Codebook: 0=No, 1=Yes, NaN=Unknown"),
        ("artist_is_only_producer", binary_map, "Codebook: 0=No, 1=Yes, NaN=Unknown"),
    ]
    for col, cmap, desc in codebook_specs:
        before = int(df[col].isna().sum())
        df[col] = df[col].map(cmap).fillna("Unknown")
        record(
            col,
            before,
            f"Converted to explicit categorical strings ({desc})",
            "Eliminates the numeric -1 sentinel trap so accidental means or OLS regressions can never be silently corrupted.",
        )

    # --- Lyrics & lyrical_topic: domain-aware Instrumental vs Unknown ---
    for col in ["lyrics", "lyrical_topic"]:
        before = int(df[col].isna().sum())
        instr_mask = df[col].isna() & (df["instrumental"] == 1)
        n_instr = int(instr_mask.sum())
        df.loc[instr_mask, col] = "Instrumental"
        df[col] = df[col].fillna("Unknown")
        record(
            col,
            before,
            f"Filled {n_instr} instrumental tracks with 'Instrumental', remaining {before - n_instr} -> 'Unknown'",
            "24 missing rows are verified instrumental tracks (instrumental == 1) that genuinely have no lyrics.",
        )

    # --- Songwriters without interpolation/sample credits (1 row: Shaggy - Angel) ---
    before_sw = int(df["songwriters_w_o_interpolation_sample_credits"].isna().sum())
    df["songwriters_w_o_interpolation_sample_credits"] = df[
        "songwriters_w_o_interpolation_sample_credits"
    ].fillna("None (interpolation/sample only)")
    record(
        "songwriters_w_o_interpolation_sample_credits",
        before_sw,
        "Fill with 'None (interpolation/sample only)'",
        "Single track (Shaggy's 'Angel') where all credited writers stem from sample/interpolation credits.",
    )

    # --- Label, parent_label, u_s_artwork ---
    for col, fill_val, reason in [
        ("label", "Unknown", "Only 2 tracks lack record label metadata."),
        ("parent_label", "Unknown", "Only 2 tracks lack parent label metadata."),
        ("u_s_artwork", "Cannot Locate", "Matches the dataset's native string convention for missing artwork."),
    ]:
        before = int(df[col].isna().sum())
        df[col] = df[col].fillna(fill_val)
        record(col, before, f"Fill with '{fill_val}'", reason)

    # --- Expected Not-Applicable (N/A) sparse text columns -> 'None' ---
    na_meaning_none = [
        ("featured_artists", "NaN means the song has no featured artist (83.9% of #1 hits)."),
        ("talent_contestant", "NaN means the artist was not a TV talent-show contestant."),
        ("double_a_side", "NaN means the single was not released as a double A-side."),
        ("sound_effects", "NaN means no notable sound effects were logged."),
        ("featured_in_a_then_contemporary_play", "NaN means not featured in a contemporary stage play."),
        ("featured_in_a_then_contemporary_film", "NaN means not featured in a contemporary film."),
        ("featured_in_a_then_contemporary_t_v_show", "NaN means not featured in a contemporary TV show."),
    ]
    for col, reason in na_meaning_none:
        before = int(df[col].isna().sum())
        df[col] = df[col].fillna("None")
        record(col, before, "Fill with 'None'", reason)

    assert len(df) == raw_len, "Row count changed in TidyTuesday #1!"
    assert int(df.isna().sum().sum()) == 0, "Remaining NaNs in TidyTuesday #1!"
    df.to_csv(PROC_DIR / "billboard_no1_tidytuesday_imputed.csv", index=False)
    return df, log


def process_japan_yearend() -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    df = pd.read_csv(RAW_DIR / "billboard_japan_yearend.csv")
    raw_len = len(df)

    # Unicode/CJK-safe normalization
    df["title_norm"] = df["title"].map(normalize_text)
    df["artist_norm"] = df["artist"].map(normalize_text)
    df["primary_artist_norm"] = df["artist"].map(extract_primary_artist)
    df["canonical_track_id"] = df["title_norm"] + " || " + df["artist_norm"]
    df["debut_year"] = df.groupby("canonical_track_id")["chart_year"].transform("min").astype("int64")
    df["is_returning_track"] = df["chart_year"] > df["debut_year"]

    # Defensive fallback in case future years ever contain NaNs
    n_nulls = int(df.isna().sum().sum())
    if n_nulls > 0:
        for col in df.select_dtypes(include="object").columns:
            df[col] = df[col].fillna("Unknown")

    assert len(df) == raw_len, "Row count changed in Japan Year-End!"
    assert int(df.isna().sum().sum()) == 0, "Remaining NaNs in Japan Year-End!"
    df.to_csv(PROC_DIR / "billboard_japan_yearend_imputed.csv", index=False)

    # Export deduplicated Japan unique tracks for Phase 1c enrichment
    jp_unique = (
        df.groupby("canonical_track_id", as_index=False)
        .agg(
            title=("title", "first"),
            artist=("artist", "first"),
            title_norm=("title_norm", "first"),
            artist_norm=("artist_norm", "first"),
            primary_artist_norm=("primary_artist_norm", "first"),
            debut_year=("debut_year", "first"),
            best_rank=("rank", "min"),
            n_years_charted=("chart_year", "nunique"),
            years_charted=("chart_year", lambda s: ",".join(str(y) for y in sorted(s.unique()))),
        )
        .sort_values(["debut_year", "best_rank"])
    )
    jp_unique.to_csv(PROC_DIR / "jp_unique_tracks_to_enrich.csv", index=False)

    log = [{
        "dataset": "billboard_japan_yearend.csv",
        "column": "(all 4 raw columns)",
        "nulls_before": n_nulls,
        "nulls_after": 0,
        "method": "0 raw NaNs; added Unicode/CJK-safe normalization keys + debut_year + is_returning_track",
        "reason": "Preserves 100% of Japanese/CJK characters; 2009-2010 Top-50 structural gap will be handled via Top-50 sensitivity analysis.",
    }]
    return df, jp_unique, log


def main() -> None:
    us_df, us_unique, log_us = process_us_hot100()
    no1_df, log_no1 = process_tidytuesday_no1()
    jp_df, jp_unique, log_jp = process_japan_yearend()

    full_log = log_us + log_no1 + log_jp
    report_path = PROC_DIR / "imputation_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(full_log, f, indent=2)

    total_imputed = sum(item["nulls_before"] for item in full_log)
    total_remaining = sum(item["nulls_after"] for item in full_log)
    print(f"Pipeline complete! Cells imputed: {total_imputed:,} | Remaining NaNs: {total_remaining}")
    print(f"US Hot 100 rows: {len(us_df):,} | Unique tracks to enrich: {len(us_unique):,}")
    print(f"TidyTuesday #1 rows: {len(no1_df):,} | primary_macro_genre coverage: {(no1_df['primary_macro_genre'] != 'Unknown').mean()*100:.2f}%")
    print(f"Japan Year-End rows: {len(jp_df):,} | Unique tracks to enrich: {len(jp_unique):,}")


if __name__ == "__main__":
    main()
