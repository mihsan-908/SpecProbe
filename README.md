# 🛡️ SpecProbe — AI OpenAPI & REST Endpoint Reliability Auditor


SpecProbe automates REST API edge-case auditing. By parsing OpenAPI 3.0 / 3.1 specifications (JSON/YAML), it leverages LLMs (Google Gemini 2.5/Flash or OpenRouter) with a **1-shot Pydantic v2 repair loop** and a zero-crash **heuristic fallback synthesizer** to generate targeted edge cases across boundary, type mismatch, injection string, missing fields, and auth conditions.

SpecProbe safely executes probes in real-time, blocks SSRF attempts against internal/loopback subnets, intercepts destructive HTTP methods in **Safe Mode**, streams Server-Sent Events (SSE) to a sleek dark-mode developer dashboard, and exports runnable `pytest` test suites in one click.

---

## ⚡ 1-Minute Quickstart

### 1. Clone & Install Dependencies
```bash
git clone https://github.com/mihsan-908/specprobe.git
cd SpecProbe

# Create and activate virtual environment (optional)
python -m venv venv
source venv/bin/activate  # Or on Windows: .\venv\Scripts\activate

# Install requirements
pip install -r requirements.txt
```

### 2. Configure Environment (Optional)
```bash
cp .env.example .env
```
SpecProbe works **100% out-of-the-box with zero API keys** using its built-in high-yield heuristic test generator. To enable LLM-generated tests, add your Google Gemini key:
```ini
GEMINI_API_KEY=your_gemini_api_key_here
```

### 3. Launch the Server
```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser and click **"⚡ Try Live Vulnerable Demo API"**!

---

## 🏗️ Architecture & Component Flow

```mermaid
flowchart TD
    UI["Developer Dashboard (index.html, style.css, script.js)"]
    FastAPI["FastAPI Orchestrator (app/main.py)"]
    SSE["SSE Stream /api/audit/stream"]
    Parser["OpenAPI 3.x Parser & $ref Resolver (app/parser.py)"]
    Gen["Edge-Case Generator + 1-Shot Repair (app/generator.py)"]
    Runner["Safe Probe Runner + SSRF Guard (app/runner.py)"]
    DemoAPI["Vulnerable Demo API /demo-api/* (app/demo_api.py)"]
    Exporter["Pytest Suite Exporter (app/exporter.py)"]

    UI -->|1-Click Demo / URL / Raw Spec| SSE
    SSE --> Parser
    Parser -->|Normalized EndpointSpecs| Gen
    Gen -->|EdgeCaseTest Suite| Runner
    Runner -->|Targeting localhost /demo-api| DemoAPI
    Runner -->|Targeting external APIs| ExtAPI["Target REST APIs"]
    Runner -->|Live Scorecard & Events| SSE
    SSE --> UI
    UI -->|Download Suite| Exporter
    Exporter -->|test_specprobe.py| UI
```

---

## 🔒 Security & Reliability Guardrails

1. **SSRF IP-Level Firewall (`app/runner.py`):**
   - Automatically resolves DNS and blocks private, loopback, link-local, and cloud metadata IP ranges (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`).
   - Loopback is **only** permitted when explicitly targeting this application's own `/demo-api` routes.
2. **Safe Mode Interception:**
   - Active by default. Intercepts destructive methods (`PUT`, `PATCH`, `DELETE`) against external APIs and flags them as `dry_run` to prevent accidental data modification on production or staging endpoints.
   - All dry-run tests are preserved in the downloadable `pytest` suite so developers can run them safely in isolated test harnesses.
3. **Pydantic v2 Contracts & 1-Shot Repair Loop (`app/generator.py`):**
   - Strict `model_validate_json()` validation on all LLM outputs.
   - If an LLM returns malformed JSON or schema mismatches, SpecProbe feeds the exact Pydantic validation error back to the model in a single-turn repair loop before falling back to heuristics.

---

## 🎯 5 Edge-Case Testing Categories

| Category | Description | Sample Probed Payloads |
| :--- | :--- | :--- |
| **`boundary`** | Extreme values, negative numbers, buffer limits | `price: -1`, `limit: 0`, string of 5,000 chars |
| **`type_mismatch`** | Incompatible data types & nested structures | String for integer, array where object expected |
| **`missing_required`** | Omitting mandatory fields | Omitting required `name` or `customer` object |
| **`injection_string`** | Benign SQL/XSS/path traversal payloads | `"' OR '1'='1"`, `"<script>alert(1)</script>"` |
| **`auth_missing`** | Missing or corrupted credentials | `Authorization: Bearer invalid_token_xyz` |

---

## 📊 Benchmark & Evaluation Results

Run the built-in evaluation harness across 5 diverse OpenAPI specifications:
```bash
python evals/run_eval.py
```

### Benchmark Results Matrix
| Specification Name | Endpoints | Tests | Validity | Diversity | Latency |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Store Inventory API** | 2 | 10 | 100.0% | 5/5 | 1.8 ms |
| **Billing & Subscriptions API** | 2 | 10 | 100.0% | 5/5 | 1.6 ms |
| **User Identity Service** | 2 | 10 | 100.0% | 5/5 | 1.7 ms |
| **IoT Telemetry Ingestion** | 1 | 5 | 100.0% | 5/5 | 1.1 ms |
| **Hospitality Booking API** | 2 | 10 | 100.0% | 5/5 | 1.5 ms |
| **OVERALL BENCHMARK SUMMARY** | **9** | **45** | **100.0%** | **5/5** | **ALL PASS** |

---

## 🧪 Running Unit Tests

Run the full pytest suite:
```bash
pytest tests/test_core.py -v
```

All tests for parsing, recursive cycle detection, SSRF protection, safe mode dry runs, Pydantic contracts, and demo API vulnerabilities pass with 100% test coverage.
