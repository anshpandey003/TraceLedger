# TraceLedger

### Evidence-driven AI investigations. Transparent reasoning. Traceable conclusions.

<p align="center">
  <a href="https://trace-ledger-mocha.vercel.app">Live Application</a> ·
  <a href="https://traceledger-backend-gfyz.onrender.com/docs">API Documentation</a> ·
  <a href="https://github.com/anshpandey003/TraceLedger">GitHub Repository</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Status-Live%20%7C%20Actively%20Developed-brightgreen" />
  <img src="https://img.shields.io/badge/Frontend-Next.js-black" />
  <img src="https://img.shields.io/badge/Backend-FastAPI-009688" />
  <img src="https://img.shields.io/badge/AI-LangGraph%20%7C%20Gemini-blueviolet" />
  <img src="https://img.shields.io/badge/Database-PostgreSQL%20%7C%20pgvector-4169E1" />
  <img src="https://img.shields.io/badge/Deployment-Vercel%20%7C%20Render-black" />
</p>

---

## 1. Overview

**TraceLedger** is an AI-powered evidence verification and investigation platform designed to make information analysis more reliable, structured, and transparent.

The project explores an important question:

> How can we move beyond simply generating answers and build AI systems that investigate claims, evaluate evidence, identify contradictions, and produce traceable conclusions?

Traditional Retrieval-Augmented Generation (RAG) systems primarily focus on retrieving relevant information and generating responses. However, relevance alone does not establish reliability.

An investigation may involve:
- Multiple sources containing different accounts of the same event.
- Evidence published at different points in time.
- Conflicting claims and statements.
- Incomplete or unreliable source material.
- Information that was not available at the time of an earlier event.

TraceLedger explores these challenges through evidence-centric retrieval, temporal reasoning, contradiction handling, and structured AI orchestration.

Instead of treating an LLM-generated response as the final authority, the objective is to make the investigation process more transparent and its conclusions more traceable to the underlying evidence.

The application has reached its first public production deployment. Development, testing, and refinement are ongoing.

## 2. Live Application

| Component | URL |
|---|---|
| Web Application | [TraceLedger](https://trace-ledger-mocha.vercel.app) |
| Backend API | [FastAPI Backend](https://traceledger-backend-gfyz.onrender.com) |
| API Documentation | [Swagger UI](https://traceledger-backend-gfyz.onrender.com/docs) |
| Health Check | [Backend Health](https://traceledger-backend-gfyz.onrender.com/health) |
| Source Code | [GitHub Repository](https://github.com/anshpandey003/TraceLedger) |

**Production infrastructure**

- Frontend: Vercel
- Backend: Render
- Database: Supabase PostgreSQL
- Vector Search: pgvector
- Document Storage: Supabase Storage
- CI: GitHub Actions

> **Deployment note:** The backend currently runs on a Render free instance. It may spin down after inactivity, resulting in slower initial requests. The application is deployed and accessible, but production hardening and further end-to-end validation remain ongoing.

---

## 3. Core Capabilities

### 3.1 Evidence-Centric Investigation

TraceLedger is designed around structured investigations rather than isolated LLM prompts.

The investigation process brings together:
- Claim identification and investigation context.
- Evidence discovery and retrieval.
- Evidence assessment.
- AI-powered verification.
- Structured investigation analysis.
- Persistence of investigation data and evidence relationships.

### 3.2 Hybrid Evidence Retrieval

A single retrieval strategy may fail to capture all relevant evidence.

TraceLedger incorporates a hybrid retrieval approach combining:

**Semantic Retrieval**
- Embedding-based similarity search.
- PostgreSQL and pgvector infrastructure.
- Retrieval of conceptually related evidence.

**Lexical Retrieval**
- Keyword-oriented evidence discovery.
- Matching based on textual relevance.

**Reciprocal Rank Fusion (RRF)**

Combines ranked retrieval results to produce a unified evidence ranking.

This approach aims to balance semantic relevance with exact textual matches.

### 3.3 Temporal Reasoning

Information is not independent of time.

A source published today may describe an event that occurred years ago, but that does not mean the source was available during an earlier investigation.

TraceLedger incorporates temporal reasoning concepts to distinguish between:
- When an event occurred.
- When information was published or observed.
- When evidence became available.
- The reference time of an investigation.

Temporal filtering helps prevent information published after an investigation's reference time from being treated as contemporaneously available evidence.

### 3.4 Contradiction Handling

Different sources may provide conflicting accounts of the same claim.

TraceLedger explores contradiction handling as an important component of evidence verification.

The objective is to:
- Identify conflicting evidence.
- Preserve the relationships between claims and sources.
- Distinguish disagreement from insufficient evidence.
- Avoid treating conflicting statements as automatically resolved.
- Make uncertainty visible during investigation.

### 3.5 Evidence Quality Assessment

Evidence relevance and evidence reliability are different things.

TraceLedger incorporates evidence assessment across dimensions such as:

| Dimension | Description |
|---|---|
| Authority | Credibility and authority of the source |
| Freshness | Recency of the available information |
| Temporal Validity | Whether the evidence is valid for the investigation's reference time |
| Completeness | Availability of meaningful source information |

These dimensions provide a more structured way of evaluating retrieved material.

### 3.6 LLM-Powered Verification

Google Gemini is integrated into the AI-powered verification workflow.

The system uses structured application components and LangGraph orchestration to coordinate investigation tasks.

The broader objective is to separate:
- Evidence retrieval.
- Evidence assessment.
- Verification.
- Investigation analysis.
- Result persistence.

### 3.7 Traceability

Traceability is a central design principle.

The platform aims to maintain relationships between:
- Investigations.
- Claims.
- Retrieved evidence.
- Verification outputs.
- Analysis results.

The goal is to make it possible to inspect the evidence behind an investigative conclusion rather than relying on an unexplained generated answer.

---

## 4. System Architecture

TraceLedger follows a modular architecture separating the frontend, backend API, investigation orchestration, retrieval infrastructure, AI integrations, and persistence layer.

### 4.1 High-Level Architecture

```mermaid
flowchart TB
    USER["Investigator"]

    subgraph FRONTEND["Frontend — Vercel"]
        UI["Next.js Application"]
        CLIENT["API Integration Layer"]
    end

    subgraph BACKEND["Backend — Render"]
        API["FastAPI REST API"]
        AUTH["Authentication & Security"]
        ORCH["LangGraph Orchestration"]

        subgraph INVESTIGATION["Investigation Components"]
            CLAIMS["Claim Processing"]
            RETRIEVAL["Evidence Retrieval"]
            QUALITY["Evidence Quality Assessment"]
            VERIFY["AI Verification"]
            ANALYSIS["Investigation Analysis"]
        end
    end

    subgraph AI["AI Services"]
        GEMINI["Google Gemini"]
        EMBEDDINGS["Embedding Service"]
    end

    subgraph DATABASE["Supabase Infrastructure"]
        PG[("PostgreSQL")]
        VECTOR[("pgvector")]
        STORAGE[("Private Document Storage")]
    end

    USER --> UI
    UI --> CLIENT
    CLIENT <-->|HTTPS / REST| API

    API --> AUTH
    API --> ORCH

    ORCH --> CLAIMS
    ORCH --> RETRIEVAL
    ORCH --> QUALITY
    ORCH --> VERIFY
    ORCH --> ANALYSIS

    RETRIEVAL --> EMBEDDINGS
    EMBEDDINGS --> VECTOR
    RETRIEVAL --> PG

    VERIFY <--> GEMINI
    ANALYSIS <--> GEMINI

    API --> PG
    API --> STORAGE
    ORCH --> PG
```

### 4.2 Investigation Workflow

The following diagram illustrates the conceptual investigation pipeline.

```mermaid
flowchart TD
    A["Investigation Request"] --> B["Claim Processing"]
    B --> C["Investigation Context"]
    C --> D["LangGraph Orchestration"]

    D --> E["Evidence Retrieval"]

    E --> F["Semantic Retrieval"]
    E --> G["Lexical Retrieval"]

    F --> H["Reciprocal Rank Fusion"]
    G --> H

    H --> I["Temporal Filtering"]
    I --> J["Evidence Quality Assessment"]

    J --> K["AI-Powered Verification"]
    K --> L["Contradiction Analysis"]

    L --> M["Structured Investigation Analysis"]
    M --> N["Persist Investigation Results"]

    N --> O["Traceable Investigation Output"]
```

### 4.3 Production Deployment Architecture

```mermaid
flowchart LR
    USER["User Browser"]

    subgraph VERCEL["Vercel"]
        FRONTEND["Next.js Frontend"]
    end

    subgraph RENDER["Render"]
        BACKEND["FastAPI Backend"]
    end

    subgraph SUPABASE["Supabase"]
        DB[("PostgreSQL + pgvector")]
        DOCS[("Document Storage")]
    end

    GEMINI["Google Gemini API"]

    GITHUB["GitHub Repository"]
    CI["GitHub Actions"]

    USER --> FRONTEND
    FRONTEND -->|"HTTPS API Requests"| BACKEND

    BACKEND --> DB
    BACKEND --> DOCS
    BACKEND --> GEMINI

    GITHUB --> CI
    GITHUB -.->|"Connected Repository"| VERCEL
    GITHUB -.->|"Connected Repository"| RENDER
```

### 4.4 CI Validation Pipeline

GitHub Actions provides automated validation across the backend, frontend, and Docker build.

```mermaid
flowchart TD
    A["Git Push / Pull Request"] --> B["GitHub Actions"]

    B --> C["Backend Validation"]
    B --> D["Frontend Validation"]
    B --> E["Docker Validation"]

    C --> C1["PostgreSQL + pgvector"]
    C1 --> C2["pytest"]

    D --> D1["npm ci"]
    D1 --> D2["npm audit"]
    D2 --> D3["ESLint"]
    D3 --> D4["TypeScript"]
    D4 --> D5["Next.js Build"]

    E --> E1["Backend Docker Build"]

    C2 --> F["CI Result"]
    D5 --> F
    E1 --> F

    F --> G["Validation Complete"]
```

---

## 5. Technology Stack

| Layer | Technology |
|---|---|
| Frontend Framework | Next.js |
| Frontend Library | React |
| Frontend Language | TypeScript |
| Styling | Tailwind CSS |
| Backend Language | Python 3.12 |
| Backend Framework | FastAPI |
| AI Orchestration | LangGraph |
| LLM Integration | Google Gemini |
| AI Framework | LangChain |
| Retrieval | Hybrid Retrieval |
| Ranking | Reciprocal Rank Fusion |
| Database | PostgreSQL |
| Vector Database Extension | pgvector |
| ORM | SQLAlchemy |
| Database Migrations | Alembic |
| Validation | Pydantic |
| Document Storage | Supabase Storage |
| Testing | pytest |
| Frontend Quality Checks | ESLint, TypeScript |
| Containerization | Docker |
| CI | GitHub Actions |
| Frontend Deployment | Vercel |
| Backend Deployment | Render |
| Database Hosting | Supabase |

---

## 6. Repository Structure

```text
TraceLedger/
│
├── backend/
│   ├── app/
│   │   ├── agents/             # AI agents and orchestration
│   │   ├── api/                # FastAPI routes
│   │   ├── core/               # Configuration, security and utilities
│   │   ├── db/                 # Database configuration and sessions
│   │   ├── evaluation/         # Evaluation infrastructure
│   │   ├── models/             # Database models
│   │   ├── retrieval/          # Evidence retrieval components
│   │   ├── schemas/            # Pydantic schemas
│   │   └── services/           # Business logic and integrations
│   │
│   ├── alembic/                # Database migrations
│   ├── tests/                  # Automated backend tests
│   ├── Dockerfile              # Backend Docker image
│   └── pyproject.toml          # Python dependencies
│
├── frontend/
│   ├── app/                    # Next.js application
│   ├── components/             # UI components
│   ├── lib/                    # Frontend utilities and API integration
│   ├── package.json
│   └── package-lock.json
│
├── docs/                       # Project documentation
├── evaluation/                 # Evaluation resources
├── infrastructure/             # Infrastructure resources
│
├── .github/
│   └── workflows/
│       └── ci.yml              # GitHub Actions CI
│
├── alembic.ini
├── .gitignore
└── README.md
```

---

## 7. Getting Started

### Prerequisites

- Python 3.11+
- Node.js 20+
- npm
- PostgreSQL with pgvector
- Docker (recommended)
- Google Gemini API credentials

### 7.1 Clone the Repository

```bash
git clone https://github.com/anshpandey003/TraceLedger.git

cd TraceLedger
```

### 7.2 Backend Setup

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it on Linux / WSL:

```bash
source .venv/bin/activate
```

Install the backend package:

```bash
python -m pip install -e ./backend
```

### 7.3 Environment Configuration

Configure the backend using its environment settings.

Important configuration variables include:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection |
| `JWT_SECRET_KEY` | JWT signing secret |
| `GEMINI_API_KEY` | Google Gemini API access |
| `SUPABASE_URL` | Supabase project URL |
| `SUPABASE_SECRET_KEY` | Server-side Supabase credentials |
| `SUPABASE_BUCKET` | Document storage bucket |
| `DOCUMENT_STORAGE_BACKEND` | Document storage provider |
| `ENVIRONMENT` | Application environment |
| `CORS_ALLOWED_ORIGINS` | Permitted frontend origins |

Use the backend configuration module as the authoritative reference for defaults and optional settings.

**Security:** Never commit `.env` files, database credentials, JWT secrets, or API keys. Do not expose server-side Supabase credentials in the frontend.

### 7.4 Database Migrations

Apply database migrations:

```bash
alembic upgrade head
```

Ensure PostgreSQL and pgvector are available before running migrations.

### 7.5 Start the Backend

From the repository root:

```bash
python -m uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

Backend:

`http://127.0.0.1:8000`

Swagger documentation:

`http://127.0.0.1:8000/docs`

Health check:

`http://127.0.0.1:8000/health`

### 7.6 Frontend Setup

Open a second terminal:

```bash
cd frontend
npm install
```

Create `frontend/.env.local`:

```env
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

Start the development server:

```bash
npm run dev
```

Frontend:

`http://localhost:3000`

---

## 8. Testing and Quality Assurance

Automated testing is an important part of TraceLedger's development process.

### Backend Tests

Run the backend test suite:

```bash
PYTHONPATH=.:backend pytest backend/tests/ -q
```

The test suite covers application components including:

- Authentication and API workflows.
- Document ingestion.
- Evidence retrieval.
- Temporal filtering.
- Evidence-quality assessment.
- Investigation services.
- Database persistence.
- Supabase document storage.
- Transaction and concurrency behavior.
- Configuration and application security.

**Latest recorded full backend test result:**

```text
281 passed, 3 deselected
```

### Frontend Validation

From the `frontend` directory:

```bash
npm ci
npm audit
npm run lint
npx tsc --noEmit
npm run build
```

### Continuous Integration

The GitHub Actions pipeline validates:

- Backend tests against PostgreSQL and pgvector.
- Frontend dependency installation.
- npm security audit.
- ESLint.
- TypeScript.
- Next.js production build.
- Backend Docker image build.

The deployment milestone was reached with all configured CI checks passing.

---

## 9. Engineering Principles

TraceLedger is being developed around several principles.

**Evidence before conclusions**

Generated responses should be grounded in available evidence.

**Traceability**

Claims, evidence, and conclusions should have inspectable relationships.

**Temporal awareness**

Information should be evaluated in the context of when it was available.

**Source quality matters**

Relevance alone does not establish credibility or reliability.

**Uncertainty awareness**

Insufficient evidence should not automatically be interpreted as proof.

**Transparency**

An investigation should make its supporting evidence and reasoning inspectable.

**Reliability**

Testing, transaction management, concurrency safeguards, and validation are essential engineering concerns.

**Modularity**

Retrieval, verification, analysis, persistence, and API responsibilities should remain clearly separated.

---

## 10. Development Roadmap

TraceLedger has reached its first public deployment. The next phase focuses on improving the reliability and completeness of the application.

### Completed Milestones

- [x] Core backend architecture.
- [x] FastAPI application and API infrastructure.
- [x] Authentication foundations.
- [x] Document ingestion pipeline.
- [x] Supabase PostgreSQL integration.
- [x] Supabase document storage integration.
- [x] pgvector infrastructure.
- [x] Evidence retrieval components.
- [x] Hybrid retrieval and ranking.
- [x] Temporal reasoning components.
- [x] Contradiction-handling foundations.
- [x] LangGraph orchestration foundations.
- [x] Gemini integration.
- [x] Backend automated tests.
- [x] Frontend deployment.
- [x] Backend deployment.
- [x] GitHub Actions CI validation.
- [x] Production authentication smoke test.

### Ongoing and Planned Improvements

- [ ] Complete end-to-end production investigation testing.
- [ ] Improve frontend/backend integration.
- [ ] Expand contradiction analysis and handling.
- [ ] Strengthen evaluation datasets and quality measurements.
- [ ] Improve failure recovery and execution reliability.
- [ ] Further security hardening.
- [ ] Improve observability and operational monitoring.
- [ ] Optimize retrieval and investigation performance.
- [ ] Refine the overall user experience.

The distinction matters: a working deployment is an important milestone, but it does not mean every capability has completed production validation.

---

## 11. Security Considerations

Security remains an ongoing area of development.

Current engineering considerations include:

- Keeping API keys and database credentials server-side.
- Avoiding exposure of Supabase secret keys in frontend bundles.
- Restricting CORS to trusted origins.
- Using secure JWT signing secrets.
- Validating incoming requests.
- Managing database access and transactions.
- Keeping secrets out of source control.

TraceLedger is actively being refined and should not yet be considered a fully security-audited platform or used for sensitive investigative workloads without additional assessment.

---

## 12. Feedback and Contributions

TraceLedger is an evolving engineering project.

Suggestions, constructive criticism, bug reports, and technical discussions are welcome.

I'm particularly interested in feedback around:

- Evidence retrieval and ranking.
- Temporal reasoning.
- Contradiction detection.
- LLM orchestration.
- Investigation evaluation.
- Evidence traceability.
- Overall product experience.

If you explore the application or repository, feel free to share your thoughts or open an issue.

Different perspectives are always valuable.

---

## 13. License

No open-source license has been specified yet. Until a license is added, the project remains subject to applicable copyright law. Please do not assume that redistribution or reuse is permitted.

---

<p align="center">
  <b>TraceLedger</b>
  <br/>
  <i>Investigate the evidence. Understand the contradictions. Make conclusions traceable.</i>
  <br/><br/>
  <a href="https://trace-ledger-mocha.vercel.app">Explore TraceLedger</a>
  <br/><br/>
  Built with curiosity, persistence, and a lot of debugging.
</p>
