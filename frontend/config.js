// Where the backend API lives.
//  - Local development: backend runs on port 8000.
//  - Production: build.sh overwrites this file using the API_BASE_URL environment variable.
//  - Leave as "" if the web server proxies /api to the backend (docker-compose does this).
window.APP_CONFIG = {
  API_BASE_URL: "http://localhost:8000"
};
