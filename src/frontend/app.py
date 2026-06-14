"""Gradio Frontend — Customer chat and Admin dashboard.

Implements §11 of the plan:
- Customer tab: chat interface with real-time agent responses
- Admin tab: escalation queue management, monitoring dashboard,
  conversation history browser with session replay
"""
import uuid
import time
import logging
from datetime import datetime
from typing import Dict, Any

import gradio as gr

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# Global references (set by main.py)
_orchestrator = None
_guardrails = None
_db_manager = None

APP_CSS = """
.app-title { margin-bottom: 0.25rem; }
.admin-actions button { min-width: 7rem; }
textarea[readonly] { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.metric-row { gap: 0.75rem; }
"""

PAGE_SIZE = 10


def refresh_label(label: str) -> str:
    """Return a compact last-refresh label."""
    return f"{label} refreshed at {datetime.now().strftime('%H:%M:%S')}"


def parse_page(page: str) -> int:
    """Parse user page input safely."""
    try:
        return max(1, int(page or 1))
    except (TypeError, ValueError):
        return 1


def init_frontend(orchestrator, guardrails, db_manager):
    """Initialize frontend with backend components."""
    global _orchestrator, _guardrails, _db_manager
    _orchestrator = orchestrator
    _guardrails = guardrails
    _db_manager = db_manager
    logger.info("Frontend initialized")


# ===================== CUSTOMER CHAT =====================

def process_customer_message(
    message: str,
    history: list,
    session_id: str,
    customer_id: str,
):
    """Process a customer message through the hybrid orchestrator."""
    if not message.strip():
        return history, session_id, history

    if not _orchestrator:
        history.append({"role": "assistant", "content": "⚠️ System not initialized. Please check server logs."})
        return history, session_id, history

    # Parse customer ID
    cid = int(customer_id) if customer_id and customer_id.isdigit() else None

    try:
        start = time.time()
        active_session_id = session_id or str(uuid.uuid4())
        result = _orchestrator.process(
            customer_message=message,
            session_id=active_session_id,
            customer_id=cid,
        )
        session_id = active_session_id

        # Add user message
        history.append({"role": "user", "content": message})

        # Build agent response with metadata
        agent_response = result.get("response", "Sorry, I couldn't process that.")
        agent_path = result.get("agent_path", "unknown")
        confidence = result.get("confidence", 0)
        tools_used = result.get("tools_used", [])
        escalated = result.get("escalated", False)
        lat = result.get("latency_ms", 0)

        # Add metadata footer
        footer_parts = [f"⏱️ {lat}ms | 🧠 {agent_path}"]
        if tools_used:
            footer_parts.append(f"🔧 {', '.join(tools_used)}")
        if escalated:
            footer_parts.append("🚨 Escalated")
        if confidence > 0:
            footer_parts.append(f"📊 confidence: {confidence:.0%}")

        full_response = agent_response + f"\n\n---\n*{' | '.join(footer_parts)}*"

        history.append({"role": "assistant", "content": full_response})

        # Run guardrails evaluation in background (doesn't block response)
        if _guardrails:
            try:
                _guardrails.audit_and_guard(
                    session_id=active_session_id,
                    customer_id=cid,
                    customer_message=message,
                    agent_response=agent_response,
                    agent_path=agent_path,
                    routing_confidence=confidence,
                    tools_called=tools_used,
                    tool_results=result.get("tool_results", {}),
                    latency_ms=lat,
                )
            except Exception as e:
                logger.error(f"Guardrails audit failed: {e}")

    except Exception as e:
        logger.error(f"Chat error: {e}")
        history.append({"role": "user", "content": message})
        history.append({
            "role": "assistant",
            "content": f"❌ An error occurred: {str(e)}\n\nPlease try again or contact system administrator."
        })

    return history, session_id, history


def clear_chat():
    """Reset the chat and generate new session."""
    return [], str(uuid.uuid4()), []


# ===================== ADMIN DASHBOARD =====================

def get_escalation_queue(status: str = "pending", page: str = "1"):
    """Fetch pending escalations for admin review."""
    if not _guardrails:
        return [["N/A", "N/A", "N/A", "System not initialized", "N/A", "N/A"]], "Queue unavailable."

    try:
        page_num = parse_page(page)
        offset = (page_num - 1) * PAGE_SIZE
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
                ELSE 4
            END,
            eq.created_at DESC
        LIMIT %s OFFSET %s
        """
        items = _db_manager.execute_query(query, (status, PAGE_SIZE, offset)) or []
        total = _db_manager.execute_query(
            "SELECT COUNT(*) AS c FROM escalation_queue WHERE status = %s",
            (status,),
            fetch_one=True,
        )
        total_count = total["c"] if total else 0
        if not items:
            return [["No escalations", "", "", "", "", ""]], refresh_label(
                f"{status.title()} queue page {page_num} of {max(1, ((total_count - 1) // PAGE_SIZE) + 1)}"
            )

        rows = []
        for item in items:
            proposed = item.get("agent_proposed_response") or ""
            reason = item.get("reason") or ""
            rows.append([
                str(item.get("id", "")),
                item.get("priority", "").upper(),
                item.get("customer_name") or str(item.get("customer_id", "")),
                reason[:80],
                str(item.get("created_at", ""))[:19],
                proposed[:120] + ("..." if len(proposed) > 120 else ""),
            ])
        total_pages = max(1, ((total_count - 1) // PAGE_SIZE) + 1)
        return rows, refresh_label(
            f"{status.title()} queue page {page_num} of {total_pages}"
        )
    except Exception as e:
        return [["Error", str(e), "", "", "", ""]], f"Queue error: {e}"


def resolve_escalation(ticket_id: str, action: str):
    """Resolve an escalation from admin panel."""
    if not _guardrails:
        return "❌ System not initialized"

    try:
        tid = int(ticket_id)
        result = _guardrails.resolve_escalation(
            ticket_id=tid,
            action=action,
        )
        if "error" in result:
            return f"❌ {result['error']}"
        return f"✅ Ticket #{tid} {action} successfully"
    except ValueError:
        return "❌ Invalid ticket ID"
    except Exception as e:
        return f"❌ Error: {str(e)}"


def resolve_escalation_and_refresh(
    ticket_id: str,
    action: str,
    status: str = "pending",
    page: str = "1",
):
    """Resolve a ticket and return the updated queue table."""
    result = resolve_escalation(ticket_id, action)
    rows, label = get_escalation_queue(status=status, page=page)
    return result, rows, label


def get_ticket_detail(ticket_id: str) -> str:
    """Fetch a compact ticket detail view."""
    if not _db_manager:
        return "No database connection."
    try:
        tid = int(ticket_id)
    except (TypeError, ValueError):
        return "Enter a valid ticket ID."

    query = """
    SELECT eq.*, c.name as customer_name, c.email as customer_email
    FROM escalation_queue eq
    LEFT JOIN customers c ON eq.customer_id = c.id
    WHERE eq.id = %s
    """
    row = _db_manager.execute_query(query, (tid,), fetch_one=True)
    if not row:
        return f"Ticket {tid} not found."

    return "\n".join([
        f"Ticket: #{row.get('id')}",
        f"Status: {row.get('status')}",
        f"Priority: {row.get('priority')}",
        f"Customer: {row.get('customer_name') or row.get('customer_id')}",
        f"Email: {row.get('customer_email') or 'N/A'}",
        f"Created: {row.get('created_at')}",
        "",
        "Reason:",
        row.get("reason") or "N/A",
        "",
        "Proposed Response:",
        row.get("agent_proposed_response") or "N/A",
        "",
        "Final Response:",
        row.get("final_response") or "N/A",
    ])


def get_recent_sessions(page: str = "1"):
    """Get recent conversation sessions for browsing."""
    if not _db_manager:
        return [["N/A", "N/A", "N/A", "No database connection"]], "Sessions unavailable."

    try:
        page_num = parse_page(page)
        offset = (page_num - 1) * PAGE_SIZE
        query = """
        SELECT DISTINCT session_id::text, 
               COUNT(*) as msg_count,
               MAX(created_at) as last_activity,
               STRING_AGG(DISTINCT agent_path, ', ') as agents_used
        FROM conversation_history
        GROUP BY session_id
        ORDER BY last_activity DESC
        LIMIT %s OFFSET %s
        """
        results = _db_manager.execute_query(query, (PAGE_SIZE, offset))
        total = _db_manager.execute_query(
            "SELECT COUNT(DISTINCT session_id) AS c FROM conversation_history",
            fetch_one=True,
        )
        total_count = total["c"] if total else 0
        if not results:
            return [["No conversations yet", "", "", ""]], refresh_label(
                f"Sessions page {page_num}"
            )

        rows = []
        for r in results:
            agents = r.get("agents_used") or ""
            rows.append([
                r.get("session_id", "")[:8] + "...",
                str(r.get("msg_count", 0)),
                str(r.get("last_activity", ""))[:19],
                agents,
            ])
        total_pages = max(1, ((total_count - 1) // PAGE_SIZE) + 1)
        return rows, refresh_label(f"Sessions page {page_num} of {total_pages}")
    except Exception as e:
        return [["Error", str(e), "", ""]], f"Sessions error: {e}"


def get_session_detail(session_id_short: str):
    """Get full conversation for a session."""
    if not _db_manager:
        return "No database connection."

    try:
        query = """
        SELECT role, content, agent_path, created_at
        FROM conversation_history
        WHERE session_id::text LIKE %s
        ORDER BY created_at ASC
        """
        # Find full session ID
        find_query = """
        SELECT session_id::text as sid, MAX(created_at) as last_activity
        FROM conversation_history
        WHERE session_id::text LIKE %s
        GROUP BY session_id
        ORDER BY last_activity DESC
        LIMIT 1
        """
        found = _db_manager.execute_query(find_query, (f"%{session_id_short}%",))
        if not found:
            return "Session not found."

        full_sid = found[0]["sid"]
        results = _db_manager.execute_query(query, (full_sid,))
        if not results:
            return "No messages found."

        lines = []
        for msg in results:
            role = msg.get("role", "?").upper()
            content = msg.get("content", "")
            agent = msg.get("agent_path", "?")
            time_str = str(msg.get("created_at", ""))[:19]
            lines.append(f"[{time_str}] {role} ({agent}): {content}\n")

        return "\n".join(lines)
    except Exception as e:
        return f"Error: {str(e)}"


def refresh_queue(status: str, page: str):
    """UI adapter for queue refresh."""
    return get_escalation_queue(status=status, page=page)


def refresh_sessions(page: str):
    """UI adapter for session refresh."""
    return get_recent_sessions(page=page)


def get_stats():
    """Get monitoring dashboard statistics."""
    if not _db_manager:
        return "## Monitoring Dashboard\n\n⚠️ Database not connected.", {}

    try:
        metrics = _db_manager.execute_query("""
            SELECT
                (SELECT COUNT(*) FROM conversation_history) AS total_msgs,
                (SELECT COUNT(*) FROM escalation_queue) AS escalation_count,
                (SELECT COUNT(*) FROM escalation_queue WHERE status = 'pending') AS pending_count,
                (SELECT AVG(evaluator_score) FROM audit_log WHERE evaluator_score > 0) AS avg_score
        """)
        total_msgs = metrics[0]["total_msgs"] if metrics else 0

        # By agent path
        by_agent = _db_manager.execute_query("""
            SELECT agent_path, COUNT(*) as c
            FROM conversation_history
            WHERE agent_path IS NOT NULL
            GROUP BY agent_path
        """)

        escalation_count = metrics[0]["escalation_count"] if metrics else 0
        pending_count = metrics[0]["pending_count"] if metrics else 0
        avg_value = metrics[0]["avg_score"] if metrics else None
        avg_display = f"{float(avg_value):.2%}" if avg_value is not None else "N/A"

        md = f"""## 📊 Monitoring Dashboard

| Metric | Value |
|--------|-------|
| **Total Messages** | {total_msgs} |
| **Escalation Tickets** | {escalation_count} |
| **Pending Reviews** | {pending_count} |
| **Avg Evaluator Score** | {avg_display} |
"""

        if by_agent:
            md += "\n### By Agent Path\n"
            for row in by_agent:
                path = row.get("agent_path", "unknown")
                count = row.get("c", 0)
                pct = (count / total_msgs * 100) if total_msgs else 0
                md += f"- **{path}**: {count} messages ({pct:.1f}%)\n"

        return md, {}
    except Exception as e:
        return f"## ⚠️ Error loading stats\n\n```\n{str(e)}\n```", {}


def get_stats_cards():
    """Return stats as compact values for metric cards plus details."""
    md, _ = get_stats()
    if not _db_manager or md.startswith("## ⚠️"):
        return "N/A", "N/A", "N/A", "N/A", md, refresh_label("Stats")

    metrics = _db_manager.execute_query("""
        SELECT
            (SELECT COUNT(*) FROM conversation_history) AS total_msgs,
            (SELECT COUNT(*) FROM escalation_queue) AS escalation_count,
            (SELECT COUNT(*) FROM escalation_queue WHERE status = 'pending') AS pending_count,
            (SELECT AVG(evaluator_score) FROM audit_log WHERE evaluator_score > 0) AS avg_score
    """)
    row = metrics[0] if metrics else {}
    avg_score = row.get("avg_score")
    avg_display = f"{float(avg_score):.1%}" if avg_score is not None else "N/A"
    return (
        str(row.get("total_msgs", 0)),
        str(row.get("escalation_count", 0)),
        str(row.get("pending_count", 0)),
        avg_display,
        md,
        refresh_label("Stats"),
    )


# ===================== BUILD UI =====================

def build_ui():
    """Build and return the Gradio UI."""
    
    with gr.Blocks(title="Tech Support AI Agent") as demo:
        gr.Markdown(
            """
            # 🤖 Tech Support AI Agent
            ### Hybrid Agent System — Reactive + Deliberative + Human Escalation
            """
        )

        with gr.Tabs():
            # ===== CUSTOMER TAB =====
            with gr.Tab("💬 Customer Chat"):
                with gr.Row():
                    with gr.Column(scale=3):
                        chatbot = gr.Chatbot(
                            label="Support Chat",
                            height=500,
                        )

                        with gr.Row():
                            msg_input = gr.Textbox(
                                placeholder="Type your message here... (e.g., 'Where is my order ORD-003?')",
                                label="Your Message",
                                scale=9,
                                container=False,
                            )
                            send_btn = gr.Button("Send", variant="primary", scale=1)

                    with gr.Column(scale=1):
                        gr.Markdown("### Session Info")
                        session_state = gr.Textbox(
                            value=str(uuid.uuid4()),
                            label="Session ID",
                            interactive=False,
                        )
                        customer_id_input = gr.Textbox(
                            value="1",
                            label="Customer ID",
                            placeholder="e.g., 1",
                        )

                        gr.Markdown("### Quick Test Messages")
                        gr.Examples(
                            examples=[
                                "I forgot my password, help!",
                                "Where is my order ORD-003?",
                                "What's your refund policy for delayed orders?",
                                "My order ORD-007 was lost, I want a full refund NOW!",
                                "كيف يمكنني استرداد طلبي المتأخر؟",
                            ],
                            inputs=msg_input,
                            label="Try these examples",
                        )

                        clear_btn = gr.Button("🗑️ New Session", variant="secondary")

                # Wire up chat
                chat_state = gr.State([])

                send_btn.click(
                    fn=process_customer_message,
                    inputs=[msg_input, chat_state, session_state, customer_id_input],
                    outputs=[chatbot, session_state, chat_state],
                    queue=True,
                ).then(lambda: "", outputs=[msg_input], queue=False)

                msg_input.submit(
                    fn=process_customer_message,
                    inputs=[msg_input, chat_state, session_state, customer_id_input],
                    outputs=[chatbot, session_state, chat_state],
                    queue=True,
                ).then(lambda: "", outputs=[msg_input], queue=False)

                clear_btn.click(
                    fn=clear_chat,
                    outputs=[chatbot, session_state, chat_state],
                    queue=False,
                )

            # ===== ADMIN TAB =====
            with gr.Tab("🔧 Admin Dashboard"):
                with gr.Tabs():
                    # Escalation Queue
                    with gr.Tab("🚨 Escalation Queue"):
                        gr.Markdown("### Pending Escalations — Requires Human Review")

                        with gr.Row():
                            esc_status = gr.Dropdown(
                                choices=["pending", "resolved", "rejected", "in_review"],
                                value="pending",
                                label="Status",
                                scale=2,
                            )
                            esc_page = gr.Number(
                                value=1,
                                precision=0,
                                minimum=1,
                                label="Page",
                                scale=1,
                            )
                            esc_refresh = gr.Button("Refresh Queue", variant="secondary", scale=1)

                        esc_refresh_label = gr.Markdown("Queue not loaded yet.")
                        esc_table = gr.Dataframe(
                            headers=["ID", "Priority", "Customer", "Reason", "Created", "Proposed Response"],
                            value=[],
                            interactive=False,
                            wrap=True,
                        )

                        with gr.Row(elem_classes=["admin-actions"]):
                            esc_id_input = gr.Textbox(label="Ticket ID", scale=2)
                            esc_view = gr.Button("View", variant="secondary", scale=1)
                            esc_approve = gr.Button("Approve", variant="primary", scale=1)
                            esc_reject = gr.Button("Reject", variant="stop", scale=1)

                        esc_result = gr.Textbox(label="Result", interactive=False)
                        esc_detail = gr.Textbox(
                            label="Ticket Detail",
                            lines=12,
                            max_lines=18,
                            interactive=False,
                        )

                        esc_refresh.click(
                            fn=refresh_queue,
                            inputs=[esc_status, esc_page],
                            outputs=[esc_table, esc_refresh_label],
                            queue=False,
                        )
                        esc_status.change(
                            fn=refresh_queue,
                            inputs=[esc_status, esc_page],
                            outputs=[esc_table, esc_refresh_label],
                            queue=False,
                        )
                        esc_view.click(
                            fn=get_ticket_detail,
                            inputs=[esc_id_input],
                            outputs=[esc_detail],
                            queue=False,
                        )
                        esc_approve.click(
                            fn=lambda tid, status, page: resolve_escalation_and_refresh(
                                tid, "approved", status, page
                            ),
                            inputs=[esc_id_input, esc_status, esc_page],
                            outputs=[esc_result, esc_table, esc_refresh_label],
                            queue=False,
                        )
                        esc_reject.click(
                            fn=lambda tid, status, page: resolve_escalation_and_refresh(
                                tid, "rejected", status, page
                            ),
                            inputs=[esc_id_input, esc_status, esc_page],
                            outputs=[esc_result, esc_table, esc_refresh_label],
                            queue=False,
                        )

                    # Monitoring Dashboard
                    with gr.Tab("📊 Monitoring"):
                        stats_refresh = gr.Button("Refresh Stats", variant="secondary")
                        stats_refresh_label = gr.Markdown("Stats not loaded yet.")
                        with gr.Row(elem_classes=["metric-row"]):
                            total_msgs_box = gr.Textbox(label="Messages", interactive=False)
                            total_esc_box = gr.Textbox(label="Tickets", interactive=False)
                            pending_esc_box = gr.Textbox(label="Pending", interactive=False)
                            avg_score_box = gr.Textbox(label="Avg Score", interactive=False)
                        stats_md = gr.Markdown("Click Refresh Stats to load monitoring data.")
                        stats_refresh.click(
                            fn=get_stats_cards,
                            outputs=[
                                total_msgs_box,
                                total_esc_box,
                                pending_esc_box,
                                avg_score_box,
                                stats_md,
                                stats_refresh_label,
                            ],
                            queue=False,
                        )

                    # Conversation Browser
                    with gr.Tab("📜 Conversation History"):
                        gr.Markdown("### Recent Sessions")

                        with gr.Row():
                            sessions_page = gr.Number(
                                value=1,
                                precision=0,
                                minimum=1,
                                label="Page",
                                scale=1,
                            )
                            sessions_refresh = gr.Button("Refresh Sessions", variant="secondary", scale=1)
                        sessions_refresh_label = gr.Markdown("Sessions not loaded yet.")
                        sessions_table = gr.Dataframe(
                            headers=["Session", "Messages", "Last Activity", "Agents"],
                            value=[],
                            interactive=False,
                        )

                        with gr.Row():
                            session_input = gr.Textbox(
                                label="Session ID (first 8 chars)",
                                placeholder="e.g., a1b2c3d4",
                            )
                            view_btn = gr.Button("🔍 View Session", variant="secondary")

                        session_detail = gr.Textbox(
                            label="Conversation Replay",
                            lines=20,
                            max_lines=40,
                            interactive=False,
                        )

                        view_btn.click(
                            fn=get_session_detail,
                            inputs=[session_input],
                            outputs=[session_detail],
                            queue=False,
                        )

                        sessions_refresh.click(
                            fn=refresh_sessions,
                            inputs=[sessions_page],
                            outputs=[sessions_table, sessions_refresh_label],
                            queue=False,
                        )

        demo.load(
            fn=lambda: (
                *get_escalation_queue(),
                *get_recent_sessions(),
                *get_stats_cards(),
            ),
            outputs=[
                esc_table,
                esc_refresh_label,
                sessions_table,
                sessions_refresh_label,
                total_msgs_box,
                total_esc_box,
                pending_esc_box,
                avg_score_box,
                stats_md,
                stats_refresh_label,
            ],
            queue=False,
        )

    return demo.queue(default_concurrency_limit=4, max_size=32)


if __name__ == "__main__":
    demo = build_ui()
    demo.launch(
        server_name="0.0.0.0",
        server_port=7860,
        share=False,
        css=APP_CSS,
    )
