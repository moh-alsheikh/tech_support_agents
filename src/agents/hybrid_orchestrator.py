"""Hybrid Orchestrator — Routes between Reactive, Deliberative, and Human Escalation.

Implements Chapter §12: Hybrid Agents (the focus pattern).
User Input → Router
  ├── Simple Case → Reactive Agent (fast, cheap)
  ├── Complex Case → Deliberative Agent (reasoning + tools)
  └── Risky Case → Human Escalation Queue

Classification: keyword confidence + sentiment analysis + policy risk gating
"""
import re
import time
import logging
from typing import Dict, List, Any, Optional
import uuid

from src.db.database import DatabaseManager
from src.memory.memory_manager import MemoryManager
from src.agents.reactive_agent import ReactiveAgent, RoutingDecision
from src.agents.deliberative_agent import DeliberativeAgent

logger = logging.getLogger(__name__)

# Risky keywords that trigger escalation
RISKY_KEYWORDS = [
    "lawyer", "attorney", "sue", "lawsuit", "legal action",
    "court", "legal", "حقوقي", "محامي", "مقاضاة", "دعوى",
    "consumer protection", "fraud", "scam",
    "حماية المستهلك", "احتيال",
]

# Angry sentiment words
ANGRY_WORDS = [
    "angry", "furious", "outrage", "unacceptable", "ridiculous",
    "terrible", "worst", "horrible", "awful", "never again",
    "غاضب", "غير مقبول", "فظيع", "سيء", "أسوأ",
]


class HybridOrchestrator:
    """
    Main orchestrator that routes customer messages to the appropriate agent.
    
    Routing logic:
    1. Check for risky keywords → escalate to human
    2. Try Reactive Agent first (fast, cheap, no LLM)
    3. If reactive confidence < threshold → Deliberative Agent
    4. Deliberative Agent handles complex cases with tools
    5. Post-deliberative: check for escalation triggers
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        memory_manager: MemoryManager,
        reactive_agent: ReactiveAgent,
        deliberative_agent: DeliberativeAgent,
        refund_threshold_usd: float = 100.0,
        sentiment_threshold: float = 0.7,
    ):
        """
        Initialize the hybrid orchestrator.
        
        Args:
            db_manager: DatabaseManager instance
            memory_manager: MemoryManager instance
            reactive_agent: Pre-configured ReactiveAgent
            deliberative_agent: Pre-configured DeliberativeAgent
            refund_threshold_usd: Refund amounts above this trigger escalation
            sentiment_threshold: Proportion of angry words for escalation
        """
        self.db = db_manager
        self.memory = memory_manager
        self.reactive = reactive_agent
        self.deliberative = deliberative_agent
        self.refund_threshold = refund_threshold_usd
        self.sentiment_threshold = sentiment_threshold

        logger.info(
            f"HybridOrchestrator initialized: "
            f"refund_threshold=${refund_threshold_usd}, "
            f"sentiment_threshold={sentiment_threshold}"
        )

    def _check_risky_keywords(self, message: str) -> bool:
        """Check if message contains risky/legal keywords."""
        message_lower = message.lower()
        return any(kw in message_lower for kw in RISKY_KEYWORDS)

    def _check_angry_sentiment(self, message: str) -> float:
        """Estimate anger level based on angry word frequency (0-1)."""
        message_lower = message.lower()
        words = message_lower.split()
        if not words:
            return 0.0
        
        angry_count = sum(1 for w in words if w in ANGRY_WORDS)
        # Also check multi-word phrases
        for phrase in ANGRY_WORDS:
            if " " in phrase and phrase in message_lower:
                angry_count += 1

        return min(angry_count / max(len(words), 1) * 5, 1.0)

    def _extract_refund_amount(self, message: str) -> Optional[float]:
        """Extract refund amount from message using regex."""
        # Match patterns like "$500", "$99.99", "500 dollars", "500 USD"
        patterns = [
            r'\$(\d+(?:,\d{3})*(?:\.\d{2})?)',
            r'(\d+(?:,\d{3})*(?:\.\d{2})?)\s*(?:USD|dollars|دولار)',
        ]
        for pattern in patterns:
            match = re.search(pattern, message, re.IGNORECASE)
            if match:
                amount_str = match.group(1).replace(",", "")
                try:
                    return float(amount_str)
                except ValueError:
                    pass
        return None

    def _extract_order_id(self, message: str) -> Optional[str]:
        """Extract order ID from text (e.g., ORD-001)."""
        match = re.search(r"ORD-\d{3,5}", message, re.IGNORECASE)
        return match.group(0).upper() if match else None

    def _handle_reactive_template(
        self,
        customer_message: str,
        decision: RoutingDecision,
    ) -> Optional[Dict[str, Any]]:
        """Build deterministic responses for high-confidence reactive templates."""
        intent = decision.matched_intent

        try:
            if intent == "order_status_inquiry":
                order_id = self._extract_order_id(customer_message)
                if not order_id:
                    return None

                order = self.db.fetch_order(order_id)
                if not order:
                    return {
                        "response": (
                            f"I could not find order {order_id}. Please double-check "
                            "the order ID and send it again."
                        ),
                        "tools_used": ["get_order_details"],
                        "tool_results": {
                            "get_order_details": {
                                "error": f"Order {order_id} not found",
                                "order_id": order_id,
                            }
                        },
                    }

                shipping = self.db.fetch_shipping_status(order["id"])
                tool_results = {
                    "get_order_details": {
                        "order_id": order.get("order_id"),
                        "status": order.get("status"),
                        "amount": float(order.get("amount") or 0),
                        "currency": order.get("currency", "USD"),
                    }
                }

                if shipping:
                    tool_results["get_shipping_status"] = {
                        "carrier": shipping.get("carrier"),
                        "tracking_number": shipping.get("tracking_number"),
                        "status": shipping.get("status"),
                        "last_update": str(shipping.get("last_update")),
                        "estimated_delivery": str(shipping.get("estimated_delivery")),
                    }
                    response = (
                        f"Order {order_id} is currently {shipping.get('status')}. "
                        f"It is with {shipping.get('carrier')} under tracking number "
                        f"{shipping.get('tracking_number')}. The latest update was "
                        f"{shipping.get('last_update')}, and the estimated delivery is "
                        f"{shipping.get('estimated_delivery')}."
                    )
                    tools_used = ["get_order_details", "get_shipping_status"]
                else:
                    response = (
                        f"Order {order_id} is currently {order.get('status')}. "
                        "I do not see shipping details for it yet."
                    )
                    tools_used = ["get_order_details"]

                return {
                    "response": response,
                    "tools_used": tools_used,
                    "tool_results": tool_results,
                }

            if intent in {"faq_refund_policy", "faq_shipping_policy"}:
                results = self.memory.search_knowledge_base(
                    customer_message, top_k=2
                )
                if not results:
                    return None

                snippets = [r.get("chunk_text") for r in results if r.get("chunk_text")]
                response = " ".join(snippets[:2])
                return {
                    "response": response,
                    "tools_used": ["search_knowledge_base"],
                    "tool_results": {
                        "search_knowledge_base": {
                            "query": customer_message,
                            "total_results": len(results),
                            "results": [
                                {
                                    "chunk_text": r.get("chunk_text"),
                                    "source": r.get("source"),
                                    "language": r.get("language"),
                                    "similarity": float(r.get("similarity", 0)),
                                }
                                for r in results
                            ],
                        }
                    },
                }
        except Exception as e:
            logger.warning(f"Reactive template failed, falling back to deliberative: {e}")

        return None

    def _should_escalate(self, message: str, reactive_decision: RoutingDecision) -> tuple[bool, str]:
        """
        Determine if a case should be escalated to human review.
        
        Returns:
            (should_escalate: bool, reason: str)
        """
        reasons = []

        # 1. Check risky keywords (legal threats, fraud claims)
        if self._check_risky_keywords(message):
            reasons.append("legal keywords detected")

        # 2. Check angry sentiment
        anger_score = self._check_angry_sentiment(message)
        if anger_score > self.sentiment_threshold:
            reasons.append(f"angry sentiment ({anger_score:.2f})")

        # 3. Check refund amount
        refund_amount = self._extract_refund_amount(message)
        if refund_amount and refund_amount > self.refund_threshold:
            reasons.append(f"refund amount ${refund_amount:.2f} > ${self.refund_threshold}")

        # 4. Check if reactive agent flagged it
        if reactive_decision.path == "human":
            reasons.append(reactive_decision.reason)

        if reasons:
            return True, "; ".join(reasons)

        return False, ""

    def _create_escalation(
        self,
        session_id: str,
        customer_id: Optional[int],
        customer_message: str,
        reason: str,
        agent_proposed_response: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create an escalation record."""
        priority = "high" if self._check_risky_keywords(customer_message) else "medium"

        conn = self.db.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO escalation_queue 
                    (session_id, customer_id, reason, priority, agent_proposed_response, status)
                    VALUES (%s, %s, %s, %s, %s, 'pending')
                    RETURNING id
                    """,
                    (session_id, customer_id, reason, priority, agent_proposed_response),
                )
                conn.commit()
                ticket_id = cur.fetchone()[0]

            logger.info(f"Escalation created: ticket={ticket_id}, reason={reason}")
            return {
                "ticket_id": ticket_id,
                "priority": priority,
                "reason": reason,
                "status": "pending",
            }
        except Exception as e:
            conn.rollback()
            logger.error(f"Failed to create escalation: {e}")
            return {"error": str(e)}
        finally:
            self.db.put_connection(conn)

    def process(
        self,
        customer_message: str,
        session_id: Optional[str] = None,
        customer_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Route and process a customer message through the hybrid system.
        
        The main entry point for all customer interactions.
        
        Args:
            customer_message: The customer's message
            session_id: Session UUID (auto-generated if not provided)
            customer_id: Optional customer ID
        
        Returns:
            Dict with: response, agent_path, confidence, tools_used, 
                       escalated, escalation_info, latency_ms
        """
        session_id = session_id or str(uuid.uuid4())
        start_time = time.time()

        # ---- STEP 1: Reactive classification ----
        reactive_decision = self.reactive.route(customer_message)

        # ---- STEP 2: Check if should escalate to human ----
        should_esc, esc_reason = self._should_escalate(
            customer_message, reactive_decision
        )

        if should_esc:
            # Create escalation ticket
            escalation_info = self._create_escalation(
                session_id=session_id,
                customer_id=customer_id,
                customer_message=customer_message,
                reason=esc_reason,
            )

            response = (
                f"I understand this is important. Your case has been escalated to our "
                f"specialist team for review. They will get back to you within 24 hours. "
                f"Your reference number is #{escalation_info.get('ticket_id', 'N/A')}."
            )

            # Store the escalation in conversation
            self.memory.store_message(
                session_id=session_id,
                customer_id=customer_id,
                role="agent",
                content=response,
                agent_path="human",
            )

            latency_ms = int((time.time() - start_time) * 1000)

            return {
                "response": response,
                "agent_path": "human",
                "confidence": reactive_decision.confidence,
                "tools_used": [],
                "tool_results": {},
                "escalated": True,
                "escalation_info": escalation_info,
                "latency_ms": latency_ms,
            }

        # ---- STEP 3: Reactive Agent handles simple cases ----
        if reactive_decision.path == "reactive" and reactive_decision.confidence >= 0.8:
            # Handle with reactive agent (no LLM)
            response = self.reactive.handle_simple_case(customer_message)
            template_result = None

            if not response and reactive_decision.tools_to_call:
                template_result = self._handle_reactive_template(
                    customer_message, reactive_decision
                )
                if template_result:
                    response = template_result["response"]
            
            if response:
                tools_used = template_result["tools_used"] if template_result else []
                tool_results = template_result["tool_results"] if template_result else {}
                self.memory.store_message(
                    session_id=session_id,
                    customer_id=customer_id,
                    role="agent",
                    content=response,
                    agent_path="reactive",
                    tools_used=tools_used,
                )

                latency_ms = int((time.time() - start_time) * 1000)
                return {
                    "response": response,
                    "agent_path": "reactive",
                    "confidence": reactive_decision.confidence,
                    "tools_used": tools_used,
                    "tool_results": tool_results,
                    "escalated": False,
                    "escalation_info": None,
                    "latency_ms": latency_ms,
                }

        # ---- STEP 4: Deliberative Agent handles complex cases ----
        logger.info(
            f"Routing to deliberative: {reactive_decision.reason}"
        )

        result = self.deliberative.process(
            customer_message=customer_message,
            session_id=session_id,
            customer_id=customer_id,
        )

        latency_ms = int((time.time() - start_time) * 1000)

        # ---- STEP 5: Post-deliberative escalation check ----
        # Check if deliberative agent's response contains escalation triggers
        agent_response = result.get("response", "")
        tool_results = result.get("tool_results", {})

        # Check if refund was approved for high amount
        refund_result = tool_results.get("check_refund_policy", {})
        if isinstance(refund_result, dict):
            if refund_result.get("eligible") and (
                refund_result.get("max_refund_amount", 0) or 0
            ) > self.refund_threshold:
                # Refund approved for > threshold — flag for human review but still send response
                escalation_info = self._create_escalation(
                    session_id=session_id,
                    customer_id=customer_id,
                    customer_message=customer_message,
                    reason=f"Refund > ${self.refund_threshold} approved by deliberative agent",
                    agent_proposed_response=agent_response,
                )

                return {
                    **result,
                    "agent_path": "deliberative",
                    "confidence": reactive_decision.confidence,
                    "escalated": True,
                    "escalation_info": escalation_info,
                    "latency_ms": latency_ms,
                    "note": "Response sent but flagged for human review",
                }

        return {
            **result,
            "agent_path": "deliberative",
            "confidence": reactive_decision.confidence,
            "escalated": False,
            "escalation_info": None,
            "latency_ms": latency_ms,
        }


def init_orchestrator(
    db_manager: DatabaseManager,
    memory_manager: MemoryManager,
    rules_config_path: str = "config/routing_rules.yaml",
    persona_path: str = "config/prompts/persona_system.xml",
) -> HybridOrchestrator:
    """Factory function to initialize the hybrid orchestrator."""
    reactive = ReactiveAgent(rules_config_path)
    deliberative = DeliberativeAgent(db_manager, memory_manager, persona_path)
    return HybridOrchestrator(db_manager, memory_manager, reactive, deliberative)
