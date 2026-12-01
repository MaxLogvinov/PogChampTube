# syntax=docker/dockerfile:1.7
# nginx: TLS, SPA static, reverse proxy, media auth_request (ADR-0008). Runs as non-root.

# Swagger UI assets are self-hosted: strict CSP, no CDN (architecture.md §5).
FROM node:24.22.2-alpine AS swagger
WORKDIR /tmp/swagger
ARG SWAGGER_SHA512=XPBzLiPyIvwg2KYyNZIxOVS77pD0SNMbiSIwvpPXbU5bC/F4zvXxGraK3Hpyxug1b89fH5T29gSsW6rBxMmPyg==
RUN npm pack --silent swagger-ui-dist@5.35.1 \
    && test "$(node -e "process.stdout.write(require('crypto').createHash('sha512').update(require('fs').readFileSync('swagger-ui-dist-5.35.1.tgz')).digest('base64'))")" = "$SWAGGER_SHA512" \
    && tar -xzf swagger-ui-dist-5.35.1.tgz \
    && mkdir /out \
    && cp package/swagger-ui.css package/swagger-ui-bundle.js package/favicon-32x32.png /out/

FROM nginx:1.30.8-alpine
RUN rm -f /etc/nginx/conf.d/default.conf
COPY nginx.conf /etc/nginx/nginx.conf
COPY snippets/ /etc/nginx/snippets/
# Placeholder SPA until the frontend build replaces it (stage 3).
COPY static/ /usr/share/nginx/html/
COPY --from=swagger /out/ /usr/share/nginx/docs/
COPY swagger/ /usr/share/nginx/docs/
ENV NGINX_ENTRYPOINT_QUIET_LOGS=1
USER nginx
EXPOSE 8080 8443
