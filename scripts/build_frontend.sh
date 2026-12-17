#!/usr/bin/env bash
# Builds the React app into public/ (served by Vercel's CDN) and bundles its entry page with the API
# so deep links such as /student/assignments/3 still load the app. Commit the result.
set -euo pipefail
cd "$(dirname "$0")/.."
(cd frontend && npm ci && npm run build)
rm -rf public && cp -r frontend/dist public
cp public/index.html backend/app/spa_index.html
