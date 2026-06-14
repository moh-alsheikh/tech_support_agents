"""Database utilities for PostgreSQL connections and queries."""
import os
import json
from typing import List, Dict, Any, Optional
import psycopg2
from psycopg2.pool import SimpleConnectionPool
from psycopg2.extras import RealDictCursor, execute_values
import logging

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manager for PostgreSQL connections and common queries."""

    def __init__(
        self,
        host: str = None,
        port: int = None,
        dbname: str = None,
        user: str = None,
        password: str = None,
        pool_size: int = 5,
    ):
        """
        Initialize database connection pool.
        
        Args:
            host: Database host (default: env var DB_HOST or localhost)
            port: Database port (default: env var DB_PORT or 5432)
            dbname: Database name (default: env var DB_NAME)
            user: Database user (default: env var DB_USER)
            password: Database password (default: env var DB_PASSWORD)
            pool_size: Connection pool size
        """
        self.host = host or os.getenv("DB_HOST", "localhost")
        self.port = int(port or os.getenv("DB_PORT", 5432))
        self.dbname = dbname or os.getenv("DB_NAME", "support_agent")
        self.user = user or os.getenv("DB_USER", "agent")
        self.password = password or os.getenv("DB_PASSWORD", "agent_secret")

        try:
            self.conn_pool = SimpleConnectionPool(
                minconn=1,
                maxconn=pool_size,
                host=self.host,
                port=self.port,
                database=self.dbname,
                user=self.user,
                password=self.password,
            )
            logger.info(
                f"Database connection pool created: {self.user}@{self.host}:{self.port}/{self.dbname}"
            )
        except psycopg2.Error as e:
            logger.error(f"Failed to create connection pool: {e}")
            raise

    def get_connection(self):
        """Get a connection from the pool."""
        return self.conn_pool.getconn()

    def put_connection(self, conn):
        """Return a connection to the pool."""
        self.conn_pool.putconn(conn)

    def close_all(self):
        """Close all connections in the pool."""
        self.conn_pool.closeall()

    def execute_query(
        self,
        query: str,
        params: tuple = None,
        fetch_one: bool = False,
        fetch_all: bool = True,
    ) -> Optional[Any]:
        """
        Execute a SELECT query and return results.
        
        Args:
            query: SQL SELECT query
            params: Query parameters
            fetch_one: Return only first row
            fetch_all: Return all rows (default True)
        
        Returns:
            Query results or None
        """
        conn = self.get_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, params or ())
                if fetch_one:
                    return cur.fetchone()
                if fetch_all:
                    return cur.fetchall()
                return None
        except psycopg2.Error as e:
            logger.error(f"Query execution error: {e}")
            raise
        finally:
            self.put_connection(conn)

    def execute_update(
        self, query: str, params: tuple = None
    ) -> int:
        """
        Execute an INSERT/UPDATE/DELETE query.
        
        Args:
            query: SQL INSERT/UPDATE/DELETE query
            params: Query parameters
        
        Returns:
            Number of rows affected
        """
        conn = self.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(query, params or ())
                conn.commit()
                return cur.rowcount
        except psycopg2.Error as e:
            conn.rollback()
            logger.error(f"Update execution error: {e}")
            raise
        finally:
            self.put_connection(conn)

    def fetch_customer(self, customer_id: int) -> Optional[Dict]:
        """Fetch customer by ID."""
        query = "SELECT * FROM customers WHERE id = %s"
        return self.execute_query(query, (customer_id,), fetch_one=True)

    def fetch_order(self, order_id: str) -> Optional[Dict]:
        """Fetch order by order_id (string, e.g., 'ORD-001')."""
        query = "SELECT * FROM orders WHERE order_id = %s"
        return self.execute_query(query, (order_id,), fetch_one=True)

    def fetch_shipping_status(self, order_id_int: int) -> Optional[Dict]:
        """Fetch shipping status by order ID (database ID)."""
        query = "SELECT * FROM shipping_status WHERE order_id = %s"
        return self.execute_query(query, (order_id_int,), fetch_one=True)

    def fetch_refund_policies(self) -> List[Dict]:
        """Fetch all refund policies."""
        query = "SELECT * FROM refund_policies WHERE eligible = TRUE"
        return self.execute_query(query)

    def store_conversation(
        self,
        session_id: str,
        customer_id: Optional[int],
        role: str,
        content: str,
        agent_path: Optional[str] = None,
        tools_used: Optional[List[str]] = None,
    ) -> int:
        """
        Store a message in conversation history.
        
        Args:
            session_id: Unique session identifier (UUID)
            customer_id: Customer ID
            role: 'customer', 'agent', or 'system'
            content: Message content
            agent_path: Which agent handled it ('reactive', 'deliberative', 'human')
            tools_used: List of tools used
        
        Returns:
            Row ID of inserted conversation
        """
        query = """
        INSERT INTO conversation_history 
        (session_id, customer_id, role, content, agent_path, tools_used)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """
        conn = self.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        session_id,
                        customer_id,
                        role,
                        content,
                        agent_path,
                        tools_used or [],
                    ),
                )
                conn.commit()
                return cur.fetchone()[0]
        except psycopg2.Error as e:
            conn.rollback()
            logger.error(f"Failed to store conversation: {e}")
            raise
        finally:
            self.put_connection(conn)

    def log_audit(
        self,
        session_id: str,
        customer_id: Optional[int],
        agent_path: str,
        routing_confidence: float,
        tools_called: List[str],
        tool_results: Dict,
        generated_response: str,
        evaluator_score: float,
        evaluator_flags: List[str],
        escalated: bool = False,
        escalation_reason: Optional[str] = None,
        cost_estimate: float = 0.0,
        latency_ms: int = 0,
    ) -> int:
        """Log an interaction to audit_log."""
        query = """
        INSERT INTO audit_log 
        (session_id, customer_id, agent_path, routing_confidence, tools_called, 
         tool_results, generated_response, evaluator_score, evaluator_flags, 
         escalated, escalation_reason, cost_estimate, latency_ms)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """
        conn = self.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        session_id,
                        customer_id,
                        agent_path,
                        routing_confidence,
                        tools_called or [],
                        json.dumps(tool_results),
                        generated_response,
                        evaluator_score,
                        evaluator_flags or [],
                        escalated,
                        escalation_reason,
                        cost_estimate,
                        latency_ms,
                    ),
                )
                conn.commit()
                return cur.fetchone()[0]
        except psycopg2.Error as e:
            conn.rollback()
            logger.error(f"Failed to log audit: {e}")
            raise
        finally:
            self.put_connection(conn)
