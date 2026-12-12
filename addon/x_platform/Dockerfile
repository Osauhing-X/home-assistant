ARG CORE_IMAGE=ghcr.io/osauhing-x/workspace-core:latest
FROM --platform=$BUILDPLATFORM node:22-alpine AS ui
WORKDIR /ui
COPY web/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM ${CORE_IMAGE} AS core
RUN printf '%s\n' "$CORE_BUILD_REVISION" "$CORE_BUILD_CREATED" > /workspace-build.txt
FROM python:3.13-alpine
# Workspace receives its own root and app-specific storage, not HA's config.
COPY --from=core / /srv/workspace/
COPY --from=core /workspace-build.txt /opt/x-platform/workspace-build.txt
COPY core-guard.cjs /srv/workspace/etc/x-platform-core-guard.cjs
COPY adapter.py runtime.py runtime_update.py x_entities_updates.py /opt/x-platform/
COPY --from=ui /ui/dist/launcher.html /opt/x-platform/launcher.html
COPY vendor/extaas_com /opt/x-platform/extaas_com
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 WORKSPACE_HOST_PLATFORM=home-assistant
EXPOSE 3000 8099
ENTRYPOINT ["python3", "/opt/x-platform/runtime.py"]
CMD []
