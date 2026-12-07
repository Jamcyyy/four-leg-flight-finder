# Four-Leg Flight Finder & QA Validator ✈️🔍

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![QA Driven](https://img.shields.io/badge/Architecture-QA%20Driven-success.svg)](#qa-validation-engine)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A configuration-driven multi-city (**4-leg / outer-origin**) flight search aggregator paired with an automated **Quality Assurance (QA) Validation Engine**. 

Instead of blindly trusting raw flight search outputs, this project enforces domain-specific itinerary rules, chronological checks, and data-integrity assertions—classifying every candidate itinerary into `PASS`, `WARNING`, or `FAIL` with standardized reason codes.

---

## 🎯 Why This Project? (The QA Perspective)

Searching for complex outer-origin 4-leg itineraries (e.g., Outer Hub A → Home (Stopover) → Long-Haul Destination B → Home (Stopover) → Outer Hub A/C) often suffers from:
1. **Combinatorial Explosion & Broken Chains:** Mismatched arrival and subsequent departure airports.
2. **Chronological & Layover Traps:** Inverted timestamps, impossibly tight Minimum Connection Times (MCT), or unintended multi-day layovers.
3. **Dirty API / Scraper Data:** Missing price fields, currency mismatches, or extreme outlier fares.

**Solution:** Treat flight aggregation as a **data pipeline with a dedicated QA Gate**. Every candidate itinerary is validated against declarative rules in `trip_config.json` before being surfaced in comparison reports.

---

## 🏗️ Project Architecture

```text
four-leg-flight-finder/
├── config/
│   └── trip_config.example.json   # Declarative search criteria & QA rule thresholds
├── data/
│   └── mock_candidates.json       # Sample payloads (PASS / WARNING / FAIL cases) for offline testing
├── src/
│   ├── search_engine.py           # Fetches and normalizes 4-leg flight candidates into standard schema
│   ├── qa_validator.py            # Core QA Engine: continuity, timing, budget & anomaly assertions
│   └── reporter.py                # Generates Markdown, CSV, and QA summary diagnostics
├── tests/
│   └── test_qa_validator.py       # Automated unit & regression tests covering edge cases
└── README.md
```
