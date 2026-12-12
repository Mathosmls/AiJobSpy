import random
import re
import time
import pandas as pd
from jobspy import scrape_jobs

SEARCH_TERM = '"ROS" robotique'
LOCATION = "France"
RESULTS_OTHER_SITES = 5
RESULTS_LINKEDIN_TARGET = 8  # Desired total LinkedIn jobs
LINKEDIN_BATCH_SIZE = 2  # Small salves to reduce 429 bursts
HOURS_OLD = 72

MIN_BATCH_PAUSE = 65.0
MAX_BATCH_PAUSE = 85.0


def scrape_linkedin_in_batches(
    search_term: str,
    location: str,
    target_count: int,
    batch_size: int,
    hours_old: int,
) -> pd.DataFrame:
    """Fetch LinkedIn jobs in small batches with offsets and randomized pauses."""
    batches: list[pd.DataFrame] = []
    seen_ids: set[str] = set()
    consecutive_429 = 0
    offset = 0
    max_attempts = (target_count // max(1, batch_size)) + 3

    for attempt in range(max_attempts):
        if len(seen_ids) >= target_count:
            break

        remaining = target_count - len(seen_ids)
        current_wanted = min(batch_size, remaining)

        print(
            f"  [LinkedIn salve {attempt + 1}] wanted={current_wanted}, "
            f"offset={offset}, collected={len(seen_ids)}/{target_count}"
        )

        try:
            df_batch = scrape_jobs(
                site_name=["linkedin"],
                search_term=search_term,
                location=location,
                results_wanted=current_wanted,
                offset=offset,
                hours_old=hours_old,
                fetch_description=True,
                description_format="plain",
            )
        except TypeError:
            # Fallback if installed jobspy version does not accept `offset`
            df_batch = scrape_jobs(
                site_name=["linkedin"],
                search_term=search_term,
                location=location,
                results_wanted=current_wanted,
                hours_old=hours_old,
                fetch_description=True,
                description_format="plain",
            )
        except Exception as exc:
            print(f"  -> LinkedIn salve error: {exc}")
            consecutive_429 += 1
            if consecutive_429 >= 2:
                print("  -> Stopping LinkedIn batches after repeated errors.")
                break
            pause = random.uniform(MIN_BATCH_PAUSE, MAX_BATCH_PAUSE)
            time.sleep(pause)
            continue

        errors = df_batch.attrs.get("errors") or {}
        if "429" in str(errors):
            consecutive_429 += 1
            print(f"  -> LinkedIn 429 warning on salve {attempt + 1} (streak={consecutive_429}).")
            if consecutive_429 >= 2:
                print("  -> Two consecutive 429s: stopping LinkedIn batches early.")
                break
        else:
            consecutive_429 = 0

        if df_batch.empty:
            print("  -> No more LinkedIn jobs returned for this query.")
            break

        new_rows = []
        for _, row in df_batch.iterrows():
            key = str(row.get("job_url") or row.get("id") or f"{row.get('title')}_{row.get('company')}")
            if key not in seen_ids:
                seen_ids.add(key)
                new_rows.append(row)

        if not new_rows:
            print("  -> Salve returned only duplicates; stopping LinkedIn pagination.")
            break

        batches.append(pd.DataFrame(new_rows))
        offset += current_wanted

        if len(seen_ids) < target_count and attempt < max_attempts - 1:
            pause = random.uniform(MIN_BATCH_PAUSE, MAX_BATCH_PAUSE)
            print(f"  -> Pausing {pause:.1f}s before next LinkedIn salve...")
            time.sleep(pause)

    if not batches:
        return pd.DataFrame()
    return pd.concat(batches, ignore_index=True)


print("Scraping jobs from Indeed and HelloWork...")
other_jobs = scrape_jobs(
    site_name=["indeed", "hellowork"],
    search_term=SEARCH_TERM,
    location=LOCATION,
    results_wanted=RESULTS_OTHER_SITES,
    hours_old=HOURS_OLD,
    country_indeed="France",
    fetch_description=True,
    description_format="plain",
)

print("Scraping jobs from LinkedIn in batches...")
linkedin_jobs = scrape_linkedin_in_batches(
    search_term=SEARCH_TERM,
    location=LOCATION,
    target_count=RESULTS_LINKEDIN_TARGET,
    batch_size=LINKEDIN_BATCH_SIZE,
    hours_old=HOURS_OLD,
)

frames = [df for df in [other_jobs, linkedin_jobs] if df is not None and not df.empty]
jobs = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

print(f"\nRaw jobs fetched: {len(jobs)}")

if not jobs.empty:
    # Non-capturing group avoids pandas regex match-group warning
    pattern = re.compile(r"\b(?:ros|ros2|ros 2)\b", re.IGNORECASE)

    mask = (
        jobs["title"].fillna("").str.contains(pattern, regex=True)
        | jobs["description"].fillna("").str.contains(pattern, regex=True)
    )
    filtered_jobs = jobs[mask].copy()

    print(f"Filtered jobs matching ROS/ROS2: {len(filtered_jobs)}")
    print("\nBreakdown by site:")
    print(filtered_jobs["site"].value_counts())

    cols = [c for c in ["site", "title", "company", "location", "job_url"] if c in filtered_jobs.columns]
    print("\nPreview:")
    print(filtered_jobs[cols].head(10).to_string(index=False))

    filtered_jobs.to_csv("test_offres.csv", index=False, encoding="utf-8-sig")
    print("\nSaved filtered results to 'test_offres.csv'.")