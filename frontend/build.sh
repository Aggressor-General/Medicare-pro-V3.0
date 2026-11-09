#!/bin/sh
# Static-site build: copies the front-end into ./dist, writes config.js from the
# API_BASE_URL environment variable (e.g. https://medicare-pro-api.onrender.com) and
# tightens the Content-Security-Policy so the browser may talk ONLY to that API.
set -e
rm -rf dist && mkdir -p dist
cp -r index.html css js dist/
API="${API_BASE_URL:-}"
API="${API%/}"
printf 'window.APP_CONFIG = { API_BASE_URL: "%s" };\n' "$API" > dist/config.js
if [ -n "$API" ]; then
  # replace the local-development addresses in the CSP with the real API origin
  sed -i "s#http://localhost:8000 http://127.0.0.1:8000#$API#" dist/index.html
else
  sed -i "s# http://localhost:8000 http://127.0.0.1:8000##" dist/index.html
fi
echo "Built dist/ with API_BASE_URL=\"$API\""
