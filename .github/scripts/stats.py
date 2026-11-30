"""Appends today's GitHub numbers for Tessera and its Homebrew tap to CSV files in the current folder.

Traffic (views, clones, referrers) needs STATS_TOKEN with read access to repository administration;
without it, only stars, forks, watchers and download counts are recorded."""

import csv
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

REPOS = {"tessera": "AdityaSeth777/Tessera", "tap": "AdityaSeth777/homebrew-tap"}
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
TODAY = date.today().isoformat()


def get(path: str, token: str | None):
    req = urllib.request.Request(f"https://api.github.com/{path}", headers={
        "Accept": "application/vnd.github+json", "User-Agent": "tessera-stats",
        **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        print(f"  {path}: HTTP {e.code}")
        return None


def upsert(name: str, key_fields: list[str], rows: list[dict]):
    """Merges rows into a CSV, replacing rows with the same key (traffic days get revised for ~2 days)."""
    path = OUT / name
    existing, fields = {}, list(key_fields)
    if path.exists():
        with path.open() as f:
            reader = csv.DictReader(f)
            fields += [c for c in reader.fieldnames or [] if c not in fields]
            for row in reader:
                existing[tuple(row[k] for k in key_fields)] = row
    for row in rows:
        fields += [c for c in row if c not in fields]
        existing[tuple(str(row[k]) for k in key_fields)] = {k: str(v) for k, v in row.items()}
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for k in sorted(existing):
            w.writerow({fk: existing[k].get(fk, "") for fk in fields})


def main():
    gh_token = os.environ.get("GITHUB_TOKEN")
    stats_token = os.environ.get("STATS_TOKEN") or None
    summary = {"date": TODAY}

    for label, repo in REPOS.items():
        info = get(f"repos/{repo}", gh_token)
        if info:
            summary.update({f"{label}_stars": info["stargazers_count"], f"{label}_forks": info["forks_count"],
                            f"{label}_watchers": info["subscribers_count"]})

        downloads = []
        for rel in get(f"repos/{repo}/releases?per_page=100", gh_token) or []:
            for asset in rel.get("assets", []):
                downloads.append({"date": TODAY, "repo": label, "release": rel["tag_name"],
                                  "asset": asset["name"], "downloads": asset["download_count"]})
        if downloads:
            upsert("downloads.csv", ["date", "repo", "release", "asset"], downloads)
        summary[f"{label}_downloads_total"] = sum(d["downloads"] for d in downloads)

        if not stats_token:
            continue
        for kind in ("views", "clones"):
            data = get(f"repos/{repo}/traffic/{kind}?per=day", stats_token)
            if data:
                upsert(f"traffic_{kind}.csv", ["date", "repo"], [
                    {"date": d["timestamp"][:10], "repo": label, "count": d["count"], "uniques": d["uniques"]}
                    for d in data.get(kind, [])])
        refs = get(f"repos/{repo}/traffic/popular/referrers", stats_token)
        if refs:
            upsert("referrers.csv", ["date", "repo", "referrer"], [
                {"date": TODAY, "repo": label, "referrer": r["referrer"], "count": r["count"], "uniques": r["uniques"]}
                for r in refs])
        paths = get(f"repos/{repo}/traffic/popular/paths", stats_token)
        if paths:
            upsert("popular_paths.csv", ["date", "repo", "path"], [
                {"date": TODAY, "repo": label, "path": p["path"], "count": p["count"], "uniques": p["uniques"]}
                for p in paths])

    summary["traffic_recorded"] = "yes" if stats_token else "no (STATS_TOKEN not set)"
    summary["recorded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    upsert("daily.csv", ["date"], [summary])
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
