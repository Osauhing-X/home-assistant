# Use the same public Workspace release as standalone Docker.
ARG CORE_IMAGE=ghcr.io/osauhing-x/workspace-core:latest
FROM ${CORE_IMAGE}
ENV WORKSPACE_HOST_PLATFORM=home-assistant CORE_DATA_PATH=/data HOST=0.0.0.0 PORT=3000
COPY --chmod=755 run.sh /usr/local/bin/workspace-home-assistant
ENTRYPOINT ["/usr/local/bin/workspace-home-assistant"]
CMD ["node", "runtime/core-server.js"]
