# syntax=docker/dockerfile:1.7
# nginx: TLS, SPA static, reverse proxy, media auth_request (ADR-0008). Runs as non-root.
# Build context: repository root (see /.dockerignore).

# --- SPA build (React + Vite) ---
FROM node:24.22.2-alpine AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- Swagger UI assets, self-hosted: strict CSP, no CDN (architecture.md §5) ---
FROM node:24.22.2-alpine AS swagger
WORKDIR /tmp/swagger
ARG SWAGGER_SHA512=XPBzLiPyIvwg2KYyNZIxOVS77pD0SNMbiSIwvpPXbU5bC/F4zvXxGraK3Hpyxug1b89fH5T29gSsW6rBxMmPyg==
RUN npm pack --silent swagger-ui-dist@5.35.1 \
    && test "$(node -e "process.stdout.write(require('crypto').createHash('sha512').update(require('fs').readFileSync('swagger-ui-dist-5.35.1.tgz')).digest('base64'))")" = "$SWAGGER_SHA512" \
    && tar -xzf swagger-ui-dist-5.35.1.tgz \
    && mkdir /out \
    && cp package/swagger-ui.css package/swagger-ui-bundle.js package/favicon-32x32.png /out/

FROM nginx:1.30.8-alpine
# OS security fixes released after the base image (pentest F5: busybox, openssl, libxml2, ...).
RUN apk upgrade --no-cache \
    && rm -f /etc/nginx/conf.d/default.conf
COPY infra/nginx/nginx.conf /etc/nginx/nginx.conf
COPY infra/nginx/snippets/ /etc/nginx/snippets/
COPY --from=frontend /src/dist/ /usr/share/nginx/html/
COPY --from=swagger /out/ /usr/share/nginx/docs/
COPY infra/nginx/swagger/ /usr/share/nginx/docs/
ENV NGINX_ENTRYPOINT_QUIET_LOGS=1
USER nginx
EXPOSE 8080 8443
