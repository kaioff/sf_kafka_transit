# AI Usage Disclosure

This document outlines the use of AI tools during project development, distinguishing between automated assistance and independent technical decisions.

## Tools Utilized

- **Claude:** Development assistant for system design, debugging, code generation, and documentation.
- **Anthropic API:** Integrated application component used to generate data-grounded transit alert recommendations.

## Independent Contributions

- **System Design:** Defined project scope, conceptual framing, and selected the 511.org SF Muni data source. Architected the Kafka streaming pipeline with distinct live and replay ingestion paths.
- **Technical Logic:** Designed delay thresholds, deduplication/cooldown strategies, and staleness tracking mechanisms. Offloaded arithmetic from the LLM by computing next-stop timing directly in Python.
- **Data Engineering:** Profiled raw API responses to identify and handle data anomalies (e.g., missing `MonitoredCall` or null `ExpectedArrivalTime`).
- **Validation:** Executed end-to-end integration, testing, debugging, and pipeline verification across all execution modes.

## AI Assistance

- **Code Drafting:** Generated boilerplate and initial component drafts (producer, consumer, parser, schema, explainer, and dashboard) for subsequent manual review and refinement.
- **Debugging:** Assisted in diagnosing verification pipeline failures and identifying event-time staleness edge cases in replay mode.
- **Documentation:** Suggested project structure and drafted initial documentation for manual editing.