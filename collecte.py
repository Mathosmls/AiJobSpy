import random
import re
import time
import pandas as pd
from jobspy import scrape_jobs
from langdetect import DetectorFactory, LangDetectException, detect

# Keep moderate to avoid LinkedIn 429s while still fetching full descriptions
RESULTS_INDEED_HW = 4
RESULTS_LINKEDIN = 4
HOURS_OLD = 72

# Ensure deterministic language detection across runs
DetectorFactory.seed = 0

# Main configuration for Indeed & HelloWork (full descriptions, resilient to rate limits)
ZONES = [
    {
        "zone": "France",
        "location": "France",
        "country_indeed": "France",
        "sites": ["indeed", "hellowork"],
        "allowed_languages": None,
        "queries": [
            {"topic": "ros", "term": '"ROS" robotique'},
            {"topic": "mobile_robotics", "term": '"robotique mobile" OR "robot autonome" AMR AGV'},
            {"topic": "marine_robotics", "term": '"robotique marine" OR "robot sous-marin" AUV ROV USV'},
        ],
    },
    {
        "zone": "Switzerland",
        "location": "Switzerland",
        "country_indeed": "Switzerland",
        "sites": ["indeed"],
        "allowed_languages": ["en", "fr"],
        "queries": [
            {"topic": "ros", "term": '"ROS" OR "ROS2" robotics'},
            {"topic": "mobile_robotics", "term": '"mobile robotics" OR "autonomous mobile" OR AMR OR SLAM'},
            {"topic": "marine_robotics", "term": '"marine robotics" OR underwater OR AUV OR ROV OR USV'},
        ],
    },
    {
        "zone": "Belgium",
        "location": "Belgium",
        "country_indeed": "Belgium",
        "sites": ["indeed"],
        "allowed_languages": ["en", "fr"],
        "queries": [
            {"topic": "ros", "term": '"ROS" OR "ROS2" robotics'},
            {"topic": "mobile_robotics", "term": '"mobile robotics" OR "autonomous mobile" OR AMR OR AGV'},
            {"topic": "marine_robotics", "term": '"marine robotics" OR underwater OR offshore OR AUV OR ROV'},
        ],
    },
    {
        "zone": "Denmark",
        "location": "Denmark",
        "country_indeed": "Denmark",
        "sites": ["indeed"],
        "allowed_languages": ["en"],
        "queries": [
            {"topic": "ros", "term": '"ROS" OR "ROS2" robotics'},
            {"topic": "mobile_robotics", "term": '"mobile robotics" OR "autonomous mobile" OR AMR OR AGV'},
            {"topic": "marine_robotics", "term": '"marine robotics" OR underwater OR offshore OR AUV OR ROV OR USV'},
        ],
    },
    {
        "zone": "Netherlands",
        "location": "Netherlands",
        "country_indeed": "Netherlands",
        "sites": ["indeed"],
        "allowed_languages": ["en"],
        "queries": [
            {"topic": "ros", "term": '"ROS" OR "ROS2" robotics'},
            {"topic": "mobile_robotics", "term": '"mobile robotics" OR "autonomous mobile" OR AMR OR AGV'},
            {"topic": "marine_robotics", "term": '"marine robotics" OR underwater OR offshore OR AUV OR ROV OR USV'},
        ],
    },
]

# Separate conservative schedule for LinkedIn WITH fetch_description=True:
# Fewer calls + simple queries + long pauses = avoids 429 while keeping full descriptions
LINKEDIN_QUERIES = [
    {"zone": "France", "location": "France", "topic": "ros", "term": "ROS robotique", "allowed_languages": None},
    {"zone": "France", "location": "France", "topic": "marine_robotics", "term": "robotique marine", "allowed_languages": None},
    {"zone": "Switzerland", "location": "Switzerland", "topic": "ros", "term": "ROS robotics", "allowed_languages": ["en", "fr"]},
    {"zone": "Belgium", "location": "Belgium", "topic": "ros", "term": "ROS robotics", "allowed_languages": ["en", "fr"]},
    {"zone": "Denmark", "location": "Denmark", "topic": "marine_robotics", "term": "marine robotics", "allowed_languages": ["en"]},
    {"zone": "Netherlands", "location": "Netherlands", "topic": "ros", "term": "ROS robotics", "allowed_languages": ["en"]},
]

# Anti-false-positive patterns by topic (matched against title + description)
TOPIC_PATTERNS = {
    "ros": re.compile(r"\b(ros|ros2|ros 2)\b", re.IGNORECASE),
    "mobile_robotics": re.compile(
        r"\b(mobile robot(?:ics)?|autonomous mobile|amr|agv|slam|path planning|navigation|robotique mobile|robot autonome)\b",
        re.IGNORECASE,
    ),
    "marine_robotics": re.compile(
        r"\b(marine robot(?:ics)?|underwater|subsea|auv|rov|usv|asv|offshore|naval|hydrographic|robotique marine|sous-marin)\b",
        re.IGNORECASE,
    ),
}


def detect_language(text: str) -> str | None:
    """Detect ISO language code (e.g. 'en', 'fr'), or None if undetectable."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    try:
        return detect(cleaned)
    except LangDetectException:
        return None


def keep_row(row) -> bool:
    title = str(row.get("title") or "").strip()
    description = str(row.get("description") or "").strip()
    combined_text = f"{title} {description}".strip()

    # Drop rows with missing description (e.g., if a specific LinkedIn job page hit 429)
    if len(description) < 40:
        return False

    topic_pat = TOPIC_PATTERNS.get(row.get("topic"))
    if topic_pat and not topic_pat.search(combined_text):
        return False

    allowed_str = row.get("allowed_languages")
    if allowed_str:
        allowed = allowed_str.split(",")
        lang = detect_language(description)
        if lang not in allowed:
            return False

    return True


if __name__ == "__main__":
    all_frames = []

    # 1. Scrape Indeed & HelloWork first (fast, reliable descriptions)
    for zone_cfg in ZONES:
        for q in zone_cfg["queries"]:
            print(f"[Indeed/HW] [{zone_cfg['zone']}] | topic={q['topic']} | query={q['term']}")
            try:
                df = scrape_jobs(
                    site_name=zone_cfg["sites"],
                    search_term=q["term"],
                    location=zone_cfg["location"],
                    results_wanted=RESULTS_INDEED_HW,
                    hours_old=HOURS_OLD,
                    country_indeed=zone_cfg["country_indeed"],
                    fetch_description=True,
                    description_format="plain",
                )
                if df.attrs.get("errors"):
                    print("  -> Site errors:", df.attrs["errors"])
                if not df.empty:
                    df = df.copy()
                    df["search_zone"] = zone_cfg["zone"]
                    df["topic"] = q["topic"]
                    langs = zone_cfg.get("allowed_languages") or []
                    df["allowed_languages"] = ",".join(langs)
                    all_frames.append(df)
            except Exception as exc:
                print(f"  -> Error: {exc}")

            time.sleep(random.uniform(3.0, 6.0))

    # 2. Scrape LinkedIn slowly WITH full descriptions
    print("\n--- Starting conservative LinkedIn pass (with descriptions) ---")
    for idx, lq in enumerate(LINKEDIN_QUERIES):
        print(f"[LinkedIn {idx+1}/{len(LINKEDIN_QUERIES)}] [{lq['zone']}] | topic={lq['topic']} | query={lq['term']}")
        try:
            df_li = scrape_jobs(
                site_name=["linkedin"],
                search_term=lq["term"],
                location=lq["location"],
                results_wanted=RESULTS_LINKEDIN,
                hours_old=HOURS_OLD,
                fetch_description=True,
                description_format="plain",
            )
            errors_li = df_li.attrs.get("errors") or {}
            if errors_li:
                print("  -> LinkedIn errors:", errors_li)
                if "429" in str(errors_li):
                    print("  -> LinkedIn 429 detected: stopping LinkedIn pass early to protect IP.")
                    break

            if not df_li.empty:
                df_li = df_li.copy()
                df_li["search_zone"] = lq["zone"]
                df_li["topic"] = lq["topic"]
                langs = lq.get("allowed_languages") or []
                df_li["allowed_languages"] = ",".join(langs)
                all_frames.append(df_li)
        except Exception as exc:
            print(f"  -> LinkedIn exception: {exc}")
            if "429" in str(exc):
                break

        # Long randomized cooldown between LinkedIn calls (each call fetches ~4 job pages)
        if idx < len(LINKEDIN_QUERIES) - 1:
            wait_s = random.uniform(25.0, 40.0)
            print(f"  -> Cooling down {wait_s:.1f}s before next LinkedIn query...")
            time.sleep(wait_s)

    if not all_frames:
        print("\nNo jobs scraped across all searches.")
        raise SystemExit(0)

    combined = pd.concat(all_frames, ignore_index=True)
    print(f"\nRaw scraped rows: {len(combined)}")

    # Deduplicate within the current run
    if "job_url" in combined.columns:
        combined = combined.drop_duplicates(subset=["job_url"], keep="first")
    combined = combined.drop_duplicates(
        subset=["title", "company", "location"], keep="first"
    ).copy()
    print(f"After internal deduplication: {len(combined)}")

    filtered = combined[combined.apply(keep_row, axis=1)].copy()
    print(f"After topic, description & language filters: {len(filtered)}")

    if not filtered.empty:
        print("\nBreakdown by zone and topic:")
        print(filtered.groupby(["search_zone", "topic"]).size())

        cols = [
            c for c in ["search_zone", "topic", "site", "title", "company", "location", "job_url"]
            if c in filtered.columns
        ]
        print("\nPreview:")
        print(filtered[cols].head(25).to_string(index=False))

        filtered.to_csv("offres_filtrees.csv", index=False, encoding="utf-8-sig")
        print("\nSaved results to 'offres_filtrees.csv'.")