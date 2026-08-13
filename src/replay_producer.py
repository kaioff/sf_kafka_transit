"""
Replay producer — deterministic, offline alternative to live_producer.py.

Reads a saved 511.org response (data/sample_response.json) and produces
those events to the same Kafka topic as the live producer on a loop.
This gives graders a way to run the full pipeline end-to-end without a
working internet connection or a live 511.org API key.

Usage:
    python3 replay_producer.py                # loop forever, mimicking live polling
    python3 replay_producer.py --once         # produce a single batch and exit
"""

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path

from confluent_kafka import Producer
from dotenv import load_dotenv

# Load env variables before importing local modules that might rely on them
load_dotenv()

from models import VehicleEvent
from parser import parse_response

# Configure Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Configuration via environment variables with fallbacks
BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
TOPIC = os.getenv("KAFKA_TOPIC", "transit.arrivals")
SAMPLE_PATH = (
        Path(__file__).resolve().parent.parent / "data" / "sample_response.json"
)

# Mimic the live producer's cadence so downstream consumer behavior
# (cooldown windows, dashboard refresh) matches live polling.
REPLAY_INTERVAL_SECONDS = 45


def delivery_report(err, msg) -> None:
    """Kafka delivery callback."""
    if err is not None:
        logger.error(f"Delivery failed for record {msg.key()}: {err}")
    else:
        logger.debug(f"Delivered to {msg.topic()} [{msg.partition()}] @ offset {msg.offset()}")


def make_producer() -> Producer:
    """Create a Kafka producer connected to the local broker."""
    return Producer({"bootstrap.servers": BOOTSTRAP_SERVERS})


def load_sample_events() -> list[VehicleEvent]:
    """Load and parse the saved sample response into VehicleEvent objects."""
    try:
        with SAMPLE_PATH.open(encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        logger.error(f"Sample file not found: {SAMPLE_PATH}")
        sys.exit(1)
    except json.JSONDecodeError as exc:
        logger.error(f"Invalid JSON in {SAMPLE_PATH}: {exc}")
        sys.exit(1)

    return parse_response(raw)


def produce_batch(producer: Producer, events: list[VehicleEvent]) -> int:
    """Produce one batch of events and wait for all messages to be delivered."""
    for event in events:
        # Explicitly encode strings to bytes
        key = event.vehicle_ref.encode("utf-8")
        value = event.model_dump_json().encode("utf-8")

        producer.produce(
            TOPIC,
            key=key,
            value=value,
            callback=delivery_report,
        )

    # flush() processes all queued callbacks, making an explicit poll(0) in the loop unnecessary
    producer.flush()
    return len(events)


if __name__ == "__main__":
    arg_parser = argparse.ArgumentParser()
    arg_parser.add_argument(
        "--once",
        action="store_true",
        help="Produce one batch from the sample file and exit.",
    )
    args = arg_parser.parse_args()

    events = load_sample_events()
    logger.info(f"Loaded {len(events)} events from '{SAMPLE_PATH}'")

    producer = make_producer()

    if args.once:
        count = produce_batch(producer, events)
        logger.info(f"Produced {count} events to '{TOPIC}' (single batch, replay mode)")
    else:
        logger.info(
            f"Replaying {len(events)} events to '{TOPIC}' every "
            f"{REPLAY_INTERVAL_SECONDS}s..."
        )
        logger.info("Press Ctrl+C to stop")

        try:
            while True:
                start_time = time.monotonic()

                count = produce_batch(producer, events)
                logger.info(f"Produced {count} events to '{TOPIC}' (replay mode)")

                elapsed = time.monotonic() - start_time
                time.sleep(max(0.0, REPLAY_INTERVAL_SECONDS - elapsed))

        except KeyboardInterrupt:
            logger.info("Shutdown signal received. Exiting.")