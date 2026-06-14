"""Main entry point — Wires together the Hybrid AI Agent Tech Support System.

Usage:
    python main.py                # Start Gradio UI
    python main.py --demo         # Run 3 pre-recorded demo scenarios
    python main.py --seed-kb      # Seed knowledge base only
"""
import os
import sys
import logging
import argparse
import time
from pathlib import Path

import gradio as gr
import yaml
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def load_settings(path: str = "config/settings.yaml") -> dict:
    """Load application settings, returning an empty dict if unavailable."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        logger.warning(f"Could not load settings from {path}: {e}")
        return {}


def init_system():
    """Initialize all system components."""
    from src.db.database import DatabaseManager
    from src.memory.memory_manager import MemoryManager
    from src.tools.support_tools import init_tools
    from src.agents.reactive_agent import ReactiveAgent
    from src.agents.deliberative_agent import DeliberativeAgent
    from src.agents.hybrid_orchestrator import HybridOrchestrator
    from src.evaluation.policy_evaluator import PolicyEvaluator
    from src.evaluation.guardrails import Guardrails

    logger.info("=" * 60)
    logger.info("Initializing Tech Support AI Agent System...")
    logger.info("=" * 60)
    settings = load_settings()
    anthropic_settings = settings.get("anthropic", {})
    if anthropic_settings.get("haiku_model"):
        os.environ.setdefault("ANTHROPIC_HAIKU_MODEL", anthropic_settings["haiku_model"])

    # ---- Database ----
    db = DatabaseManager()
    logger.info("✅ DatabaseManager initialized")

    # ---- Memory Manager ----
    memory = MemoryManager(db)
    logger.info("✅ MemoryManager initialized")

    # ---- Tools ----
    init_tools(db, memory)
    logger.info("✅ Support tools initialized")

    # ---- Agents ----
    reactive = ReactiveAgent("config/routing_rules.yaml")
    logger.info("✅ ReactiveAgent initialized")

    deliberative = DeliberativeAgent(
        db_manager=db,
        memory_manager=memory,
        persona_path="config/prompts/persona_system.xml",
        model_name=anthropic_settings.get("sonnet_model"),
        temperature=anthropic_settings.get("temperature_sonnet", 0.3),
        max_tokens=anthropic_settings.get("max_tokens_sonnet", 2048),
    )
    logger.info("✅ DeliberativeAgent initialized")

    orchestrator = HybridOrchestrator(
        db_manager=db,
        memory_manager=memory,
        reactive_agent=reactive,
        deliberative_agent=deliberative,
        refund_threshold_usd=80.0,
    )
    logger.info("✅ HybridOrchestrator initialized")

    # ---- Evaluation & Guardrails ----
    evaluator = PolicyEvaluator()
    guardrails = Guardrails(db_manager=db, evaluator=evaluator)
    logger.info("✅ Guardrails initialized")

    logger.info("=" * 60)
    logger.info("System initialization complete!")
    logger.info("=" * 60)

    return {
        "db": db,
        "memory": memory,
        "reactive": reactive,
        "deliberative": deliberative,
        "orchestrator": orchestrator,
        "evaluator": evaluator,
        "guardrails": guardrails,
    }


def seed_knowledge_base():
    """Seed the knowledge base with policy documents and FAQs."""
    from src.db.database import DatabaseManager
    from src.memory.memory_manager import MemoryManager
    from src.db.seed_knowledge_base import seed_knowledge_base as seed_kb

    logger.info("Seeding knowledge base...")
    db = DatabaseManager()
    memory = MemoryManager(db)
    seed_kb(db, memory)
    db.close_all()
    logger.info("Knowledge base seeding complete!")


def run_demo(components: dict):
    """Run 3 pre-recorded demo scenarios."""
    orchestrator = components["orchestrator"]

    scenarios = [
        {
            "name": "1️⃣ Simple: Password Reset",
            "message": "I forgot my password, can you help me reset it?",
            "customer_id": 1,
            "expected_path": "reactive",
        },
        {
            "name": "2️⃣ Complex: Delayed Order Inquiry",
            "message": "My order ORD-003 hasn't arrived and tracking stopped updating 2 days ago. What's going on?",
            "customer_id": 2,
            "expected_path": "deliberative",
        },
        {
            "name": "3️⃣ Risky: High-Value Lost Order",
            "message": "My order ORD-007 for $95 was lost! I want a full refund NOW. This is unacceptable service.",
            "customer_id": 4,
            "expected_path": "human",
        },
    ]

    print("\n" + "=" * 70)
    print("  🎬 DEMO: Hybrid AI Agent — 3 Pre-Recorded Scenarios")
    print("=" * 70)

    for scenario in scenarios:
        print(f"\n{'─' * 70}")
        print(f"  {scenario['name']} (expected: {scenario['expected_path']})")
        print(f"{'─' * 70}")
        print(f"\n  📩 Customer: \"{scenario['message']}\"")

        start = time.time()
        result = orchestrator.process(
            customer_message=scenario["message"],
            customer_id=scenario["customer_id"],
        )
        elapsed = time.time() - start

        agent_path = result.get("agent_path", "unknown")
        response = result.get("response", "")
        tools = result.get("tools_used", [])
        escalated = result.get("escalated", False)
        confidence = result.get("confidence", 0)

        # Truncate response for display
        response_preview = response[:200] + "..." if len(response) > 200 else response

        print(f"\n  🤖 Agent Path: {agent_path.upper()}")
        print(f"  📊 Confidence: {confidence:.0%}")
        print(f"  🔧 Tools Used: {tools if tools else 'none'}")
        print(f"  🚨 Escalated: {'YES' if escalated else 'no'}")
        print(f"  ⏱️  Latency: {elapsed:.2f}s")
        print(f"\n  💬 Response:\n  {response_preview}")

        # Verify routing
        if agent_path == scenario["expected_path"]:
            print(f"  ✅ Routing CORRECT ({agent_path} == {scenario['expected_path']})")
        else:
            print(f"  ⚠️  Routing DIFFERENT ({agent_path} != expected {scenario['expected_path']})")

    print(f"\n{'=' * 70}")
    print("  Demo complete!")
    print(f"{'=' * 70}\n")


def run_ui(components: dict):
    """Launch the Gradio UI."""
    from src.frontend.app import APP_CSS, build_ui, init_frontend

    logger.info("Starting Gradio UI...")

    init_frontend(
        orchestrator=components["orchestrator"],
        guardrails=components["guardrails"],
        db_manager=components["db"],
    )

    demo = build_ui()
    demo.launch(
        server_name="0.0.0.0",
        server_port=7860,
        share=False,
        show_error=True,
        theme=gr.themes.Soft(primary_hue="blue", secondary_hue="slate"),
        css=APP_CSS + """
        .chat-meta { font-size: 0.8em; color: #888; }
        footer { visibility: hidden; }
        """,
    )


def main():
    parser = argparse.ArgumentParser(
        description="Tech Support AI Agent — Hybrid Agent System"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run 3 pre-recorded demo scenarios",
    )
    parser.add_argument(
        "--seed-kb",
        action="store_true",
        help="Seed the knowledge base with policy docs and FAQs",
    )
    parser.add_argument(
        "--ui",
        action="store_true",
        help="Launch the Gradio UI (default)",
    )

    args = parser.parse_args()
    launch_ui = args.ui or not (args.demo or args.seed_kb)

    # Seed knowledge base if requested
    if args.seed_kb:
        seed_knowledge_base()
        if not args.demo and not launch_ui:
            return

    # Initialize system
    components = init_system()

    # Seed knowledge base on first run (if not already seeded)
    try:
        existing = components["db"].execute_query(
            "SELECT COUNT(*) as count FROM knowledge_base_embeddings"
        )
        if not existing or existing[0]["count"] == 0:
            logger.info("Knowledge base empty — seeding...")
            seed_knowledge_base()
    except Exception as e:
        logger.warning(f"Could not check/seed knowledge base: {e}")

    try:
        if args.demo:
            run_demo(components)

        if launch_ui:
            run_ui(components)
    finally:
        components["db"].close_all()
        logger.info("System shutdown complete.")


if __name__ == "__main__":
    main()
