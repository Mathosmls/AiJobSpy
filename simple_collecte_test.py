import re
from jobspy import scrape_jobs

SEARCH_TERM = '"ROS" robotique'
LOCATION = "France"
RESULTS_PER_SITE = 5
HOURS_OLD = 72

print("Scraping jobs from LinkedIn, Indeed, and HelloWork...")

jobs = scrape_jobs(
    site_name=["linkedin", "indeed", "hellowork"],
    search_term=SEARCH_TERM,
    location=LOCATION,
    results_wanted=RESULTS_PER_SITE,
    hours_old=HOURS_OLD,
    country_indeed="France",
    fetch_description=True,
    description_format="plain",
)

print(f"\nRaw jobs fetched: {len(jobs)}")

if not jobs.empty:
    # Strict whole-word filter on title + description (case-insensitive)
    pattern = re.compile(r"\b(ros|ros2|ros 2)\b", re.IGNORECASE)

    mask = (
        jobs["title"].fillna("").str.contains(pattern)
        | jobs["description"].fillna("").str.contains(pattern)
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