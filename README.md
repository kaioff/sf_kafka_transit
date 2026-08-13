# SF Transit Delay Monitor

A real-time streaming pipeline that monitors San Francisco Muni vehicle data, detects actionable delays, and surfaces alerts with AI-generated recommendations on a live dashboard.

Developed using the Confluent Kafka client stack.

## Features

1. **Data Ingestion:** Polls SF Muni's real-time vehicle feed (511.org Open Data).
2. **Validation:** Parses and validates vehicle position, schedule, and delay status.
3. **Streaming:** Produces validated events to a local Kafka topic.
4. **Stream Processing:** A consumer filters noise, applies delay thresholds, and generates alerts for delayed vehicles.
5. **AI Augmentation:** Generates contextual status updates or next-stop recommendations using Anthropic's API, strictly grounded in the payload data.
6. **Visualization:** Surfaces output to a live Streamlit dashboard with an interactive map and sortable data table.

## Architecture

![Architecture diagram](docs/architecture.png)

The pipeline ingests data from either the live 511.org API or a static replay file, validates it, and streams it to Kafka. A consumer handles delay detection and AI explanation generation, writing results to a JSONL file that the Streamlit dashboard reads.

*(See `DATA_SOURCE.md` for data limitations and `AI_USAGE.md` for AI design and guardrails.)*

## Prerequisites

- Python 3.11+
- Docker Desktop (must be running prior to pipeline execution)
- 511.org API key: https://511.org/open-data/token
- Anthropic API key: https://console.anthropic.com

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # Configure API keys here
docker compose up -d   # Starts local Kafka + Kafka UI (localhost:8080)
```

## Running the Pipeline

Every run needs three processes, each in its own terminal, from `src/`.

### Option A — Replay mode (no API key required for the transit feed)

Best for a quick review.

```bash
python3 replay_producer.py           # loops every 45s, or add --once for a single batch
python3 consumer.py --fresh --demo   # --demo bypasses cooldown for a continuous alert stream
streamlit run dashboard.py
```

### Option B — Live mode

Polls the real, current 511.org feed.

```bash
python3 live_producer.py
python3 consumer.py --fresh
streamlit run dashboard.py
```

## Running Tests

```bash
pytest evaluation/test_pipeline.py -v
```

## Notes

- Kafka runs locally via Docker — no cloud costs, no external cluster dependency. `docker ps` should show `kafka` and `kafka-ui` containers running before you start the pipeline.
- Alert threshold: vehicles delayed 5–30 minutes are alerted on. Delays under 5 minutes are treated as noise; delays over 30 minutes were observed to typically be stale/out-of-service data rather than genuine live delays (see `evaluation/eval_notes.md`).