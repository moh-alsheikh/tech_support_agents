"""Deliberative Agent — LLM-powered agent with full Cognitive Loop and tool use.

Implements Chapter §11: Deliberative Agents, Cognitive Loop.
Uses LangChain 1.x + Anthropic Claude for:
  Perceive → Interpret → Reason → Plan → Act → Learn
"""
import os
import time
import logging
import xml.etree.ElementTree as ET
from typing import Dict, List, Any, Optional

from langchain_anthropic import ChatAnthropic
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, AIMessage

from src.db.database import DatabaseManager
from src.memory.memory_manager import MemoryManager
from src.tools.support_tools import (
    get_order_details,
    get_shipping_status,
    check_refund_policy,
    search_knowledge_base,
    create_support_ticket,
)

logger = logging.getLogger(__name__)


def load_persona(persona_path: str) -> str:
    """Load and format the agent persona from XML into a system prompt string."""
    try:
        tree = ET.parse(persona_path)
        root = tree.getroot()

        identity = root.findtext("identity", "").strip()
        tone = root.findtext("tone", "").strip()
        language = root.findtext("language", "").strip()

        responsibilities = []
        for resp in root.findall(".//responsibility"):
            responsibilities.append(f"- {resp.text.strip()}")

        boundaries = []
        for rule in root.findall(".//rule"):
            priority = rule.get("priority", "")
            boundaries.append(f"[{priority.upper()}] {rule.text.strip()}")

        workflow_steps = []
        for step in root.findall(".//step"):
            num = step.get("number", "")
            workflow_steps.append(f"Step {num}: {step.text.strip()}")

        tone_adj = {}
        for adj in root.findall(".//tone_adjustments/*"):
            tone_adj[adj.tag] = adj.text.strip() if adj.text else ""

        good = root.findtext("example_good_response", "").strip()
        bad = root.findtext("example_bad_response", "").strip()

        prompt = f"""You are a {identity}.

TONE: {tone}
LANGUAGE: {language}

CORE RESPONSIBILITIES:
{chr(10).join(responsibilities)}

CRITICAL BOUNDARIES - VIOLATING THESE IS UNACCEPTABLE:
{chr(10).join(boundaries)}

WORKFLOW - Follow these steps for every customer interaction:
{chr(10).join(workflow_steps)}

TONE ADJUSTMENTS:
- For angry customers: {tone_adj.get('for_angry_customers', 'Acknowledge frustration.')}
- For confused customers: {tone_adj.get('for_confused_customers', 'Break down steps clearly.')}
- For simple requests: {tone_adj.get('for_simple_requests', 'Be concise and direct.')}

EXAMPLE GOOD RESPONSE:
"{good}"

EXAMPLE BAD RESPONSE (NEVER DO THIS):
"{bad}"

IMPORTANT: Always use tools to verify information before making claims. Never invent policies or make promises you cannot verify."""
        return prompt

    except Exception as e:
        logger.warning(f"Failed to load persona from {persona_path}: {e}. Using default.")
        return "You are a professional technical support agent. Be helpful, accurate, and empathetic. Always verify information using available tools before responding."


class DeliberativeAgent:
    """
    LLM-powered deliberative agent with tool use and memory.

    Uses LangChain 1.x create_agent API — the agent loops tools until done.
    
    Implements the full Cognitive Loop:
    1. Perceive — receive customer message + conversation context
    2. Interpret — understand intent, extract key information
    3. Reason — think about the problem, consider policies
    4. Plan — decide which tools to call, in what order
    5. Act — execute tool calls, formulate response
    6. Learn — store interaction in episodic memory
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        memory_manager: MemoryManager,
        persona_path: str = "config/prompts/persona_system.xml",
        model_name: str = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
    ):
        """
        Initialize the deliberative agent.
        
        Args:
            db_manager: DatabaseManager instance
            memory_manager: MemoryManager instance
            persona_path: Path to persona XML file
            model_name: Anthropic model (default: claude-sonnet-4-6)
            temperature: LLM temperature
            max_tokens: Max tokens for output
        """
        self.db = db_manager
        self.memory = memory_manager

        model_name = model_name or os.getenv(
            "ANTHROPIC_MODEL", "claude-sonnet-4-6"
        )
        self.model_name = model_name
        self.temperature = temperature
        self.max_tokens = max_tokens

        # Load persona
        self.persona = load_persona(persona_path)

        # Initialize LLM
        self.llm = ChatAnthropic(
            model=model_name,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        # Available tools
        self.tools = [
            get_order_details,
            get_shipping_status,
            check_refund_policy,
            search_knowledge_base,
            create_support_ticket,
        ]

        logger.info(f"DeliberativeAgent initialized: {model_name}")

    def _build_system_prompt(
        self,
        session_id: str,
        customer_id: Optional[int] = None,
        customer_message: str = "",
    ) -> str:
        """Build the full system prompt with persona, customer context, and memory."""
        parts = [self.persona]

        # Add customer profile if available
        if customer_id:
            profile = self.memory.get_customer_profile(customer_id)
            if profile:
                parts.append(
                    f"\n\nCUSTOMER CONTEXT:\n"
                    f"- Name: {profile.get('name', 'Unknown')}\n"
                    f"- Language preference: {profile.get('language_pref', 'en')}\n"
                    f"- Segment: {profile.get('segment', 'regular')}\n"
                    f"- Email: {profile.get('email', 'N/A')}"
                )

            # Search episodic memory for similar past issues
            try:
                episodic = self.memory.search_episodic_memory(
                    customer_id, customer_message, top_k=2
                )
            except Exception as e:
                logger.warning(f"Episodic memory lookup skipped: {e}")
                episodic = []
            if episodic:
                parts.append("\n\nPAST INTERACTIONS WITH THIS CUSTOMER:")
                for i, ep in enumerate(episodic):
                    sim = ep.get("similarity", 0)
                    if sim and sim > 0.5:
                        parts.append(
                            f"  {i+1}. [{ep.get('event_type')}] {ep.get('description')} "
                            f"(resolved: {ep.get('resolution', 'unknown')})"
                        )

        # Add today's date
        from datetime import datetime
        parts.append(f"\n\nToday's date: {datetime.now().strftime('%Y-%m-%d')}")

        return "\n".join(parts)

    def process(
        self,
        customer_message: str,
        session_id: str,
        customer_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Process a customer message through the Cognitive Loop.
        
        Args:
            customer_message: The customer's message
            session_id: Session UUID for conversation tracking
            customer_id: Optional customer ID
        
        Returns:
            Dict with: response, tools_used, tool_results, latency_ms
        """
        start_time = time.time()

        # Store customer message
        self.memory.store_message(
            session_id=session_id,
            customer_id=customer_id,
            role="customer",
            content=customer_message,
        )

        # Build system prompt (persona + customer context + past interactions)
        system_prompt = self._build_system_prompt(
            session_id, customer_id, customer_message
        )

        # Build conversation history as messages
        history = self.memory.get_conversation_history(session_id)
        messages = []
        for msg in history[:-1]:  # Exclude the latest (just stored above)
            role = msg.get("role")
            content = msg.get("content", "")
            if role == "customer":
                messages.append(HumanMessage(content=content))
            elif role in ("agent", "system"):
                messages.append(AIMessage(content=content))

        # Add the current customer message
        messages.append(HumanMessage(content=customer_message))

        try:
            # Create agent with tools and system prompt (LangChain 1.x API)
            agent = create_agent(
                model=self.llm,
                tools=self.tools,
                system_prompt=system_prompt,
            )

            # Invoke agent — it handles the tool-calling loop internally
            result = agent.invoke({"messages": messages})

            # Extract final response from result messages
            response = ""
            tools_used = []
            tool_results = {}

            result_messages = result.get("messages", [])
            for msg in result_messages:
                # Track tool calls
                if hasattr(msg, "tool_calls") and msg.tool_calls:
                    for tc in msg.tool_calls:
                        tool_name = tc.get("name", "unknown")
                        if tool_name not in tools_used:
                            tools_used.append(tool_name)

                # Track tool results
                if hasattr(msg, "name") and hasattr(msg, "content"):
                    tool_name = msg.name
                    if tool_name:
                        try:
                            import json
                            tool_results[tool_name] = json.loads(msg.content)
                        except (json.JSONDecodeError, TypeError):
                            tool_results[tool_name] = msg.content

                # Get final AI response
                if isinstance(msg, AIMessage) and msg.content and not hasattr(msg, "tool_calls"):
                    response = msg.content
                elif isinstance(msg, AIMessage) and msg.content and not (hasattr(msg, "tool_calls") and msg.tool_calls):
                    # Some AIMessages have both content and tool_calls — prefer the last content-only one
                    if msg.content:
                        response = msg.content

            latency_ms = int((time.time() - start_time) * 1000)

            # Store agent response
            self.memory.store_message(
                session_id=session_id,
                customer_id=customer_id,
                role="agent",
                content=response,
                agent_path="deliberative",
                tools_used=tools_used,
            )

            # Store episode in episodic memory when embeddings are available.
            try:
                self.memory.store_episode(
                    customer_id=customer_id or 0,
                    event_type="support_interaction",
                    description=customer_message[:500],
                    resolution=response[:500],
                )
            except Exception as e:
                logger.warning(f"Episodic memory storage skipped: {e}")

            logger.info(
                f"DeliberativeAgent processed in {latency_ms}ms, "
                f"tools: {tools_used}"
            )

            return {
                "response": response,
                "tools_used": tools_used,
                "tool_results": tool_results,
                "latency_ms": latency_ms,
                "agent_path": "deliberative",
            }

        except Exception as e:
            latency_ms = int((time.time() - start_time) * 1000)
            logger.error(f"DeliberativeAgent error: {e}")

            fallback = (
                "I apologize, but I'm having trouble processing your request right now. "
                "This has been escalated to our support team who will get back to you shortly. "
                "Is there anything else I can help with in the meantime?"
            )

            self.memory.store_message(
                session_id=session_id,
                customer_id=customer_id,
                role="agent",
                content=fallback,
                agent_path="deliberative",
            )

            return {
                "response": fallback,
                "tools_used": [],
                "tool_results": {},
                "latency_ms": latency_ms,
                "agent_path": "deliberative",
                "error": str(e),
            }


def init_deliberative_agent(
    db_manager: DatabaseManager,
    memory_manager: MemoryManager,
    persona_path: str = "config/prompts/persona_system.xml",
) -> DeliberativeAgent:
    """Factory function to initialize deliberative agent."""
    return DeliberativeAgent(db_manager, memory_manager, persona_path)
