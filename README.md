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
---

## ⚙️ Configuration Guide

All search criteria, soft preferences, and QA thresholds live in `config/trip_config.example.json` (copy to `config/trip_config.json` for personal runs):

* **`search_criteria.legs`:** Defines the 4-leg outer-origin sequence (`Outer Hub A -> Home Stopover -> Long-Haul Destination B -> Home Stopover -> Outer Hub A/C`) along with date windows per leg.
* **`search_criteria.soft_preferences`:** Controls non-blocking preferences (`target_max_price`, `ideal_price`, `longhaul_stay_min_days`, `longhaul_stay_max_days`, `home_stopover_min_days`, `allow_outer_open_jaw`) that apply score penalties and `WARNING` flags instead of dropping viable itineraries.
* **`qa_hard_gates`:** Enforces hard data-integrity and physical-logic assertions (`require_all_four_legs`, `enforce_airport_continuity`, `enforce_chronological_order`, `hard_min_connection_minutes`, `min_valid_price`, `fail_on_missing_required_fields`). Violations trigger `FAIL` and set the score to `0`.
* **`qa_soft_warnings`:** Configures warning thresholds (`warn_connection_minutes`, `max_layover_hours`, `max_price_spike_ratio`) and the `fallback_top_n_if_zero_pass` count when no candidate achieves `PASS`.

---

## 🛡️ QA Validation Engine

Instead of filtering out everything that falls outside an ideal budget or stay window, `src/qa_validator.py` separates **Hard Gates** from **Soft Preferences**:

| Status | Score | Trigger Condition | Pipeline Behavior |
| :--- | :---: | :--- | :--- |
| **`PASS`** | `100` | Passes all hard gates and soft preference checks with no warnings. | Kept at top priority. |
| **`WARNING`** | `1–99` | Passes all hard gates, but triggers one or more soft preference or timing warnings (e.g., `WARN_ABOVE_TARGET_BUDGET`, `WARN_SHORT_LONGHAUL_STAY`, `WARN_TIGHT_CONNECTION`). | Retained in report with score penalties so viable options are not lost. |
| **`FAIL`** | `0` | Fails any hard gate (e.g., `ERR_INVALID_LEG_COUNT`, `ERR_BROKEN_LEG_CHAIN`, `ERR_INVALID_PRICE`, `ERR_INVERTED_TIMESTAMP`). | Flagged as invalid/corrupted candidate data. |

* **Zero-PASS Fallback:** When a batch returns zero `PASS` candidates, `format_report()` automatically surfaces the top `N` highest-scoring `WARNING` itineraries so you can inspect the closest realistic options and see which exact rule triggered.

---

## 📊 Sample Output

Running `src/qa_validator.py` against `data/mock_candidates.json` produces a Markdown summary table, Zero-PASS Fallback section (when applicable), and detailed per-candidate findings:

```markdown
# 4-Leg Flight QA Validation Report

- Total Candidates: 5
- PASS: 1 | WARNING: 2 | FAIL: 2

| Candidate ID | Status | Score | Price | Stay (d) | Route | Reason Codes |
| :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| CAND-001-PASS | PASS | 100 | 36,800 TWD | 10 | HND -> TPE -> LHR -> TPE -> HND | NONE |
| CAND-002-WARN-BUDGET | WARNING | 80 | 46,500 TWD | 9 | NRT -> TPE -> CDG -> TPE -> KIX | WARN_ABOVE_TARGET_BUDGET |
| CAND-003-WARN-SHORT-STAY | WARNING | 75 | 39,200 TWD | 4 | NRT -> TPE -> AMS -> TPE -> NRT | WARN_ABOVE_IDEAL_PRICE, WARN_SHORT_LONGHAUL_STAY |
| CAND-004-FAIL-BROKEN-CHAIN | FAIL | 0 | 34,500 TWD | 10 | HND -> TPE -> FRA -> TPE -> HND | ERR_BROKEN_LEG_CHAIN |
| CAND-005-FAIL-DIRTY-PRICE | FAIL | 0 | 0 TWD | - | HND -> TPE -> LHR -> TPE | ERR_INVALID_LEG_COUNT, ERR_INVALID_PRICE |
