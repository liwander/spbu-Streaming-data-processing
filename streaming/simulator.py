import json
import math
import os
import random
import signal
import time
from threading import Event

from confluent_kafka import Producer

from .config import KAFKA_SERVERS, TOPIC, ZONES


def reading(index, now):
    zone = index % len(ZONES)
    temperature = (21.5, 23.0, 25.0, 22.0)[zone]
    temperature += 0.9 * math.sin(now / 40 + zone) + random.gauss(0, 0.35)
    humidity = 50 + 4 * zone + 2.5 * math.cos(now / 55 + zone) + random.gauss(0, 1)

    if random.random() < 0.025:
        if random.random() < 0.5:
            temperature += random.uniform(11, 16)
        else:
            humidity += random.uniform(21, 28)

    return {
        "sensor_id": f"sensor-{index + 1:03d}",
        "zone": ZONES[zone],
        "timestamp": int(now),
        "temperature": round(temperature, 1),
        "humidity": round(humidity, 1),
    }


def main():
    rate = int(os.getenv("EVENT_RATE", "24"))
    sensor_count = int(os.getenv("SENSOR_COUNT", "120"))
    if rate < 1 or sensor_count < len(ZONES):
        raise ValueError(f"EVENT_RATE must be positive and SENSOR_COUNT must be at least {len(ZONES)}")

    stopped = Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    signal.signal(signal.SIGINT, lambda *_: stopped.set())

    producer = Producer({
        "bootstrap.servers": KAFKA_SERVERS,
        "enable.idempotence": True,
        "linger.ms": 25,
        "delivery.timeout.ms": 15000,
        "queue.buffering.max.messages": 10000,
    })
    failures = []

    def delivered(error, _message):
        if error is not None and not failures:
            failures.append(error)

    print(f"Simulating {sensor_count} sensors at {rate} readings/s", flush=True)
    tick = time.monotonic()
    index = 0
    interval = 0.1
    remainder = 0

    while not stopped.is_set() and not failures:
        producer.poll(0)
        batch, remainder = divmod(remainder + rate, 10)
        for _ in range(batch):
            event = reading(index, time.time())
            try:
                producer.produce(
                    TOPIC,
                    key=event["sensor_id"],
                    value=json.dumps(event),
                    on_delivery=delivered,
                )
            except BufferError:
                break
            index = (index + 1) % sensor_count
        tick = max(tick + interval, time.monotonic())
        stopped.wait(max(0, tick - time.monotonic()))

    undelivered = producer.flush(20)
    if failures or undelivered:
        raise RuntimeError(f"Could not deliver readings: {failures or undelivered}")


if __name__ == "__main__":
    main()
