import json
import logging
import os
import time
from typing import List

import requests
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

# Configuration
BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
TOPIC = os.getenv("KAFKA_TOPIC", "transit.arrivals")
API_KEY = os.getenv("API_511_KEY")
AGENCY = "SF"
API_URL = "http://api.511.org/transit/VehicleMonitoring"

# 511.org's free tier is rate-limited (60 req/hour by default)
POLL_INTERVAL_SECONDS = 45

if not API_KEY:
    raise RuntimeError("Set API_511_KEY in .env or environment variables.")


def delivery_report(err, msg):
    if err is not None:
        logger.error(f"Delivery failed for record {msg.key()}: {err}")
    else:
        logger.debug(f"Delivered to {msg.topic()} [{msg.partition()}] @ offset {msg.offset()}")


def make_producer() -> Producer:
    return Producer({"bootstrap.servers": BOOTSTRAP_SERVERS})


def fetch_vehicle_monitoring() -> dict:
    params = {
        "api_key": API_KEY,
        "agency": AGENCY,
        "format": "json",
    }
    resp = requests.get(API_URL, params=params, timeout=15)
    resp.raise_for_status()

    # 511.org serves JSON with a UTF-8 BOM
    text = resp.content.decode("utf-8-sig")
    return json.loads(text)


def produce_event(producer: Producer, event: VehicleEvent):
    # Explicitly encode strings to bytes
    key = event.vehicle_ref.encode("utf-8")
    value = event.model_dump_json().encode("utf-8")

    producer.produce(TOPIC, key=key, value=value, callback=delivery_report)


def run_once(producer: Producer) -> int:
    raw = fetch_vehicle_monitoring()
    events = parse_response(raw)

    for event in events:
        produce_event(producer, event)

    # flush() processes all queued callbacks, making an explicit poll(0) in the loop unnecessary
    producer.flush()
    return len(events)


if __name__ == "__main__":
    producer = make_producer()

    logger.info(f"Polling {API_URL} every {POLL_INTERVAL_SECONDS}s...")
    logger.info(f"Producing to Kafka topic '{TOPIC}' at {BOOTSTRAP_SERVERS}")
    logger.info("Press Ctrl+C to stop")

    try:
        while True:
            start_time = time.monotonic()

            try:
                count = run_once(producer)
                logger.info(f"Produced {count} events to '{TOPIC}'")
            except requests.RequestException as e:
                logger.error(f"Network/Fetch failed: {e}")
            except Exception as e:
                # Use exc_info=True to capture the stack trace for unexpected parsing/Kafka errors
                logger.error(f"Error processing response: {e}", exc_info=True)

            elapsed = time.monotonic() - start_time
            time.sleep(max(0.0, POLL_INTERVAL_SECONDS - elapsed))

    except KeyboardInterrupt:
        logger.info("Shutdown signal received. Exiting.")