FROM python:3.13-alpine
WORKDIR /app
COPY adapter.py /app/
COPY vendor/extaas_com /app/extaas_com
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "/app/adapter.py"]
