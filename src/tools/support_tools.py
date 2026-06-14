"""LangChain tools for the support agents to interact with data."""
import logging
from typing import Optional
import uuid
from pydantic import BaseModel, Field
from langchain_core.tools import tool
from src.db.database import DatabaseManager
from src.memory.memory_manager import MemoryManager

logger = logging.getLogger(__name__)


class OrderIdInput(BaseModel):
    order_id: str = Field(
        description="The order ID to look up, e.g., 'ORD-12345'"
    )


class RefundPolicyInput(BaseModel):
    order_id: str = Field(
        description="The order ID to check refund eligibility for"
    )
    reason: str = Field(
        description="Reason for refund: delayed, damaged, wrong_item, not_as_described, lost, change_of_mind"
    )


class KnowledgeBaseInput(BaseModel):
    query: str = Field(
        description="Search query for policies, FAQs, or troubleshooting guides"
    )
    language: Optional[str] = Field(
        default=None,
        description="Language filter: 'ar' for Arabic, 'en' for English, None for all"
    )


class TicketInput(BaseModel):
    customer_id: int = Field(description="Customer ID")
    issue_type: str = Field(
        description="Type of issue: refund_request, escalation, complaint, etc."
    )
    priority: str = Field(
        description="Priority level: high, medium, low"
    )
    summary: str = Field(
        description="Brief summary of the issue"
    )


# Global tool instances (initialized in main)
_db_manager: Optional[DatabaseManager] = None
_memory_manager: Optional[MemoryManager] = None


def init_tools(db_manager: DatabaseManager, memory_manager: MemoryManager):
    """Initialize tools with database and memory managers."""
    global _db_manager, _memory_manager
    _db_manager = db_manager
    _memory_manager = memory_manager
    logger.info("Support tools initialized")


# ======================== TOOLS ========================


@tool("get_order_details", args_schema=OrderIdInput)
def get_order_details(order_id: str) -> dict:
    """
    Retrieve full order details including items, amount, date, and current status.
    
    Use this whenever a customer mentions an order ID or asks about their order.
    Returns order information from the database.
    
    Args:
        order_id: The order ID (e.g., 'ORD-12345')
    
    Returns:
        Dictionary with order details including: order_id, customer_id, status, 
        amount, currency, order_date
    """
    if not _db_manager:
        return {"error": "Database manager not initialized"}

    try:
        order = _db_manager.fetch_order(order_id)
        if not order:
            return {
                "error": f"Order {order_id} not found",
                "order_id": order_id
            }

        logger.info(f"Retrieved order details: {order_id}")
        return {
            "order_id": order.get("order_id"),
            "status": order.get("status"),
            "amount": float(order.get("amount", 0)),
            "currency": order.get("currency", "USD"),
            "order_date": str(order.get("order_date")),
            "customer_id": order.get("customer_id"),
        }
    except Exception as e:
        logger.error(f"Error fetching order {order_id}: {e}")
        return {"error": str(e), "order_id": order_id}


@tool("get_shipping_status", args_schema=OrderIdInput)
def get_shipping_status(order_id: str) -> dict:
    """
    Retrieve current shipping/tracking status for an order.
    
    Returns carrier name, tracking number, current status (in_transit/delivered/delayed/lost),
    last update timestamp, and estimated delivery date.
    
    Args:
        order_id: The order ID (e.g., 'ORD-12345')
    
    Returns:
        Dictionary with shipping details including: carrier, tracking_number, status,
        last_update, estimated_delivery
    """
    if not _db_manager:
        return {"error": "Database manager not initialized"}

    try:
        # First, fetch the order to get its database ID
        order = _db_manager.fetch_order(order_id)
        if not order:
            return {"error": f"Order {order_id} not found"}

        # Then fetch shipping status
        shipping = _db_manager.fetch_shipping_status(order["id"])
        if not shipping:
            return {
                "error": f"Shipping info not found for order {order_id}",
                "order_id": order_id
            }

        logger.info(f"Retrieved shipping status: {order_id}")
        return {
            "order_id": order_id,
            "carrier": shipping.get("carrier"),
            "tracking_number": shipping.get("tracking_number"),
            "status": shipping.get("status"),
            "last_update": str(shipping.get("last_update")),
            "estimated_delivery": str(shipping.get("estimated_delivery")),
        }
    except Exception as e:
        logger.error(f"Error fetching shipping status for {order_id}: {e}")
        return {"error": str(e), "order_id": order_id}


@tool("check_refund_policy", args_schema=RefundPolicyInput)
def check_refund_policy(order_id: str, reason: str) -> dict:
    """
    Check if an order is eligible for a refund based on company policies.
    
    Returns eligibility (true/false), maximum refund amount, conditions, and policy reference.
    
    CRITICAL: Never promise a refund without calling this tool first.
    
    Args:
        order_id: The order ID
        reason: Reason for refund (delayed, damaged, wrong_item, not_as_described, lost, change_of_mind)
    
    Returns:
        Dictionary with eligibility, max_amount, conditions, and policy reference
    """
    if not _db_manager:
        return {"error": "Database manager not initialized"}

    try:
        order = _db_manager.fetch_order(order_id)
        if not order:
            return {"error": f"Order {order_id} not found"}

        # Map reason to policy condition
        reason_map = {
            "delayed": "delay_over_3_days",
            "damaged": "damaged_on_arrival",
            "wrong_item": "wrong_item_received",
            "not_as_described": "not_as_described",
            "lost": "lost_in_shipping",
            "change_of_mind": "change_of_mind",
        }

        policy_condition = reason_map.get(reason, "change_of_mind")

        # Fetch policies
        policies = _db_manager.fetch_refund_policies()
        policy = next(
            (p for p in policies if p.get("condition_name") == policy_condition),
            None
        )

        if not policy:
            return {
                "order_id": order_id,
                "reason": reason,
                "eligible": False,
                "message": f"No policy found for reason: {reason}"
            }

        logger.info(f"Checked refund policy for {order_id}: {reason}")
        return {
            "order_id": order_id,
            "reason": reason,
            "eligible": policy.get("eligible", False),
            "max_refund_amount": float(policy.get("max_refund_amount") or order.get("amount")),
            "time_window_days": policy.get("time_window_days"),
            "notes": policy.get("notes"),
            "policy_condition": policy_condition,
        }
    except Exception as e:
        logger.error(f"Error checking refund policy for {order_id}: {e}")
        return {"error": str(e), "order_id": order_id}


@tool("search_knowledge_base", args_schema=KnowledgeBaseInput)
def search_knowledge_base(query: str, language: Optional[str] = None) -> dict:
    """
    Search the company's knowledge base for policies, FAQs, and troubleshooting guides.
    
    Use this for policy questions, general support information, and when you need
    to verify details about company procedures.
    
    Args:
        query: Search query (can be in Arabic or English)
        language: Language filter ('ar' for Arabic, 'en' for English, or None for all)
    
    Returns:
        Dictionary with search results including matched chunks and sources
    """
    if not _memory_manager:
        return {"error": "Memory manager not initialized"}

    try:
        results = _memory_manager.search_knowledge_base(
            query_text=query, top_k=5, language=language
        )

        if not results:
            return {
                "query": query,
                "results": [],
                "message": "No matching knowledge base entries found"
            }

        logger.info(f"Knowledge base search: {query} ({len(results)} results)")
        return {
            "query": query,
            "results": [
                {
                    "chunk_text": r.get("chunk_text"),
                    "source": r.get("source"),
                    "language": r.get("language"),
                    "similarity": float(r.get("similarity", 0)),
                }
                for r in results
            ],
            "total_results": len(results),
        }
    except Exception as e:
        logger.error(f"Error searching knowledge base: {e}")
        return {"error": str(e), "query": query}


@tool("create_support_ticket", args_schema=TicketInput)
def create_support_ticket(
    customer_id: int,
    issue_type: str,
    priority: str,
    summary: str
) -> dict:
    """
    Create an escalated support ticket for human review and follow-up.
    
    Use this when:
    - Refund amount exceeds policy limits
    - Customer is very angry or legal concerns appear
    - The situation requires human judgment or authority
    - Policy is ambiguous
    
    Args:
        customer_id: Customer ID
        issue_type: Type of issue
        priority: Priority level (high, medium, low)
        summary: Brief summary of the issue
    
    Returns:
        Dictionary with ticket creation result including ticket ID
    """
    if not _db_manager:
        return {"error": "Database manager not initialized"}

    try:
        # Insert into escalation_queue
        query = """
        INSERT INTO escalation_queue 
        (session_id, customer_id, reason, priority, status)
        VALUES (%s, %s, %s, %s, 'pending')
        RETURNING id
        """
        conn = _db_manager.get_connection()
        with conn.cursor() as cur:
            cur.execute(
                query,
                (str(uuid.uuid4()), customer_id, f"{issue_type}: {summary}", priority)
            )
            conn.commit()
            ticket_id = cur.fetchone()[0]

        logger.info(f"Created support ticket {ticket_id} for customer {customer_id}")
        return {
            "ticket_id": ticket_id,
            "customer_id": customer_id,
            "priority": priority,
            "issue_type": issue_type,
            "status": "pending",
            "message": f"Ticket {ticket_id} created and queued for human review"
        }
    except Exception as e:
        logger.error(f"Error creating support ticket: {e}")
        return {"error": str(e)}
    finally:
        if "conn" in locals() and conn:
            _db_manager.put_connection(conn)


# ======================== Tool List ========================

SUPPORT_TOOLS = [
    get_order_details,
    get_shipping_status,
    check_refund_policy,
    search_knowledge_base,
    create_support_ticket,
]
