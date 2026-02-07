# CLAUDE.md — Life Trajectory Simulator

> Auto-loaded by Claude Code. Kept concise to save tokens. See SPECS.md for full technical details.

## Vision

Probabilistic **life trajectory simulator** where the engine builds itself through natural conversation.
Not just financial: health, relationships, career, life events, patrimony.

**Core principles:**
- AI generates structured rules as it discovers user profiles
- Every simulation produces **sourced probability distributions** (never single values)
- Sources vary by domain (INSEE, actuarial studies, market data, user input)

## Project Status

- **Phase 1** (done): Financial Engine Core — WorldState, FinancialEngine, MonteCarloEngine, RuleLoader
- **Phase 2** (done): Entity Detection — Fuzzy matching (rapidfuzz) + Ollama + Regex hybrid
- **Phase 3** (next): Scenario Generation + Data sources
- **Phase 4** (planned): Full frontend
- **Phase 5** (planned): Neo4j + spaCy + Extended domains

## Codebase Structure

```
/
├── backend/
│   ├── main.py                    # FastAPI app, endpoints, CORS config
│   ├── engine/
│   │   ├── models.py              # Core data: WorldState, Envelope, Debt, LifePolicies, etc.
│   │   ├── financial.py           # Month-by-month financial simulation engine
│   │   └── probability.py         # Monte Carlo engine, UncertainValue, distributions
│   ├── detection/
│   │   ├── entities.py            # Entity detection: FuzzyMatcher + Regex + Ollama
│   │   ├── rule_generator.py      # YAML rule generation from detected entities
│   │   └── ollama_client.py       # Local LLM client (Ollama/Mistral Nemo)
│   ├── api/
│   │   └── onboarding.py          # Conversational onboarding flow, session management
│   └── rules/
│       ├── loader.py              # YAML rule parser (Condition, Effect, Rule classes)
│       ├── base/
│       │   ├── pea.yaml           # PEA tax rules (CGI Art. 157-5° bis)
│       │   └── income_tax.yaml    # French income tax brackets 2024
│       └── generated/             # User-specific generated rules (gitignored)
├── frontend/
│   ├── src/
│   │   ├── App.tsx                # Main app: two-panel layout (chat + dashboard)
│   │   ├── main.tsx               # React entry point
│   │   ├── index.css              # Global styles (Tailwind CSS)
│   │   └── components/
│   │       ├── Chat.tsx           # Reusable chat component
│   │       └── Dashboard.tsx      # Financial profile dashboard
│   ├── vite.config.ts             # Vite config, API proxy to :8000
│   └── package.json               # React 19, Vite 7, TypeScript 5.9, Tailwind 4
├── tests/
│   ├── test_engine.py             # WorldState, FinancialEngine, MonteCarloEngine tests
│   └── test_detection.py          # Entity detection + fuzzy matching tests
├── data/
│   └── fixtures/
│       └── test_profile_student.yaml  # Test fixture: student → CDI transition
├── pyproject.toml                 # Python 3.11+, FastAPI, NumPy, Anthropic SDK
├── SPECS.md                       # Detailed technical specifications
├── SESSION_SUMMARY.md             # Previous session context
└── USER_GUIDE.txt                 # Claude Code usage tips
```

## Tech Stack

| Layer | Technology | Notes |
|-------|------------|-------|
| Backend | Python 3.11+ / FastAPI | Decimal for financial precision |
| Frontend | React 19 / Vite 7 / TypeScript 5.9 | Tailwind CSS 4, dark theme |
| AI Detection | rapidfuzz + Ollama (Mistral Nemo) + Regex | 3-layer hybrid approach |
| Rules | YAML (data) + Python (logic) | Legal sources (CGI articles) |
| Probability | NumPy + Monte Carlo (1000 runs) | P10/P25/P50/P75/P90 output |
| Testing | pytest + pytest-asyncio | ~28 tests across 2 files |

## Running the Project

```bash
# Backend
cd backend && uvicorn main:app --reload    # Serves on :8000

# Frontend
cd frontend && npm install && npm run dev  # Serves on :5173, proxies /api to :8000

# Tests
pytest tests/ -v                           # Run from project root

# Ollama (optional, for AI-powered detection)
ollama pull mistral-nemo                   # Requires ~12GB VRAM
```

## API Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Health check with rules count |
| GET | `/rules` | List all loaded rules |
| POST | `/simulate/simple` | Run Monte Carlo simulation |
| POST | `/onboarding/start` | Start onboarding session |
| POST | `/onboarding/{id}/message` | Process user message |
| GET | `/onboarding/{id}/state` | Get session state |

## Key Data Flow

```
User input (French) → EntityDetector.detect()
  ├─ FuzzyMatcher (typo correction: PAE→PEA)
  ├─ OllamaEntityDetector (semantic understanding)
  └─ Regex patterns (amounts, dates, rates)
      ↓
DetectedEntity[] → RuleGenerator → YAML rules
      ↓
WorldState updated → FinancialEngine.advance_month() (loop)
      ↓
MonteCarloEngine.simulate_scenario() (1000x sampling)
      ↓
SimulationResult (percentiles, success_rate, risk_level)
```

## Key Domain Concepts

| Term | French | Meaning |
|------|--------|---------|
| PEA | Plan d'Epargne en Actions | Tax-advantaged stock account (5yr maturity) |
| AV | Assurance Vie | Life insurance investment (8yr maturity) |
| PER | Plan d'Epargne Retraite | Retirement savings plan |
| CTO | Compte-Titres Ordinaire | Regular brokerage (no tax advantage) |
| PFU | Prelevement Forfaitaire Unique | Flat tax 30% on capital gains |
| PS | Prelevements Sociaux | Social charges 17.2% |

## Development Guidelines

1. **English for code** — Variables, functions, comments, commits in English
2. **French for user-facing** — All detection, questions, and responses in French
3. **Decimal for money** — Never use float for financial calculations
4. **Immutable state** — WorldState.copy() before mutation; supports parallelization
5. **YAML for rules, Python for logic** — Rules are data, not code
6. **Evidence-based probabilities** — Always track source (INSEE, AI estimation, user input)
7. **Simple first** — Evaluate alternatives before adding complexity; document trade-offs
8. **Tests before pushing** — Run `pytest tests/ -v` to verify (~28 tests)

## Architecture Decisions

| Date | Decision | Rationale |
|------|----------|-----------|
| 2025-01-24 | Hybrid detection (Fuzzy+Ollama+Regex) | Speed/intelligence tradeoff |
| 2025-01-24 | YAML + Python hybrid rules | YAML=declarative data, Python=complex logic |
| 2025-01-24 | Evidence-based probabilities | Avoid invented distributions |
| 2025-01-24 | Expanded vision (life, not just finance) | Full trajectory simulator |
| 2025-01-24 | Mistral Nemo for local LLM | Fits RTX 3060 (12GB VRAM) |
| 2025-01-24 | Monte Carlo 1000x default | Balance accuracy vs performance |

## Important Patterns

- **WorldState** is the central data structure — complete financial snapshot at time T
- **FinancialEngine.advance_month()** is deterministic (no randomness); Monte Carlo adds uncertainty
- **EntityDetector** returns `DetectedEntity[]` with `missing_fields` and generates French questions
- **RuleLoader** loads from `rules/base/` (static) and `rules/generated/` (per-user)
- **OnboardingManager** manages conversational sessions: detect entities → generate rules → update state → ask follow-up questions
- Tests use `sys.path.insert(0, backend/)` — run pytest from project root

---
*SPECS.md for detailed technical specs | SESSION_SUMMARY.md for previous session context*
