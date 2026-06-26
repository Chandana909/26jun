# Deloitte — MSME Valuation Platform

A conversational valuation agent for Indian SME/MSME companies. It interviews a
founder in natural language, optionally ingests the company's own website,
discovers real listed peer companies through deterministic yfinance sector/industry
expansion, computes a valuation range using pure Python math, runs ten forensic
integrity checks, and produces a structured, narrated valuation report (markdown
in-app, plus a downloadable PDF).

The hard constraint the whole codebase is built around: **the LLM never performs
valuation math, peer ranking, or scoring.** It is used only for conversation,
structured field extraction, anchor-company name suggestion, and narrating
numbers that have already been computed deterministically. Every multiple,
discount, and ranking lives in plain Python in `app/services/`.

## 1. What this actually is, in one paragraph

A founder opens the chat, answers a handful of questions about their company
(name, sector, revenue, EBITDA, debt, city — plus whatever else they volunteer).
Once the required fields are in, the backend fetches whatever external data it
can (GST verification, MCA/Tofler identity lookup, the company's own website via
Selenium, InstaFinancials if a key is configured), asks the LLM to suggest a
shortlist of comparable listed companies, expands that into a real candidate
universe via yfinance sector/industry data, scores every candidate
deterministically against the founder's profile, picks the best peers, computes
an EV/EBITDA or EV/Revenue valuation range with a private-company illiquidity
discount, runs forensic checks for things like GST/revenue mismatches or
struck-off entities, and has the LLM write up the whole thing as a report. None
of the steps after "suggest some company names" involve the LLM touching a
number.

## 2. Design principles

- **The LLM never does arithmetic.** Groq (Llama 3.3 70B via the Groq API)
  handles conversation, field extraction, anchor-company suggestion, and report
  narration only. All valuation math, peer scoring, and ranking is deterministic
  Python (`app/services/valuation.py`, `app/services/peer_discovery.py`).
- **No hardcoded financial data.** Every multiple, ratio, and peer is fetched
  live at runtime from yfinance, InstaFinancials (optional), Tofler, or the GST
  API — never baked into the code.
- **Selenium is the only scraping mechanism.** No `requests`-based scraping is
  permitted anywhere in this codebase (see `app/services/selenium_scraper.py`).
  The LLM has no built-in browsing/tool-use of its own — Groq's chat completions
  API is pure text in/text out, so scraping is handled entirely outside the LLM
  and fed back in as plain text context.
- **Every external call is fail-soft.** InstaFinancials, Tofler, GST, and the
  Selenium scraper all return `None` / `[]` on failure rather than raising.
  Failures accumulate in `state["error_log"]` and the graph never crashes —
  this is what lets the demo run end-to-end even with zero optional API keys
  configured.
- **Session state only — no permanent database.** Financial data lives in
  Redis with a 6-hour TTL (or in-process memory if Redis isn't running — see
  §6) and is never written anywhere else.

## 3. Project structure

```
auditiq/
├── run.py                  # one-command launcher — see §5
├── requirements.txt
├── .env.example
├── backend/
│   ├── .env                # real secrets, not committed
│   └── app/
│       ├── main.py         # FastAPI app, CORS, lifespan, static frontend mount
│       ├── config.py       # the ONLY place that reads environment variables
│       ├── models.py       # every Pydantic model in the codebase
│       ├── session_store.py# Redis-backed session state, in-memory fallback
│       ├── agents/         # LangGraph state, graph wiring, node functions, LLM client, prompts
│       ├── services/       # valuation math, peer discovery, forensic flags, external API clients
│       └── routes/         # FastAPI routers: session.py, chat.py
│   └── tests/               # pytest unit tests for the deterministic services
└── frontend/
    ├── dist/                # what actually gets served — plain HTML/JS, no build step
    └── src/                 # React + TypeScript + Tailwind + Vite source (optional `npm run dev`)
```

See `PROJECT_CONTEXT.md` for a full module-by-module breakdown, the LangGraph
node graph, and every design decision behind the above.

## 4. Running locally

The fastest path is the one-command launcher — it does everything for you:

```
python run.py
```

This creates a `.venv`, installs `requirements.txt` into it, copies
`.env.example` to `backend/.env` on first run if it's missing, and starts the
FastAPI app with uvicorn. Then open **http://localhost:8001** in your browser
(not `http://0.0.0.0:8001` — that address is just what uvicorn prints to show
it's listening on every interface; it isn't something a browser can open).

To run it manually instead:

```
cd backend
pip install -r ../requirements.txt
cp ../.env.example .env   # then fill in GROQ_API_KEY
uvicorn app.main:app --reload --port 8001
```

### Required vs optional configuration

Only one value is required for the app to start and run a full demo end to end:

| Variable | Required? | What happens if it's blank |
|---|---|---|
| `GROQ_API_KEY` | **Yes** | The app can't make any LLM call at all — get a free key at console.groq.com |
| `INSTAFINANCIALS_API_KEY` | No | Every code path using it fails soft (`None`/`[]`); financials just come from what the founder reports in the interview instead of a third-party cross-check |
| `REDIS_URL` | No | Sessions fall back to in-process memory automatically — fine for a single-process local demo, but state won't survive a restart |
| `PORT` | No | Defaults to `8001` |

## 5. `run.py` — what it does and known quirks

`run.py` is the single entry point: venv creation, dependency install (with an
automatic `--trusted-host` retry if pip hits an SSL verification error — common
on Windows machines behind a corporate proxy or antivirus HTTPS inspection),
`.env` bootstrapping, and starting uvicorn.

Two things that look like bugs but aren't:

- **`ERR_ADDRESS_INVALID` on `http://0.0.0.0:8001`** — open `localhost:8001`
  instead. `0.0.0.0` is a bind address, not something a browser can connect to.
- **`[Errno 10048] only one usage of each socket address...`** — port 8001 is
  already in use, almost always by another `run.py` still running in a
  different terminal window. Close it, or run `netstat -ano | findstr :8001`
  then `taskkill /PID <pid> /F`, or set `PORT=8002` before re-running.

## 6. Resilience without optional infrastructure

This app is designed to demo cleanly with nothing but a Groq key:

- No Redis running → sessions persist in-process memory instead (lost on
  restart, fine for one demo session).
- No `INSTAFINANCIALS_API_KEY` → valuation runs entirely off founder-reported
  profile data and live yfinance peer data; forensic flags that depend on
  InstaFinancials report `triggered=False` with an explanatory detail instead
  of failing.
- No Chrome/Selenium available in the environment → website scraping returns
  `None`, the rest of the pipeline proceeds unaffected.

## 7. Tests

```
cd backend
pytest -q
```

Covers the valuation engine, peer discovery scoring, forensic flags, and the
Selenium scraper's fail-soft behavior on garbage URLs. No tests hit a live
external API or the live Groq API — those are mocked or skipped.

## 8. API

- `POST /api/session` — create a new valuation session, returns `session_id`.
- `POST /api/chat` — send a message, advance the interview/valuation graph by
  one turn. Returns the assistant's reply, current stage, and (once
  `stage == "done"`) the full `ValuationReport`.
- `GET /api/report/{session_id}` — fetch the finished report (generates a PDF
  on first request).
- `GET /api/report/{session_id}/pdf` — download the generated PDF.
- `GET /api/health` — liveness check.

## 9. The ten forensic integrity flags

Every flag is always evaluated and always returned (`triggered: true/false`),
so the report carries a complete audit trail of what was checked — not just
what fired.

| ID | Name | What it checks |
|---|---|---|
| F-01 | Revenue–GST Mismatch | Declared revenue vs. revenue implied by GST filings |
| F-02 | Inactive GST Filer | GSTIN registered but not actively filing |
| F-03 | Struck-Off or Dissolved Entity | MCA/Tofler legal status |
| F-04 | EBITDA Margin Outlier | Margin far outside the sector's typical range |
| F-05 | Debt Understatement | Declared debt vs. third-party debt signals |
| F-06 | Director Red Flag | Director associated with other flagged entities |
| F-07 | Revenue Concentration Risk | Customer/competitor concentration signals |
| F-08 | Age–Revenue Mismatch | Incorporation year vs. declared revenue scale |
| F-09 | Website–Sector Mismatch | LLM check: does the website plausibly match the declared sector |
| F-10 | No Web Presence | No discoverable company website at all |

## 10. What's intentionally out of scope for this build

- No authentication/multi-tenant user accounts.
- No persistent database — sessions are ephemeral by design (TTL-based).
- No production CORS lockdown (`allow_origins=["*"]` — tighten before any real
  deployment).
- Frontend has no build pipeline in the served path — `frontend/dist/app.jsx`
  is loaded directly via Babel-in-browser from a CDN, so editing it takes
  effect immediately with no `npm run build` step. `frontend/src/` is the
  parallel Vite/TypeScript source tree for anyone who wants a "real" build
  later; it is not currently wired into what `run.py` serves.

## 11. Full architecture reference

`PROJECT_CONTEXT.md` in this same folder is written to give any LLM (or any
human seeing this codebase for the first time) complete context in one read:
every module's responsibility, the exact LangGraph node graph and state shape,
data flow end to end, and a list of known environmental quirks worth knowing
about before touching anything.
