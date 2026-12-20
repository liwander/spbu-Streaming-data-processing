import os

from redis import Redis

KAFKA_SERVERS = os.getenv("KAFKA_SERVERS", "localhost:9092")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
TOPIC = "sensor-readings"
PARTITIONS = 12
GROUP_ID = "sensor-aggregators"
ZONES = ("north", "east", "south", "west")

BUCKET_SECONDS = 5
BUCKET_TTL = 2 * 60 * 60
BUCKET_PREFIX = "sensor-stream:bucket:"
META_KEY = "sensor-stream:meta"
OFFSETS_KEY = "sensor-stream:offsets"
ALERTS_KEY = "sensor-stream:alerts"


def open_redis():
    return Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=5)
