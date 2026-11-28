# Garage ships as a scratch image running as root. Re-package the static binary so it runs
# as an unprivileged user with data dirs it owns (named volumes inherit this ownership).
FROM dxflrs/garage:v2.6.0 AS garage

FROM alpine:3.24.4
RUN addgroup -S -g 10001 garage && adduser -S -D -H -u 10001 -G garage garage \
    && mkdir -p /var/lib/garage/meta /var/lib/garage/data \
    && chown -R garage:garage /var/lib/garage
COPY --from=garage /garage /usr/local/bin/garage
COPY garage.toml /etc/garage.toml
USER garage
EXPOSE 3900
ENTRYPOINT ["/usr/local/bin/garage"]
CMD ["server"]
