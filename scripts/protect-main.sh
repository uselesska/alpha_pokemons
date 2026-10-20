#!/usr/bin/env bash
# Защита ветки main: изменения только через PR с одним аппрувом, без force-push и удаления.
#
# Нужны: gh (https://cli.github.com) и `gh auth login` под админом репозитория.
# Запуск из корня репозитория:  bash scripts/protect-main.sh [owner/repo]
#
# Для приватного репозитория на бесплатном аккаунте GitHub защита веток недоступна —
# нужен публичный репозиторий, GitHub Pro или организация на плане Team.
set -euo pipefail

REPO="${1:-$(gh repo view --json nameWithOwner -q .nameWithOwner)}"
BRANCH="main"

echo "Защищаю ${REPO}:${BRANCH}"

gh api --method PUT "repos/${REPO}/branches/${BRANCH}/protection" \
  -H "Accept: application/vnd.github+json" \
  --input - <<'JSON'
{
  "required_status_checks": null,
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "required_approving_review_count": 1,
    "dismiss_stale_reviews": true,
    "require_code_owner_reviews": false
  },
  "restrictions": null,
  "required_linear_history": false,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_conversation_resolution": true
}
JSON

echo "Готово. Проверка: gh api repos/${REPO}/branches/${BRANCH}/protection"
