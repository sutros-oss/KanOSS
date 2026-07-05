# Kanos Pricing API (Python)

AI-powered product pricing analysis service. Python/FastAPI port of the original Express/TypeScript service.

Base URL: `http://localhost:4000`

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in your keys
```

## Run

```bash
uvicorn app.main:app --reload --port 4000   # dev, hot reload
uvicorn app.main:app --port 4000            # start
```

## Architecture

- `app/main.py` — FastAPI bootstrap
- `app/models.py` — Pydantic models (`Analysis`, `InsertAnalysis`, `CompetitorData`, `DemandSignal`, `PriceSimulationPoint`, `CustomerPersona`, `LocalCompetitor`)
- `app/storage.py` — `JSONStorage`: CRUD over `data/analyses.json` (replaces Postgres/Drizzle), guarded by an `asyncio.Lock`
- `app/routes.py` — HTTP handlers + `run_analysis()` orchestrator + `extract_internal_data()` for uploaded files
- `app/ai/clients.py` — two OpenAI clients: `replic_ai` (vision extraction, `gpt-5.2`) and `minimax_ai` (OpenRouter, `minimax/minimax-m2.5`, all text analysis)
- `app/ai/research.py` — `deep_research()` for market research; `fetch_product_page()` for URL scraping with SSRF protection

## API endpoints

- `GET /api/analyses` — list all
- `GET /api/analyses/{id}` — get one
- `POST /api/analyses` — create + run (synchronous, returns full result; `multipart/form-data` with `productInput`, `businessType`, `businessLocation`, `currentPrice`, `isNewProduct`, and optional `files` — up to 10, 50MB each)
- `DELETE /api/analyses/{id}` — delete
- `POST /api/analyses/{id}/retry` — re-run a failed analysis

Analysis `status` progression: `pending` → `analyzing` → `extracting_data` → `researching_market` → `researching_local` → `analyzing_market` → `completed` | `failed`

See the original JS repo's README for full request/response JSON examples — the schema is unchanged.

## Environment Variables

Required in `.env`:
```
AI_INTEGRATIONS_OPENAI_API_KEY=        # API key for replicAI (vision/image extraction)
AI_INTEGRATIONS_OPENAI_BASE_URL=       # Base URL for replicAI proxy
MINIMAX_KEY=                           # OpenRouter API key for minimax
PORT=4000                              # Optional, defaults to 4000
```

No `DATABASE_URL` — data is stored in `data/analyses.json`.
