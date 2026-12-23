#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export GH_HOST=github.com
gh auth status -h github.com || gh auth login -h github.com -p https -w -s workflow
owner=$(gh api user --jq .login)
repo="$owner/brentford-tickets"
url="https://github.com/$repo.git"
config=$(python3 - <<'PY'
import json
from pathlib import Path
user, = json.loads(Path("users.json").read_text()).values()
print(json.dumps({"tickets": user}))
PY
)
if ! git remote get-url origin >/dev/null 2>&1; then
  gh repo create "$repo" --public
  git remote add origin "$url"
fi
[[ $(git remote get-url origin) == "$url" ]] || { echo "Unexpected origin. Stopping."; exit 1; }
printf '%s' "$config" | gh secret set USERS_JSON -R "$repo"
git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push -u origin main
latest_run() {
  gh run list -R "$repo" --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId'
}
previous=$(latest_run)
for i in {1..12}; do
  if gh workflow run brentford-tickets.yml -R "$repo" --ref main; then break; fi
  sleep 5
done
for i in {1..24}; do
  run=$(latest_run)
  [[ -n "$run" && "$run" != "$previous" ]] && break
  sleep 5
done
[[ -n "$run" && "$run" != "$previous" ]] || { echo "Check https://github.com/$repo/actions"; exit 1; }
gh run watch "$run" -R "$repo" --exit-status
feed="https://raw.githubusercontent.com/$repo/main/docs/tickets.ics"
echo "Calendar URL: $feed"
for i in {1..12}; do
  if data=$(curl -fsSL "$feed") && grep -q '^BEGIN:VCALENDAR' <<<"$data" && grep -q '^END:VCALENDAR' <<<"$data"; then
    echo "Verified feed with $(grep -c '^BEGIN:VEVENT' <<<"$data" || true) events."
    exit 0
  fi
  sleep 5
done
echo "Could not verify public feed."
exit 1
