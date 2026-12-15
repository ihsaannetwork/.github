#!/usr/bin/env python3
"""Generate the combined GitHub activity graph for the ihsaannetwork organisation.

Counts events in every non-fork repository in the organisation over the
last 365 days (UTC):
- non-merge commits on the default branch, by author date
- pull requests opened, by created date
- issues opened (excluding pull requests), by created date
- pull request reviews submitted, by submitted date

Output: assets/github-activity.svg (same grid style as the profile README preview).

Token: uses GITHUB_TOKEN or GH_TOKEN from the environment. If neither is
set, falls back to `gh auth token --user ihsaan-fosis`. Reading the private
repositories needs a token with access to them, such as an organisation
owner token. The default Actions token for this repository cannot read
the other private repositories.

Usage: python3 scripts/generate-activity.py [output.svg]
"""
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

ORG = "ihsaannetwork"
END = datetime.now(timezone.utc).date()
START = END - timedelta(days=364)


def get_token():
    for var in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(var):
            return os.environ[var]
    return subprocess.check_output(
        ["gh", "auth", "token", "--user", "ihsaan-fosis"], text=True
    ).strip()


TOKEN = get_token()


def api(path):
    req = urllib.request.Request(
        f"https://api.github.com/{path}",
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "ihsaan-org-activity",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def api_all(path, max_pages=40):
    out, page = [], 1
    sep = "&" if "?" in path else "?"
    while page <= max_pages:
        batch = api(f"{path}{sep}per_page=100&page={page}")
        if not batch:
            break
        out.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return out


def day_of(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(
        timezone.utc
    ).date()


def collect():
    counts = defaultdict(int)
    breakdown = Counter()
    repos = [r for r in api(f"orgs/{ORG}/repos?type=all&per_page=100") if not r.get("fork")]
    for repo in repos:
        full, branch = repo["full_name"], repo["default_branch"]
        for c in api_all(f"repos/{full}/commits?sha={urllib.parse.quote(branch)}"):
            if len(c.get("parents", [])) > 1:
                continue
            stamp = c["commit"]["author"] or c["commit"]["committer"]
            d = day_of(stamp["date"])
            if START <= d <= END:
                counts[d] += 1
                breakdown[f"commits:{full}"] += 1
        pulls = api_all(f"repos/{full}/pulls?state=all&sort=created&direction=desc")
        for pr in pulls:
            d = day_of(pr["created_at"])
            if START <= d <= END:
                counts[d] += 1
                breakdown[f"prs_opened:{full}"] += 1
            if day_of(pr["updated_at"]) >= START:
                for rev in api_all(f"repos/{full}/pulls/{pr['number']}/reviews"):
                    if rev.get("state") == "DISMISSED":
                        continue
                    rd = day_of(rev["submitted_at"])
                    if START <= rd <= END:
                        counts[rd] += 1
                        breakdown[f"reviews:{full}"] += 1
        for iss in api_all(f"repos/{full}/issues?state=all&sort=created&direction=desc"):
            if "pull_request" in iss:
                continue
            d = day_of(iss["created_at"])
            if START <= d <= END:
                counts[d] += 1
                breakdown[f"issues:{full}"] += 1
        print(f"done {full}", file=sys.stderr)
    return repos, counts, breakdown


def render(repos, counts, out_path):
    days = [START + timedelta(days=i) for i in range(365)]
    vals = [counts[d] for d in days]
    positive = sorted(v for v in vals if v > 0)
    if positive:
        at = lambda p: positive[min(len(positive) - 1, int(len(positive) * p))]
        t1, t2, t3 = at(0.25), at(0.5), at(0.75)
    else:
        t1 = t2 = t3 = 1
    level = lambda c: 0 if c == 0 else 1 if c <= t1 else 2 if c <= t2 else 3 if c <= t3 else 4

    colors = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
    blanks = (START.weekday() + 1) % 7  # Sunday = 0
    weeks = -(-(blanks + len(days)) // 7)
    cell, gap, pad = 10, 3, 24
    pitch = cell + gap
    width = pad * 2 + weeks * pitch - gap
    height = pad + 58 + 7 * pitch - gap + 26 + pad
    grid_y = pad + 58
    total = sum(vals)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<rect width="{width}" height="{height}" rx="12" fill="#0d1117"/>',
        f'<text x="{pad}" y="{pad + 22}" fill="#e6edf3" font-family="Segoe UI,Helvetica,Arial,sans-serif" font-size="20" font-weight="600">GitHub Activity</text>',
        f'<text x="{pad}" y="{pad + 44}" fill="#8b949e" font-family="Segoe UI,Helvetica,Arial,sans-serif" font-size="13">{total:,} contributions in {len(repos)} IHSAAN repos in the last year</text>',
    ]
    for i, d in enumerate(days):
        idx = blanks + i
        x, y = pad + (idx // 7) * pitch, grid_y + (idx % 7) * pitch
        parts.append(
            f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" '
            f'fill="{colors[level(counts[d])]}"><title>{counts[d]} contributions on {d.isoformat()}</title></rect>'
        )
    legend_y = height - pad - 12
    legend_x = width - pad - (38 + 5 * pitch + 34)
    parts.append(f'<text x="{legend_x}" y="{legend_y + 9}" fill="#8b949e" font-family="Segoe UI,Helvetica,Arial,sans-serif" font-size="11">Less</text>')
    for i in range(5):
        parts.append(f'<rect x="{legend_x + 34 + i * pitch}" y="{legend_y}" width="{cell}" height="{cell}" rx="2" fill="{colors[i]}"/>')
    parts.append(f'<text x="{legend_x + 34 + 5 * pitch}" y="{legend_y + 9}" fill="#8b949e" font-family="Segoe UI,Helvetica,Arial,sans-serif" font-size="11">More</text>')
    parts.append("</svg>")
    with open(out_path, "w") as f:
        f.write("\n".join(parts))
    print(f"wrote {out_path}: {width}x{height}, total {total:,}")


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "assets/github-activity.svg"
    repos, counts, breakdown = collect()
    by_type = Counter()
    for key, value in breakdown.items():
        by_type[key.split(":")[0]] += value
    print(f"window {START}..{END}")
    for repo in repos:
        f = repo["full_name"]
        print(f"  {f}: commits={breakdown[f'commits:{f}']} prs={breakdown[f'prs_opened:{f}']} issues={breakdown[f'issues:{f}']} reviews={breakdown[f'reviews:{f}']}")
    print(f"totals by type: {dict(by_type)} grand={sum(counts.values())}")
    render(repos, counts, out_path)


if __name__ == "__main__":
    main()
