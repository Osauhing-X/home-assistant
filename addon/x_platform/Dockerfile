FROM --platform=$BUILDPLATFORM node:22-alpine AS ui
WORKDIR /ui
COPY web/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.13-alpine
WORKDIR /app
COPY adapter.py /app/
COPY --from=ui /ui/dist/launcher.html /app/launcher.html
COPY vendor/extaas_com /app/extaas_com
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "/app/adapter.py"]
