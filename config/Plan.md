## Plan: Hybrid AI Agent Tech Support System (UPDATED — June 2026)

**TL;DR** — Build a full-stack technical support system demonstrating the **Hybrid Agent pattern**. The system uses LangChain for orchestration, pgvector + PostgreSQL for memory/RAG, Ollama for embeddings, Anthropic Claude for LLM, and Gradio for the frontend. It routes incoming support tickets through three paths: **Reactive rules** (simple cases), **Deliberative LLM agent** (complex cases), and **Human escalation** (risky cases).

**Current Status**: ALL 13 STEPS COMPLETE ✅ (June 2026)

---

### ✅ COMPLETED (ALL 13 STEPS)

#### Phase A: Project Scaffolding & Database Setup

**Step 1** — Project initialized:
- Folder structure: `src/agents/`, `src/tools/`, `src/memory/`, `src/evaluation/`, `src/frontend/`, `src/db/`, `config/`
- Dependencies: `langchain`, `langchain-anthropic`, `pgvector`, `psycopg2-binary`, `gradio`, `ollama`, `pyyaml`, `python-dotenv`
- **Deviation**: Uses Anthropic (Claude Sonnet + Haiku) instead of OpenAI

**Step 2** — PostgreSQL + pgvector via Docker Compose (`docker-compose.yml`):
- Tables: `customers`, `orders`, `shipping_status`, `refund_policies`, `knowledge_base_embeddings`, `conversation_history`, `customer_history`, `audit_log`, `escalation_queue`
- Seed data (`src/db/seed_data.sql`): 5 mock customers, 10 orders in various states, shipping statuses, 6 refund policies
- pgvector index on `knowledge_base_embeddings` and `customer_history`
- **Addition**: Ollama service included (`with-ollama` profile) for local embeddings

#### Phase B: Core Agent Components

**Step 3** — Reactive Agent (`src/agents/reactive_agent.py`):
- `RoutingDecision` dataclass with path, confidence, intent, tools, response
- `ReactiveAgent` class: keyword/rule-based classifier (no LLM)
- Loads rules from `config/routing_rules.yaml` (6 rules: password_reset, order_status, faq_refund, faq_shipping, account_help, generic_support)
- Routes to 'reactive', 'deliberative', or 'human' based on confidence threshold (0.8)
- Extracts order IDs via regex (`ORD-\d{3,5}`)

**Step 4** — Deliberative Agent (`src/agents/deliberative_agent.py`):
- Full Cognitive Loop via LangChain + Anthropic Claude: Perceive → Interpret → Reason → Plan → Act → Learn
- 5 LangChain tools: `get_order_details`, `get_shipping_status`, `check_refund_policy`, `search_knowledge_base`, `create_support_ticket`
- Memory integration: conversation history (short-term), customer profile (long-term), episodic memory via pgvector
- Persona loaded from `config/prompts/persona_system.xml`
- AgentExecutor with tool-calling agent, max 5 iterations, intermediate steps tracking

**Step 5** — Hybrid Orchestrator (`src/agents/hybrid_orchestrator.py`):
- 5-step routing: risky keywords → reactive → deliberative → post-deliberative escalation check
- Risky keyword detection (legal threats, fraud, Arabic/English)
- Sentiment analysis (angry word frequency)
- Refund amount extraction + threshold gating ($100 default)
- Auto-escalation to `escalation_queue` table

#### Phase C: Memory & Knowledge Layer

**Step 6** — Memory System (`src/memory/memory_manager.py`):
- `MemoryManager` class: unified interface over PostgreSQL + pgvector + Ollama
- **Short-term**: `get_conversation_history()`, `store_message()` via `conversation_history` table
- **Long-term**: `get_customer_profile()` via `customers` table
- **Episodic**: `search_episodic_memory()` (vector similarity), `store_episode()` via `customer_history` table
- **Knowledge Base (RAG)**: `search_knowledge_base()`, `store_knowledge_chunk()` via `knowledge_base_embeddings` table
- Bilingual support: Arabic detection → translate to English via Claude Haiku → embed with nomic

**Step 7** — Populate Knowledge Base (`src/db/seed_knowledge_base.py`):
- 22 bilingual chunks: refund policy, shipping policy, FAQ/troubleshooting
- Arabic + English versions for each document
- Embedded via Ollama `nomic-embed-text` → pgvector
- Idempotent (skips if already seeded)

#### Phase D: Tools Layer

**Step 8** — Support Tools (`src/tools/support_tools.py`):
- 5 LangChain `@tool` decorators with Pydantic args_schema
- `get_order_details(order_id)`, `get_shipping_status(order_id)`, `check_refund_policy(order_id, reason)`, `search_knowledge_base(query, language)`, `create_support_ticket(customer_id, issue_type, priority, summary)`
- `init_tools(db_manager, memory_manager)` factory function

#### Phase E: Evaluation & Guardrails

**Step 9** — Policy Evaluator (`src/evaluation/policy_evaluator.py`):
- 5 checks: PII leakage, unauthorized refund promises, hallucinated policies, tone appropriateness, language match
- Severity-based scoring (violations: -0.3, warnings: -0.1)
- Configurable minimum score threshold (default 0.7)

**Step 10** — Guardrails & Governance (`src/evaluation/guardrails.py`):
- Human-in-the-loop gates integrated with PolicyEvaluator
- Full audit logging to `audit_log` table (every tool call, decision, response)
- Escalation queue management: create, list, resolve (approve/reject)
- Session audit log retrieval

#### Phase F: Frontend

**Step 11** — Gradio UI (`src/frontend/app.py`):
- **Customer tab**: chat interface with session tracking, example messages, metadata footer (latency, agent path, tools used)
- **Admin tab**: escalation queue with approve/reject, monitoring dashboard with stats, conversation history browser with session replay

#### Phase G: Integration & Demo

**Step 12** — Main entry point (`main.py`):
- CLI: `--ui` (default), `--demo`, `--seed-kb`
- Full system initialization with dependency injection
- Auto-seeds knowledge base on first run
- 3 demo scenarios with routing verification

**Step 13** — README (`README.md`):
- Architecture diagram, component table, quick start guide
- 3 demo scenarios documented
- Database schema overview, configuration reference, tool reference

---

### Key Files (Final State — All Complete)

| File | Status | Notes |
|------|--------|-------|
| `docker-compose.yml` | ✅ | pgvector + Ollama services |
| `requirements.txt` | ✅ | langchain-anthropic (not openai) |
| `.env.example` | ✅ | Anthropic API key, DB, Ollama config |
| `src/db/schema.sql` | ✅ | 9 tables including audit_log, escalation_queue |
| `src/db/seed_data.sql` | ✅ | 5 customers, 10 orders, 6 policies |
| `src/db/database.py` | ✅ | Connection pool + query methods + audit logging |
| `src/db/seed_knowledge_base.py` | ✅ | 23 bilingual chunks (Arabic + English) |
| `src/memory/memory_manager.py` | ✅ | Ollama/nomic embeddings, bilingual RAG |
| `src/tools/support_tools.py` | ✅ | 5 LangChain tools |
| `src/agents/reactive_agent.py` | ✅ | Rule-based router with 6 rules |
| `src/agents/deliberative_agent.py` | ✅ | LangChain tool-calling agent with persona |
| `src/agents/hybrid_orchestrator.py` | ✅ | 5-step routing with escalation gating |
| `src/evaluation/policy_evaluator.py` | ✅ | 5 post-response checks with scoring |
| `src/evaluation/guardrails.py` | ✅ | Audit logging + escalation queue management |
| `src/frontend/app.py` | ✅ | Customer chat + Admin dashboard |
| `config/settings.yaml` | ✅ | Anthropic, DB, Ollama, routing, eval, memory, logging |
| `config/routing_rules.yaml` | ✅ | 6 routing rules |
| `config/prompts/persona_system.xml` | ✅ | XML format (not YAML as originally planned) |
| `main.py` | ✅ | CLI with --ui, --demo, --seed-kb |
| `README.md` | ✅ | Architecture, quick start, tool reference |

---

### Verification

1. **DB**: `docker-compose up` → verify 9 tables, pgvector index, seed data
2. **Reactive Agent**: `python main.py --demo` → Scenario 1 routes to reactive
3. **Deliberative Agent**: `python main.py --demo` → Scenario 2 routes to deliberative with tools
4. **Hybrid Router**: `python main.py --demo` → All 3 scenarios route correctly
5. **RAG**: Query "refund policy for delayed shipping" → relevant chunks via `search_knowledge_base`
6. **Policy Evaluator**: "Refund approved" without verification → flagged for human review
7. **Gradio UI**: `python main.py` → Customer chat + Admin dashboard at http://localhost:7860
8. **Regression**: Run `python main.py --demo` to verify all 3 paths end-to-end

---

### Decisions (Updated)

- **Anthropic over OpenAI**: Chosen for implementation — Claude Sonnet (complex reasoning) + Haiku (translation, simple tasks)
- **Ollama for embeddings**: `nomic-embed-text` (768d) instead of `sentence-transformers` — fully local, no API costs
- **XML persona**: `persona_system.xml` instead of YAML — more structured for system prompts
- **pgvector** keeps the stack simple — one DB for relational + vector
- **Gradio** over Streamlit: built-in chat component, easy admin tabs
- **Mock APIs**: The goal is demonstrating agent architecture, not real integrations
- **Bilingual**: Arabic + English support (matching the chapter's language)
- **Extra schema tables**: `audit_log` and `escalation_queue` created ahead of implementation
