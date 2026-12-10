ARG CORE_IMAGE=ghcr.io/osauhing-x/workspace-core:latest
FROM --platform=$BUILDPLATFORM node:22-alpine AS ui
WORKDIR /ui
COPY web/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM alpine:3.23 AS policy
RUN apk add --no-cache build-base linux-headers
COPY core-sandbox.c /src/core-sandbox.c
RUN cc -std=c17 -Wall -Wextra -Werror -Os -static /src/core-sandbox.c -o /workspace-sandbox

FROM ${CORE_IMAGE}
RUN apk add --no-cache python3
COPY --from=policy /workspace-sandbox /usr/local/bin/oux-workspace-sandbox
COPY adapter.py runtime.py /opt/x-platform/
COPY --from=ui /ui/dist/launcher.html /opt/x-platform/launcher.html
COPY vendor/extaas_com /opt/x-platform/extaas_com
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 WORKSPACE_HOST_PLATFORM=home-assistant
EXPOSE 3000 8099
ENTRYPOINT ["python3", "/opt/x-platform/runtime.py"]
CMD []
