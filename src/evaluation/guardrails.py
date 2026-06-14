"""Guardrails & Governance — Human-in-the-loop gates and audit logging.

Implements §34: Governance, Human-in-the-loop.
Principle: Agent يقترح. Human يراجع. System ينفذ.
          (Agent proposes. Human reviews. System executes.)
"""
import logging
from typing import Dict, List, Any, Optional

from src.db.database import DatabaseManager
from src.evaluation.policy_evaluator import PolicyEvaluator, EvaluationResult

logger = logging.getLogger(__name__)


class Guardrails:
    """
    Governance layer that enforces human-in-the-loop gates.
    
    Escalation triggers:
    - Refund > $100
    - Legal keywords detected
    - Angry sentiment + ambiguous policy
    - Low evaluator score (< 0.7)
    - PII leakage detected
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        evaluator: PolicyEvaluator,
        refund_threshold_usd: float = 100.0,
    ):
        """
        Initialize guardrails.
        
        Args:
            db_manager: DatabaseManager instance
            evaluator: PolicyEvaluator instance
            refund_threshold_usd: Refund threshold for escalation
        """
        self.db = db_manager
        self.evaluator = evaluator
        self.refund_threshold = refund_threshold_usd
        logger.info(f"Guardrails initialized: refund_threshold=${refund_threshold_usd}")

    def audit_and_guard(
        self,
        session_id: str,
        customer_id: Optional[int],
        customer_message: str,
        agent_response: str,
        agent_path: str,
        routing_confidence: float,
        tools_called: List[str],
        tool_results: Dict[str, Any],
        latency_ms: int,
    ) -> Dict[str, Any]:
        """
        Evaluate response, log audit trail, and determine if human review is needed.
        
        This is the main governance entry point — called after every agent response.
        
        Args:
            session_id: Session UUID
            customer_id: Customer ID
            customer_message: Original customer message
            agent_response: Agent's generated response
            agent_path: Which agent handled it
            routing_confidence: Confidence score from router
            tools_called: List of tool names used
            tool_results: Results from tool calls
            latency_ms: Response latency in milliseconds
        
        Returns:
            Dict with: should_escalate, evaluator_result, audit_id
        """
        # Step 1: Evaluate the response
        eval_result = self.evaluator.evaluate(
            response=agent_response,
            customer_message=customer_message,
            tool_results=tool_results,
            agent_path=agent_path,
        )

        # Step 2: Determine if escalation is needed
        should_escalate = False
        escalation_reasons = []

        if eval_result.score < self.evaluator.min_score:
            should_escalate = True
            escalation_reasons.append(
                f"Evaluator score {eval_result.score:.2f} < {self.evaluator.min_score}"
            )

        # Check for violations specifically
        if eval_result.violations:
            should_escalate = True
            for v in eval_result.violations:
                escalation_reasons.append(f"Violation: {v}")

        # Step 3: Log to audit trail
        audit_id = self._log_audit(
            session_id=session_id,
            customer_id=customer_id,
            agent_path=agent_path,
            routing_confidence=routing_confidence,
            tools_called=tools_called,
            tool_results=tool_results,
            generated_response=agent_response,
            evaluator_score=eval_result.score,
            evaluator_flags=eval_result.flags,
            escalated=should_escalate,
            escalation_reason="; ".join(escalation_reasons) if escalation_reasons else None,
            latency_ms=latency_ms,
        )

        # Step 4: If escalated, add to escalation queue
        escalation_info = None
        if should_escalate:
            priority = (
                "high" if "violation" in str(escalation_reasons).lower()
                else "medium"
            )
            escalation_info = self._create_escalation_entry(
                session_id=session_id,
                customer_id=customer_id,
                reason="; ".join(escalation_reasons),
                priority=priority,
                agent_response=agent_response,
            )

        logger.info(
            f"Guardrails: audit_id={audit_id}, "
            f"score={eval_result.score:.2f}, "
            f"escalated={should_escalate}"
        )

        return {
            "should_escalate": should_escalate,
            "escalation_reasons": escalation_reasons,
            "evaluator_result": eval_result.to_dict(),
            "audit_id": audit_id,
            "escalation_info": escalation_info,
        }

    def _log_audit(
        self,
        session_id: str,
        customer_id: Optional[int],
        agent_path: str,
        routing_confidence: float,
        tools_called: List[str],
        tool_results: Dict[str, Any],
        generated_response: str,
        evaluator_score: float,
        evaluator_flags: List[str],
        escalated: bool,
        escalation_reason: Optional[str],
        latency_ms: int,
        cost_estimate: float = 0.0,
    ) -> int:
        """Log interaction to audit_log table."""
        try:
            return self.db.log_audit(
                session_id=session_id,
                customer_id=customer_id,
                agent_path=agent_path,
                routing_confidence=routing_confidence,
                tools_called=tools_called,
                tool_results=tool_results,
                generated_response=generated_response,
                evaluator_score=evaluator_score,
                evaluator_flags=evaluator_flags,
                escalated=escalated,
                escalation_reason=escalation_reason,
                cost_estimate=cost_estimate,
                latency_ms=latency_ms,
            )
        except Exception as e:
            logger.error(f"Failed to write audit log: {e}")
            return -1

    def _create_escalation_entry(
        self,
        session_id: str,
        customer_id: Optional[int],
        reason: str,
        priority: str,
        agent_response: str,
    ) -> Optional[Dict]:
        """Create an entry in the escalation queue."""
        try:
            conn = self.db.get_connection()
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO escalation_queue 
                    (session_id, customer_id, reason, priority, agent_proposed_response, status)
                    VALUES (%s, %s, %s, %s, %s, 'pending')
                    RETURNING id
                    """,
                    (session_id, customer_id, reason, priority, agent_response),
                )
                conn.commit()
                ticket_id = cur.fetchone()[0]
            self.db.put_connection(conn)

            return {
                "ticket_id": ticket_id,
                "priority": priority,
                "reason": reason,
                "status": "pending",
            }
        except Exception as e:
            logger.error(f"Failed to create escalation entry: {e}")
            return None

    def get_escalation_queue(
        self, status: str = "pending", limit: int = 50
    ) -> List[Dict]:
        """Retrieve items from the escalation queue."""
        query = """
        SELECT eq.*, c.name as customer_name, c.email as customer_email
        FROM escalation_queue eq
        LEFT JOIN customers c ON eq.customer_id = c.id
        WHERE eq.status = %s
        ORDER BY 
            CASE eq.priority 
                WHEN 'high' THEN 1 
                WHEN 'medium' THEN 2 
                WHEN 'low' THEN 3 
            END,
            eq.created_at ASC
        LIMIT %s
        """
        return self.db.execute_query(query, (status, limit)) or []

    def resolve_escalation(
        self,
        ticket_id: int,
        action: str,  # 'approved', 'modified', 'rejected'
        reviewer_id: int = 1,
        final_response: Optional[str] = None,
    ) -> Dict:
        """Resolve an escalation ticket (human review)."""
        try:
            conn = self.db.get_connection()
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE escalation_queue
                    SET status = 'resolved',
                        reviewer_id = %s,
                        reviewed_at = NOW(),
                        final_response = COALESCE(%s, agent_proposed_response),
                        resolved_at = NOW()
                    WHERE id = %s
                    RETURNING id
                    """,
                    (reviewer_id, final_response, ticket_id),
                )
                conn.commit()
                updated = cur.fetchone()
            self.db.put_connection(conn)

            if updated:
                logger.info(f"Escalation {ticket_id} resolved: {action}")
                return {"ticket_id": ticket_id, "action": action, "status": "resolved"}
            return {"error": f"Ticket {ticket_id} not found"}
        except Exception as e:
            logger.error(f"Failed to resolve escalation {ticket_id}: {e}")
            return {"error": str(e)}

    def get_audit_logs(
        self, session_id: Optional[str] = None, limit: int = 100
    ) -> List[Dict]:
        """Retrieve audit logs, optionally filtered by session."""
        if session_id:
            query = """
            SELECT * FROM audit_log 
            WHERE session_id = %s 
            ORDER BY created_at DESC 
            LIMIT %s
            """
            return self.db.execute_query(query, (session_id, limit)) or []
        else:
            query = """
            SELECT * FROM audit_log 
            ORDER BY created_at DESC 
            LIMIT %s
            """
            return self.db.execute_query(query, (limit,)) or []
