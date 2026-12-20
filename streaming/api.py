import json
import time
from collections import Counter
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from redis.exceptions import RedisError

from .config import ALERTS_KEY, BUCKET_PREFIX, BUCKET_SECONDS, BUCKET_TTL, META_KEY, ZONES, open_redis

WEB = Path(__file__).resolve().parent.parent / "web"
STEPS = {1: 5, 5: 5, 15: 15}
store = open_redis()
app = FastAPI(title="Sensor Stream")
app.mount("/assets", StaticFiles(directory=WEB), name="assets")


def zone_stats(totals, zone):
    count = totals[f"{zone}:count"]
    return {
        "count": count,
        "temperature": round(totals[f"{zone}:temperature"] / (count * 10), 1) if count else None,
        "humidity": round(totals[f"{zone}:humidity"] / (count * 10), 1) if count else None,
        "alerts": totals[f"{zone}:alerts"],
    }


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(WEB / "index.html")


@app.get("/health")
def health():
    try:
        store.ping()
    except RedisError as error:
        raise HTTPException(status_code=503, detail="Data store unavailable") from error
    return {"status": "ok"}


@app.get("/api/dashboard")
def dashboard(response: Response, minutes: Literal["1", "5", "15"] = "1"):
    now = int(time.time())
    duration = int(minutes)
    step = STEPS[duration]
    end = now - now % step
    start = end - (duration * 60 - step)
    minute_start = now - now % BUCKET_SECONDS - (60 - BUCKET_SECONDS)
    first_bucket = min(start, minute_start)
    bucket_times = range(first_bucket, now + 1, BUCKET_SECONDS)

    try:
        with store.pipeline() as pipe:
            pipe.hgetall(META_KEY)
            pipe.lrange(ALERTS_KEY, 0, 63)
            for timestamp in bucket_times:
                pipe.hgetall(f"{BUCKET_PREFIX}{timestamp}")
            meta, alerts, *values = pipe.execute()
    except RedisError as error:
        raise HTTPException(status_code=503, detail="Data store unavailable") from error

    points = {timestamp: Counter() for timestamp in range(start, end + 1, step)}
    last_minute = Counter()
    for timestamp, value in zip(bucket_times, values, strict=True):
        bucket = {key: int(total) for key, total in value.items()}
        if timestamp >= minute_start:
            last_minute.update(bucket)
        if timestamp >= start:
            points[timestamp - timestamp % step].update(bucket)

    zone_summaries = {zone: zone_stats(last_minute, zone) for zone in ZONES}
    overall = Counter()
    for zone in ZONES:
        for field in ("count", "temperature", "humidity", "alerts"):
            overall[f"all:{field}"] += last_minute[f"{zone}:{field}"]

    alert_events = sorted((json.loads(alert) for alert in alerts), key=lambda alert: alert["timestamp"], reverse=True)
    response.headers["Cache-Control"] = "no-store"
    return {
        "updated_at": now,
        "last_reading_at": int(meta.get("last_timestamp", 0)) or None,
        "processed": int(meta.get("processed", 0)),
        "rejected": int(meta.get("rejected", 0)),
        "summary": zone_stats(overall, "all"),
        "zones": zone_summaries,
        "series": [
            {"timestamp": timestamp, "zones": {zone: zone_stats(totals, zone) for zone in ZONES}}
            for timestamp, totals in points.items()
        ],
        "alerts": [alert for alert in alert_events if alert["timestamp"] >= now - BUCKET_TTL][:8],
    }
