# SPDX-License-Identifier: AGPL-3.0-or-later
# The parts are fetched on the computer that builds, for the processor that will run them. So this builds for amd64 and arm64 without emulation.
FROM --platform=$BUILDPLATFORM python:3.14-alpine AS parts
ARG TARGETARCH
COPY requirements.txt /
RUN case "$TARGETARCH" in amd64) cpu=x86_64;; arm64) cpu=aarch64;; *) echo "No parts for $TARGETARCH" >&2; exit 1;; esac \
 && pip install --no-cache-dir --require-hashes --only-binary=:all: --platform "musllinux_1_2_$cpu" --target /parts -r /requirements.txt \
 && mkdir /data

FROM python:3.14-alpine
LABEL org.opencontainers.image.title="LibreWispr sync server" \
      org.opencontainers.image.source="https://github.com/librewispr-org/librewispr-app" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"
COPY --from=parts /parts /app
COPY LICENSE /app/
COPY sotto_server /app/sotto_server
COPY --chmod=755 sotto-server /usr/local/bin/
COPY --from=parts --chown=10001:10001 --chmod=700 /data /data
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD ["sotto-server", "health"]
ENTRYPOINT ["sotto-server"]
CMD ["serve"]
