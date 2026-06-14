# 🤖 Tech Support AI Agent — Hybrid Agent System

A full-stack technical support system demonstrating the **Hybrid Agent pattern** using LangChain, pgvector + PostgreSQL, Ollama embeddings, and Anthropic Claude.

## Architecture

```
User Input → Hybrid Orchestrator
  ├── Simple Case → Reactive Agent (fast, zero-cost, no LLM)
  ├── Complex Case → Deliberative Agent (reasoning + tools + memory)
  └── Risky Case → Human Escalation Queue
                      ↓
              Policy Evaluator + Guardrails
                      ↓
                 Audit Logging (PostgreSQL)
```

## Key Components

| Component | File | Description |
|-----------|------|-------------|
| **Reactive Agent** | `src/agents/reactive_agent.py` | Rule-based classifier, handles simple cases instantly |
| **Deliberative Agent** | `src/agents/deliberative_agent.py` | LLM-powered with tool use, memory, persona |
| **Hybrid Orchestrator** | `src/agents/hybrid_orchestrator.py` | Routes between reactive/deliberative/human |
| **Memory Manager** | `src/memory/memory_manager.py` | Short-term, long-term, episodic, RAG via pgvector |
| **Support Tools** | `src/tools/support_tools.py` | 5 LangChain tools for orders, shipping, refunds, KB |
| **Policy Evaluator** | `src/evaluation/policy_evaluator.py` | Post-response compliance & quality checks |
| **Guardrails** | `src/evaluation/guardrails.py` | Human-in-the-loop gates, audit logging, escalation |
| **Gradio Frontend** | `src/frontend/app.py` | Customer chat + Admin dashboard |
| **Database** | `src/db/` | PostgreSQL + pgvector (9 tables) |

## Quick Start

### Prerequisites

- Python 3.10+
- Docker & Docker Compose
- Anthropic API key

### 1. Clone & Setup Environment

```bash
cd tech_support_agents
cp .env.example .env
# Edit .env with your ANTHROPIC_API_KEY
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Start Database

```bash
docker-compose up -d postgres
```

This starts PostgreSQL with pgvector and automatically creates tables + seeds data.

### 4. (Optional) Start Ollama for Embeddings

```bash
docker-compose --profile with-ollama up -d ollama
docker exec tech_support_ollama ollama pull nomic-embed-text
```

### 5. Run the System

```bash
# Start the Gradio UI (default)
python main.py

# Run 3 demo scenarios in terminal
python main.py --demo

# Seed knowledge base only
python main.py --seed-kb
```

Then open **http://localhost:7860** in your browser.

## Demo Scenarios

### 1. Simple: Password Reset → Reactive Agent
```
"I forgot my password, can you help me reset it?"
→ Reactive Agent responds instantly (no LLM, no cost)
```

### 2. Complex: Delayed Order → Deliberative Agent
```
"My order ORD-003 hasn't arrived and tracking stopped 2 days ago."
→ Deliberative Agent reasons, calls tools, formulates response
```

### 3. Risky: Lost Order Refund → Human Escalation
```
"My order ORD-007 for $95 was lost! I want a full refund NOW!"
→ Escalated to human review queue
```

## Database Schema

| Table | Purpose |
|-------|---------|
| `customers` | Customer profiles (long-term memory) |
| `orders` | Order records |
| `shipping_status` | Shipping/tracking info |
| `refund_policies` | Policy rules for refund eligibility |
| `knowledge_base_embeddings` | Policy docs & FAQs (pgvector RAG) |
| `conversation_history` | Chat messages (short-term memory) |
| `customer_history` | Past interactions (episodic memory, vectorized) |
| `audit_log` | Full audit trail of every interaction |
| `escalation_queue` | Human review queue |

## Configuration

All settings in `config/settings.yaml`:

- **LLM**: Anthropic Claude Sonnet (complex) + Haiku (translation)
- **Embeddings**: Ollama `nomic-embed-text` (768d)
- **Routing**: Confidence threshold 0.8, refund escalation > $100
- **Evaluation**: Min score 0.7, human review enabled

## Tool Reference

| Tool | Description |
|------|-------------|
| `get_order_details` | Retrieve order by ID |
| `get_shipping_status` | Check shipping/tracking |
| `check_refund_policy` | Verify refund eligibility |
| `search_knowledge_base` | Semantic search policies/FAQs |
| `create_support_ticket` | Create escalation ticket |

## Persona

The agent persona is defined in `config/prompts/persona_system.xml` with:
- Identity, tone, and language preferences
- Core responsibilities and critical boundaries
- Step-by-step workflow
- Tone adjustments for angry/confused customers
- Bilingual support (Arabic + English)

## Project Structure

```
tech_support_agents/
├── main.py                          # Entry point
├── docker-compose.yml               # PostgreSQL + Ollama
├── requirements.txt                 # Python dependencies
├── .env.example                     # Environment template
├── config/
│   ├── Plan.md                      # Project plan (this doc)
│   ├── settings.yaml                # LLM, DB, routing config
│   ├── routing_rules.yaml           # Reactive agent rules
│   └── prompts/
│       └── persona_system.xml       # Agent persona/profile
└── src/
    ├── agents/
    │   ├── reactive_agent.py        # Rule-based classifier
    │   ├── deliberative_agent.py    # LLM agent with tools
    │   └── hybrid_orchestrator.py   # Main router
    ├── db/
    │   ├── database.py              # PostgreSQL connection pool
    │   ├── schema.sql               # 9-table schema
    │   ├── seed_data.sql            # Mock customers/orders
    │   └── seed_knowledge_base.py   # Policy docs + FAQs
    ├── memory/
    │   └── memory_manager.py        # 4 memory types + RAG
    ├── tools/
    │   └── support_tools.py         # 5 LangChain tools
    ├── evaluation/
    │   ├── policy_evaluator.py      # Response quality checker
    │   └── guardrails.py            # Human-in-the-loop gates
    └── frontend/
        └── app.py                   # Gradio UI
```

## Tech Stack

- **Orchestration**: LangChain
- **LLM**: Anthropic Claude Sonnet + Haiku
- **Embeddings**: Ollama + nomic-embed-text (768d)
- **Vector DB**: pgvector (PostgreSQL extension)
- **Database**: PostgreSQL 16
- **Frontend**: Gradio 4
- **Infrastructure**: Docker Compose
