from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient, NewTopic

from .config import KAFKA_SERVERS, PARTITIONS, TOPIC


def main():
    admin = AdminClient({"bootstrap.servers": KAFKA_SERVERS})
    topic = NewTopic(
        TOPIC,
        num_partitions=PARTITIONS,
        replication_factor=1,
        config={"retention.ms": "86400000"},
    )
    try:
        admin.create_topics([topic], request_timeout=30)[TOPIC].result()
    except KafkaException as error:
        if error.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
            raise

    partitions = admin.list_topics(timeout=10).topics[TOPIC].partitions
    if len(partitions) != PARTITIONS:
        raise RuntimeError(f"Expected {PARTITIONS} partitions, found {len(partitions)}")
    print(f"{TOPIC} is ready with {len(partitions)} partitions", flush=True)


if __name__ == "__main__":
    main()
