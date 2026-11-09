FROM nginx:1.27-alpine
COPY index.html /usr/share/nginx/html/
COPY css /usr/share/nginx/html/css
COPY js /usr/share/nginx/html/js
# Empty API_BASE_URL => the page calls /api on its own origin (nginx proxies to the backend)
RUN echo 'window.APP_CONFIG = { API_BASE_URL: "" };' > /usr/share/nginx/html/config.js \
 && sed -i "s# http://localhost:8000 http://127.0.0.1:8000##" /usr/share/nginx/html/index.html
COPY nginx.conf.template /etc/nginx/conf.d/default.conf
EXPOSE 80
