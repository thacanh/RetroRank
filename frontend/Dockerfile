FROM node:24-bookworm-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS build
ENV SCARF_ANALYTICS=false
WORKDIR /srv/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit
COPY frontend/ ./
RUN npm run build
RUN mkdir -p dist/api-docs-assets && cp node_modules/swagger-ui-dist/swagger-ui-bundle.js node_modules/swagger-ui-dist/swagger-ui.css node_modules/swagger-ui-dist/favicon-32x32.png dist/api-docs-assets/

FROM nginx:1.30-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3
RUN apk upgrade --no-cache busybox busybox-binsh ssl_client libxml2 libcrypto3 libssl3
ENV APP_ORIGIN=http://localhost:5173 NGINX_ENVSUBST_FILTER=^APP_ORIGIN$
COPY frontend/nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /srv/frontend/dist /usr/share/nginx/html
EXPOSE 8080
