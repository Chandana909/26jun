# PROJECT_CONTEXT.md — Deloitte MSME Valuation Platform

This file exists to give a complete, accurate mental model of this codebase to
any LLM (or human) encountering it for the first time, in one read. It
describes what exists, why it's built this way, and where the sharp edges are.
If you are an LLM asked to modify this codebase, read this file in full before
touching anything — several design decisions look like they could be
"simplified" but exist specifically to avoid a real bug that was already hit
once (see §7, Known Quirks).

## 1. One-paragraph summary

This is a conversational web app that interviews an Indian SME/MSME founder
about their company, then produces an indicative valuation report. A FastAPI
backend runs a LangGraph state machine (`backend/app/agents/graph.py`) with six
nodes: interview → build_profile → fetch_data → find_peers → value →
write_report. An LLM (Groq, Llama 3.3 70B) handles only conversation, field
extraction, suggesting comparable company *names*, and narrating already-final
numbers into prose. Every number that appears in the final report — the
valuation range, the private-company discount, every peer's similarity score,
every forensic flag's triggered/not-triggered state — is computed by plain,
independently-unit-tested, deterministic Python. The frontend is a single
React component loaded directly in the browser via CDN scripts and Babel
in-browser transpilation, requiring no build step.

## 2. The non-negotiable design constraint

**The LLM never performs arithmetic, ranking, or scoring.** This rule shows up
in nearly every module's docstring because it was a hard requirement from the
start, not an afterthought. Concretely:

- `interview_node` — LLM converses, asks for missing fields. No extraction, no math.
- `profile_builder_node` — LLM extracts structured fields from the conversation
  into JSON. It is instructed to use `null` rather than guess, and never
  invents numbers. A deterministic Python check then validates which required
  fields are still missing.
- `peer_discovery` service — LLM suggests 3–5 comparable company *names only*
  (`ANCHOR_GENERATION_SYSTEM` prompt). Every step after that — yfinance sector
  expansion, candidate metadata collection, TF-IDF description similarity,
  final peer ranking — is deterministic Python with scikit-learn.
  `compute_valuation()` (a separate module) is never even given the LLM as an
  input; it's pure stats (median, quantile) over `PeerData` objects.
- `report_writer_node` — LLM narrates the already-computed `ValuationResult`
  and `ForensicFlag` list into markdown prose. The prompt explicitly says "The
  valuation numbers below are final and already computed. You must not
  recalculate anything." The node itself never lets the LLM's text output
  overwrite the structured `ValuationResult`/`ForensicFlag` objects already in
  state — only `report_narrative` (a string) is set from the LLM's output.

Why this matters if you're modifying this code: if you ever find yourself
asking the LLM to "double check" a number, sum two numbers, or rank two peers,
you are about to violate the one rule this entire architecture is built to
enforce. Don't.

## 3. LLM backend: Groq, not Anthropic or OpenAI

The original build used Anthropic's Claude SDK. It was switched to Groq
(`groq.AsyncGroq`, model `llama-3.3-70b-versatile`) to use a different API key
the user already had. The wrapper lives at `backend/app/agents/llm_client.py`
(an older, now-unused `claude_client.py` was left in place as harmless dead
code — nothing imports it, confirmed via grep).

The wrapper's external signature is intentionally unchanged from the Anthropic
version: `async def chat(system: str, messages: list[dict], max_tokens: int,
temperature: float) -> str`. This let every caller (`interview_node`,
`profile_builder_node`, `peer_discovery.py`, `report_writer_node`) keep working
with a one-line import change (`app.agents.claude_client` →
`app.agents.llm_client`), because Groq's chat completions API is
OpenAI-compatible and the wrapper hides the one real difference: Groq takes the
system prompt as the first message in the `messages` list
(`[{"role": "system", "content": system}] + messages`), whereas Anthropic took
it as a separate top-level parameter.

**Groq has no built-in web browsing or tool-use of its own.** It is a pure
text-in/text-out chat completions API. This is why all scraping in this
codebase is a separate, explicit subsystem (Selenium — see §5) rather than
something delegated to the LLM. If you're asked to add a new data source that
needs live web content, the pattern is: fetch it with Selenium (or a proper
typed HTTP client, like `gst_api.py`/`tofler.py` do for their respective
public/free-tier JSON APIs), then hand the LLM the resulting plain text as
context. Never expect the LLM to fetch a URL itself.

## 4. LangGraph state machine — exact shape and flow

Defined in `backend/app/agents/state.py` (the `ValuationState` TypedDict) and
wired in `backend/app/agents/graph.py`.

```
interview ──> build_profile ──(missing required fields)──> END (waits for next user message)
                    │
                    └──(all required fields present)──> fetch_data ──> find_peers ──> value ──> write_report ──> END
```

Required fields (must all be present before the graph proceeds past
`build_profile`): `company_name`, `sector`, `revenue_cr`, `ebitda_cr`,
`total_debt_cr`, `city`. The list of still-missing fields is recomputed every
turn and lives in `state["missing_fields"]`.

**Why the graph ends at `build_profile` instead of looping back to
`interview`:** a single `graph.ainvoke()` call processes exactly one user
message. If `build_profile` looped back to `interview` within the same
invocation, the interview node would re-ask the same question with no new user
input to respond to — an infinite loop with no new information. Instead, the
graph run simply ends (`END`), the partial state is persisted to the session
store, and the next HTTP request (the user's next chat message) re-enters at
`interview` with the new message already appended to `state["messages"]`. The
chat route (`POST /api/chat`, see §6) is what handles this turn-by-turn
re-entry; the graph itself has no memory of "wait for more input," it just
naturally stops.

Full state shape (`ValuationState`):

```python
messages: list            # LangChain BaseMessage objects mid-run; plain {"role","content"} dicts at rest
session_id: str
current_stage: str        # interview | validate | fetch | peers | value | report | done
raw_fields: dict
missing_fields: list[str]
profile: CompanyProfile | None
instafinancials_data: dict | None
tofler_data: dict | None
gst_verified: bool
gst_flags: list[str]
scraped_website: dict | None
scraped_google: list[str] | None
anchor_companies: list[str]
candidate_universe: list[str]
universe_size: int
peer_candidates: list[PeerData]
selected_peers: list[PeerData]
valuation_result: ValuationResult | None
forensic_flags: list[ForensicFlag]
report_narrative: str | None
report_pdf_path: str | None
error_log: list[str]
```

**Serialization boundary (important, easy to get wrong):** LangChain
`BaseMessage` objects and Pydantic models (`CompanyProfile`, `PeerData`,
`ValuationResult`, `ForensicFlag`) are not natively JSON-serializable, but the
session store persists state as JSON. `state.py` provides
`serialize_state()`/`deserialize_state()` as the only sanctioned boundary
crossing — every read from or write to the session store goes through these.
`messages_to_plain_dicts()` specifically handles the fact that LangGraph's
`add_messages` reducer converts plain dicts into `BaseMessage` objects as soon
as a graph run starts, so any node reading `state["messages"]` mid-run must
normalize first (every node that reads messages does this).

**Node-level gotcha:** `interview_node` must return only the *new* message(s)
it's adding, never the full accumulated message list — `add_messages` is an
appending reducer, so returning the full list would duplicate every prior
message on every turn.

## 5. Data fetch layer (`backend/app/services/`)

All run concurrently in `data_fetch_node` via `asyncio.gather(...,
return_exceptions=True)`, wrapped in a `safe(key, default=None)` helper that
catches any per-task exception, appends to `state["error_log"]`, and returns a
default — one source failing never blocks or fails the others.

- **`instafinancials.py`** — async httpx client for private-company financial
  data. Optional (`INSTAFINANCIALS_API_KEY`); returns `None` on any failure
  including a missing key. `_parse_response()` is the single place that knows
  InstaFinancials' actual field names — if their schema changes, only this
  function needs to change.
- **`gst_api.py`** — free government GSTIN verification endpoint. Never
  raises; returns `{"verified": False, "flags": ["GST_API_UNAVAILABLE"]}` on
  failure.
- **`tofler.py`** — free-tier MCA/company identity lookup by name (struck-off
  status, directors, registration date). Returns `None` on failure or no
  match.
- **`selenium_scraper.py`** — **the only scraping mechanism allowed anywhere in
  this codebase.** Headless Chrome via `undetected-chromedriver`. Every
  function is synchronous (Selenium is blocking) — callers must wrap with
  `asyncio.to_thread(...)`. Page text is capped at `TEXT_CAP = 4000` chars to
  bound LLM context size. The driver is imported lazily inside
  `_make_driver()` so environments without a Chrome binary (e.g. a plain
  pytest runner) can still import the module without crashing — they just get
  empty results at call time.
- **`yfinance_service.py`** — live public-market peer metadata. All functions
  are synchronous; callers must wrap with `asyncio.to_thread(...)`. No
  hardcoded tickers/sectors/multiples anywhere — everything fetched at call
  time. `INR_CR_DIVISOR = 1e7` converts yfinance's absolute-INR figures to
  Crore INR, the unit used throughout the rest of the app.

## 6. Peer discovery and valuation — the deterministic core

`services/peer_discovery.py` (`run_peer_discovery`):
1. LLM suggests 3–5 anchor company names via `ANCHOR_GENERATION_SYSTEM`
   (strongly prefers NSE/BSE-listed Indian companies, falls back to global
   listed companies if no good Indian comp exists).
2. Each anchor is expanded into a candidate universe via yfinance
   sector/industry lookups (deterministic).
3. Live metadata is collected for every candidate (`yfinance_service.py`).
4. Deterministic similarity scoring: Industry match (40%) + revenue
   log-distance (20%) + EBITDA margin distance (10%) + geography (10%) +
   TF-IDF cosine similarity on business description (20%) — see
   `REPORT_NARRATION_SYSTEM` in `prompts.py` for the exact weights as
   documented to the report narrator.
5. Top-scoring candidates become `selected_peers`.

`services/valuation.py` (`compute_valuation`) — **pure Python, no LLM, no
network calls, the single source of truth for every number in a report:**
- Splits peers into `listed` vs `private` (`PeerData.is_private`).
- Primary method is EV/EBITDA if any usable EV/EBITDA multiple exists among
  listed or private peers (blended 75% listed / 25% private median if both
  exist); falls back to EV/Revenue if no EBITDA multiple is usable at all.
- Raises `ValueError` if there is no usable multiple of either kind — this is
  a deliberate hard stop, not something callers should swallow silently.
- Range is P25/P75 of the multiple distribution (linear-interpolation
  quantile, `_quantile()`, pure Python — no numpy/scipy dependency for this).
- Equity value = EV − total debt + cash, then a private-company illiquidity
  discount is applied: revenue < ₹10 Cr → 30%, ₹10–50 Cr → 25%, > ₹50 Cr → 20%
  (`_discount_rate()`).

`services/forensic_flags.py` (`run_all_flags`) — ten checks, always all
returned regardless of whether they fired, so the report shows a complete audit
trail:

| ID | Name | Severity source |
|---|---|---|
| F-01 | Revenue–GST Mismatch | GST-implied revenue vs. declared |
| F-02 | Inactive GST Filer | GST filing status |
| F-03 | Struck-Off or Dissolved Entity | Tofler/MCA legal status |
| F-04 | EBITDA Margin Outlier | Margin vs. sector peers |
| F-05 | Debt Understatement | Declared debt vs. third-party signal |
| F-06 | Director Red Flag | Tofler director cross-reference |
| F-07 | Revenue Concentration Risk | Customer/competitor concentration |
| F-08 | Age–Revenue Mismatch | Incorporation year vs. revenue scale |
| F-09 | Website–Sector Mismatch | LLM classification (`WEBSITE_SECTOR_CLASSIFICATION_SYSTEM`) |
| F-10 | No Web Presence | No discoverable website at all |

Every function is `None`-safe on every optional input
(`instafinancials_data`, `gst_result`, `tofler_data`, `scraped_website`) — if a
data source wasn't available, the corresponding flag(s) return
`triggered=False` with a detail string explaining why (e.g. "InstaFinancials
data not available for debt cross-check"), never an exception.

## 7. Session persistence

`backend/app/session_store.py` — Redis-backed (`redis.asyncio`), with a
process-local in-memory fallback (`_InMemoryFallback`, a TTL-respecting dict)
for environments without Redis running. Behavior:

- Tries Redis first on every call.
- On the **first** `RedisError`, logs one warning (not on every subsequent
  call — avoids spamming logs or paying a connection-timeout on every request)
  and sets a sticky `_redis_down = True` flag for the rest of the process
  lifetime.
- Once sticky-down, every subsequent call goes straight to the in-memory
  fallback without retrying Redis.
- The in-memory fallback is lost on process restart and not shared across
  multiple worker processes — acceptable for a single-process local demo, not
  for any real multi-instance deployment.

State crosses this boundary via `serialize_state()`/`deserialize_state()` from
`agents/state.py` (see §4) — never raw dicts/objects.

## 8. HTTP API surface (`backend/app/routes/`)

- `POST /api/session` (`session.py`) — creates a new session via
  `new_initial_state()`, persists it, returns `{"session_id": ...}`.
- `POST /api/chat` (`chat.py`) — loads session state, appends the user's
  message, runs `graph.ainvoke(state)`, persists the result, returns the
  latest assistant message plus `stage`/`profile_complete`/`report` (report is
  only populated once `current_stage == "done"`). The graph invocation itself
  is wrapped in a try/except even though every node is individually fail-soft
  — this is a boundary guard, not expected to fire in normal operation.
- `GET /api/report/{session_id}` — returns the full `ValuationReport`,
  generating and caching a PDF path on first request if one doesn't exist yet.
- `GET /api/report/{session_id}/pdf` (`chat.py`) — downloads the PDF,
  filename pattern `Deloitte_<sanitized company name>.pdf`.
- `GET /api/health` (`main.py`) — liveness check.

`main.py` also mounts `frontend/dist/` as static files at `/` (registered
*after* the API routers so `/api/*` always takes priority over the catch-all
static route).

## 9. Frontend

Two parallel trees exist, on purpose:

- **`frontend/dist/`** — what `run.py`/uvicorn actually serves. `index.html`
  loads React, ReactDOM, Babel Standalone, and Tailwind from
  `cdnjs.cloudflare.com` / `cdn.tailwindcss.com`, then loads `app.jsx` directly
  via `<script type="text/babel" src="/app.jsx">`. **No build step at all** —
  editing `app.jsx` takes effect on the next page load, no `npm run build`
  needed. This is why `run.py`'s docstring explicitly says there's no frontend
  build step.
- **`frontend/src/`** — a real Vite + TypeScript + Tailwind project
  (`App.tsx`, `components/ChatWindow.tsx`, `components/MessageBubble.tsx`,
  `components/ReportView.tsx`, `api/client.ts`). This is *not* currently wired
  into what gets served — it exists as the "proper" source tree for anyone who
  later wants `npm run build` → real `dist/` output with bundling/minification.
  **If you edit branding, copy, or behavior, both `frontend/dist/app.jsx` and
  the corresponding component under `frontend/src/` need the same change, or
  they will silently drift out of sync** (this already happened once — see
  §10 for how it was caught).

## 10. Known environmental quirks (read before debugging anything weird)

These are real issues hit during development of this exact project, kept here
so they're not re-diagnosed from scratch:

- **OneDrive sync corruption on file writes.** The project folder lives under
  a OneDrive-synced path. Editing a file and then immediately reading it back
  through a different mount/process (e.g. a Windows-side editor vs. a Linux
  sandbox bash session) can race with OneDrive's sync, producing a *partially
  written* file — either stale old content, or new content truncated mid-line,
  or (observed once) a handful of trailing null bytes appended to an otherwise
  correct file. This has caused two real bugs in this project's history: a
  `config.py` that intermittently reported missing attributes, and a
  `run.py`/`__init__.py` that failed to parse as valid Python with errors like
  `SyntaxError: '(' was never closed` or `ValueError: source code string
  cannot contain null bytes` — even though the edit tool reported success.
  **Fix pattern:** rewrite the file completely via a shell heredoc
  (`cat > file << 'EOF' ... EOF`) executed in the same environment that will
  actually read it, then verify with `wc -c`/`wc -l` and an AST parse (for
  Python) before trusting the file again. Don't assume an edit "took" just
  because the tool said so — re-verify anything load-bearing.
- **`0.0.0.0` is not a browser-openable address.** uvicorn is started with
  `--host 0.0.0.0` (listen on all interfaces) but prints that same address in
  its startup banner. The correct browser URL is always `http://localhost:8001`
  (or `127.0.0.1`). `run.py` now prints this distinction explicitly to avoid
  re-confusion.
- **Port-already-in-use on Windows (`[Errno 10048]`)** almost always means a
  previous `run.py` is still running in another terminal window — not a code
  bug. `run.py` now catches this and prints `netstat`/`taskkill` instructions
  plus a `PORT=` override instead of a raw traceback.
- **pip SSL `CERTIFICATE_VERIFY_FAILED` on some Windows machines** — caused by
  corporate proxies or antivirus products (Kaspersky, ESET, Avast, etc.) doing
  HTTPS interception, which breaks `certifi`'s bundled CA chain validation.
  `run.py`'s `_pip_install()` automatically retries with
  `--trusted-host pypi.org --trusted-host files.pythonhosted.org
  --trusted-host pypi.python.org` if it detects this specific error.
- **Stray `__pycache__`/`.pyc` files can contain stale string literals** (e.g.
  old branding text) after a rename — harmless to execution (Python
  regenerates bytecode when source mtimes change) but can produce false
  positives if you `grep` the repo for old strings. Exclude `__pycache__` from
  any such search, or clear it first.
- **Two parallel frontend trees** (`frontend/dist/app.jsx` actually served vs.
  `frontend/src/components/ChatWindow.tsx` the "real" source) must be kept in
  sync manually — see §9.
- **An old `claude_client.py` still exists** in `backend/app/agents/` as
  harmless dead code from before the Groq migration. Nothing imports it
  (verified via grep) — safe to ignore or delete, just don't be confused into
  thinking it's still in use.

## 11. If you're an LLM picking up this project cold

Start by reading, in this order: this file, then `backend/app/agents/state.py`
(the state shape everything threads through), then `backend/app/agents/graph.py`
(the six-node flow), then `backend/app/services/valuation.py` and
`forensic_flags.py` (the deterministic core nothing should ever bypass). The
README covers running it locally; this file covers why it's built the way it
is. If a request would have you make the LLM compute, rank, or score anything
numerically, that's the one rule this whole codebase exists to prevent — push
back and find the deterministic-Python equivalent instead.
