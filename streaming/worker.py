import json
import signal
import time
from pathlib import Path
from threading import Event

from confluent_kafka import Consumer, KafkaException, TopicPartition

from .config import (
    ALERTS_KEY,
    BUCKET_PREFIX,
    BUCKET_SECONDS,
    BUCKET_TTL,
    GROUP_ID,
    KAFKA_SERVERS,
    META_KEY,
    OFFSETS_KEY,
    TOPIC,
    ZONES,
    open_redis,
)


def parse_reading(payload, now):
    try:
        event = json.loads(payload)
    except (TypeError, ValueError, RecursionError):
        return None

    if not isinstance(event, dict):
        return None
    timestamp = event.get("timestamp")
    if type(timestamp) is not int or not 0 < timestamp <= now + BUCKET_SECONDS:
        return None
    if event.get("zone") not in ZONES:
        return None
    sensor_id = event.get("sensor_id")
    if not isinstance(sensor_id, str) or not 1 <= len(sensor_id) <= 64 or not sensor_id.isprintable():
        return None

    temperature = event.get("temperature")
    humidity = event.get("humidity")
    if type(temperature) not in (int, float) or not -50 <= temperature <= 85:
        return None
    if type(humidity) not in (int, float) or not 0 <= humidity <= 100:
        return None
    return event


def write_batch(store, aggregate, messages):
    now = int(time.time())
    offsets = {}
    with store.pipeline(transaction=False) as pipe:
        for message in messages:
            if message.error():
                raise KafkaException(message.error())

            partition, offset = message.partition(), message.offset()
            offsets[partition] = offset + 1
            event = parse_reading(message.value(), now)
            if event is None:
                aggregate(
                    keys=[OFFSETS_KEY, META_KEY, BUCKET_PREFIX, ALERTS_KEY],
                    args=[partition, offset, ""],
                    client=pipe,
                )
                continue

            zone = event["zone"]
            timestamp = event["timestamp"]
            temperature = round(event["temperature"] * 10)
            humidity = round(event["humidity"] * 10)
            bucket = timestamp - timestamp % BUCKET_SECONDS
            reasons = []
            if temperature >= 300:
                reasons.append("High temperature")
            if humidity < 350:
                reasons.append("Low humidity")
            elif humidity > 650:
                reasons.append("High humidity")
            alert = json.dumps({
                "sensor_id": event["sensor_id"],
                "zone": zone,
                "timestamp": timestamp,
                "temperature": temperature / 10,
                "humidity": humidity / 10,
                "reasons": reasons,
            }) if reasons else ""

            aggregate(
                keys=[OFFSETS_KEY, META_KEY, f"{BUCKET_PREFIX}{bucket}", ALERTS_KEY],
                args=[partition, offset, zone, timestamp, bucket + BUCKET_TTL,
                      temperature, humidity, alert, BUCKET_TTL],
                client=pipe,
            )

        pipe.execute()

    return [TopicPartition(TOPIC, partition, offset) for partition, offset in offsets.items()]


def main():
    stopped = Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    signal.signal(signal.SIGINT, lambda *_: stopped.set())

    store = open_redis()
    aggregate = store.register_script(Path(__file__).with_name("aggregate.lua").read_text(encoding="utf-8"))
    consumer = Consumer({
        "bootstrap.servers": KAFKA_SERVERS,
        "group.id": GROUP_ID,
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
        "enable.auto.offset.store": False,
    })

    def assigned(_consumer, partitions):
        print(f"Assigned partitions: {', '.join(str(p.partition) for p in partitions)}", flush=True)

    try:
        consumer.subscribe([TOPIC], on_assign=assigned)
        while not stopped.is_set():
            messages = consumer.consume(num_messages=256, timeout=1.0)
            if not messages:
                continue
            offsets = write_batch(store, aggregate, messages)
            committed = consumer.commit(offsets=offsets, asynchronous=False)
            for partition in committed:
                if partition.error is not None:
                    raise KafkaException(partition.error)
    finally:
        consumer.close()
        store.close()


if __name__ == "__main__":
    main()
