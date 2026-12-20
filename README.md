# Sensor Stream

Sensor Stream processes simulated temperature and humidity readings from 120 IoT sensors in four zones. The dashboard shows live readings, per-zone averages, and alerts for readings outside the temperature or humidity thresholds.

## Run locally

Start Docker and run this command from the repository root.

```sh
docker compose up --build -d
```

Open [localhost:8080](http://localhost:8080). Allow a few seconds for the first readings. The dashboard refreshes every two seconds and can display the last 1, 5, or 15 minutes. Select a metric and use the zone buttons to control which lines appear on the chart.

```sh
docker compose down
```

The named volumes preserve the broker log, consumer offsets, and Redis data across restarts. To start from an empty dataset, remove both named volumes together with `docker compose down -v`.

## Data flow

```mermaid
flowchart LR
    S[Sensor simulator] --> K[Redpanda topic]
    K --> W1[Worker 1]
    K --> W2[Worker 2]
    K --> W3[Worker N]
    W1 --> R[(Redis)]
    W2 --> R
    W3 --> R
    R --> A[FastAPI]
    A --> D[Web dashboard]
```

The simulator publishes JSON events keyed by sensor ID to the `sensor-readings` topic. Redpanda provides a Kafka-compatible log with 12 partitions and one day of retention. Workers join the `sensor-aggregators` consumer group. Each worker validates the readings and writes counts, sums, and alert counts into five-second event-time buckets in Redis. The API computes weighted averages from these sums and counts. Buckets expire after two hours.

A Redis script updates the bucket and the partition's processed offset together. Workers commit their Kafka offsets after Redis acknowledges the batch. If a worker restarts between the Redis write and the Kafka commit, the script skips the replayed offsets. Invalid readings are counted separately and their offsets advance so they cannot stall a partition.

An alert represents a reading at or above 30 °C or relative humidity below 35% or above 65%. The simulator occasionally produces an outlier so the alert path can be observed during a demo.

## Scale the workers

```sh
docker compose up -d --scale worker=3
docker compose logs worker
docker compose exec redpanda rpk group describe sensor-aggregators -X brokers=localhost:9092
```

The group rebalances when a worker joins or leaves. The group description shows which worker owns each partition and how far its committed offset is behind the producer. With the default partition count, up to 12 workers can consume concurrently. The Compose deployment runs a single broker and a single Redis instance.

Set these variables in an optional `.env` file next to `compose.yaml` to change the demo load or the web port.

| Variable | Default | Description |
| --- | ---: | --- |
| `EVENT_RATE` | `24` | Target readings per second |
| `SENSOR_COUNT` | `120` | Number of simulated devices, minimum 4 |
| `WEB_PORT` | `8080` | Port on the local host |

For example, set `EVENT_RATE=240` and run `docker compose up -d --scale worker=3` to compare lag under a higher input rate.

## HTTP endpoints

| Endpoint | Returns |
| --- | --- |
| `/` | Live web dashboard |
| `/api/dashboard?minutes=5` | Stream totals, per-zone summaries, time series, and recent alerts. `minutes` accepts `1`, `5`, or `15`. |
| `/health` | Web service and Redis connectivity |
