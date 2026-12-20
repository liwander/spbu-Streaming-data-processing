FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY streaming/ streaming/
COPY web/ web/

USER 10001:10001
CMD ["uvicorn", "streaming.api:app", "--host", "0.0.0.0", "--port", "8080"]
