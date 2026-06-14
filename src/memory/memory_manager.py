"""Memory management system using PostgreSQL + pgvector and Ollama embeddings."""
import os
import uuid
from typing import List, Dict, Any, Optional
import logging
import ollama
from src.db.database import DatabaseManager

logger = logging.getLogger(__name__)


class MemoryManager:
    """
    Unified memory interface over PostgreSQL + pgvector + Ollama.
    
    Implements four memory types:
    - Short-term: conversation buffer (current session)
    - Long-term: customer profiles and preferences
    - Episodic: past events and interactions (vectorized)
    - Knowledge Base: policies and FAQs (RAG via pgvector)
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        ollama_base_url: str = None,
        embedding_model: str = "nomic-embed-text",
        embedding_dims: int = 768,
    ):
        """
        Initialize memory manager.
        
        Args:
            db_manager: DatabaseManager instance
            ollama_base_url: Ollama server URL (default: env or http://localhost:11434)
            embedding_model: Ollama embedding model (default: nomic-embed-text)
            embedding_dims: Embedding dimensions (default: 768 for nomic)
        """
        self.db = db_manager
        self.ollama_base_url = ollama_base_url or os.getenv(
            "OLLAMA_BASE_URL", "http://localhost:11434"
        )
        self.embedding_model = embedding_model
        self.embedding_dims = embedding_dims

        # Set ollama base URL
        ollama.base_url = self.ollama_base_url

        logger.info(
            f"MemoryManager initialized: {embedding_model} @ {self.ollama_base_url}"
        )

    # ======================== Embedding Methods ========================

    def _embed_for_query(self, text: str) -> List[float]:
        """
        Embed text for querying (with 'search_query:' prefix for nomic).
        
        Args:
            text: Text to embed
        
        Returns:
            768-dimensional embedding vector
        """
        try:
            prefix = "search_query: "
            response = ollama.embed(
                model=self.embedding_model, input=f"{prefix}{text}"
            )
            return response["embeddings"][0]
        except Exception as e:
            logger.error(f"Embedding query error: {e}")
            raise

    def _embed_for_storage(self, text: str) -> List[float]:
        """
        Embed text for storage (with 'search_document:' prefix for nomic).
        
        Args:
            text: Text to embed
        
        Returns:
            768-dimensional embedding vector
        """
        try:
            prefix = "search_document: "
            response = ollama.embed(
                model=self.embedding_model, input=f"{prefix}{text}"
            )
            return response["embeddings"][0]
        except Exception as e:
            logger.error(f"Embedding storage error: {e}")
            raise

    def _is_arabic(self, text: str) -> bool:
        """Simple heuristic to detect if text is mostly Arabic."""
        if not text:
            return False
        arabic_chars = sum(
            1 for c in text if "\u0600" <= c <= "\u06ff"
        )
        return arabic_chars / max(len(text), 1) > 0.3

    def _translate_to_english(self, text: str) -> str:
        """
        Translate Arabic text to English using Claude Haiku (cheap, fast).
        Used to improve nomic embedding quality for Arabic queries.
        
        Args:
            text: Arabic text
        
        Returns:
            English translation
        """
        try:
            from langchain_anthropic import ChatAnthropic

            translator = ChatAnthropic(
                model=os.getenv("ANTHROPIC_HAIKU_MODEL", "claude-haiku-4-5-20251001"),
                temperature=0.0,
            )
            result = translator.invoke(
                f"Translate this Arabic text to English for search/embedding purposes. "
                f"Return ONLY the English translation, nothing else:\n\n{text}"
            )
            return result.content.strip()
        except Exception as e:
            logger.warning(f"Translation failed: {e}. Using original text.")
            return text

    # ======================== Short-term Memory ========================

    def get_conversation_history(
        self, session_id: str, limit: int = 10
    ) -> List[Dict]:
        """
        Retrieve conversation history for current session.
        
        Args:
            session_id: Session UUID
            limit: Number of messages to retrieve (default: 10)
        
        Returns:
            List of conversation messages (most recent first)
        """
        query = """
        SELECT role, content, created_at, agent_path
        FROM conversation_history
        WHERE session_id = %s
        ORDER BY created_at DESC
        LIMIT %s
        """
        results = self.db.execute_query(query, (session_id, limit))
        return list(reversed(results)) if results else []

    def store_message(
        self,
        session_id: str,
        customer_id: Optional[int],
        role: str,
        content: str,
        agent_path: Optional[str] = None,
        tools_used: Optional[List[str]] = None,
    ) -> int:
        """Store a conversation message."""
        return self.db.store_conversation(
            session_id=session_id,
            customer_id=customer_id,
            role=role,
            content=content,
            agent_path=agent_path,
            tools_used=tools_used,
        )

    # ======================== Long-term Memory ========================

    def get_customer_profile(self, customer_id: int) -> Optional[Dict]:
        """Retrieve customer profile (preferences, history, segment)."""
        return self.db.fetch_customer(customer_id)

    # ======================== Episodic Memory ========================

    def search_episodic_memory(
        self, customer_id: int, query_text: str, top_k: int = 3
    ) -> List[Dict]:
        """
        Search past events/interactions for a customer using vector similarity.
        Useful for "this customer had this issue before" type queries.
        
        Args:
            customer_id: Customer ID
            query_text: Description of what you're searching for
            top_k: Number of results to return
        
        Returns:
            List of similar past events with similarity scores
        """
        # Handle Arabic queries
        embedding_text = query_text
        if self._is_arabic(query_text):
            embedding_text = self._translate_to_english(query_text)

        embedding = self._embed_for_query(embedding_text)

        query = """
        SELECT 
            id, event_type, description, resolution,
            1 - (embedding <=> %s::vector) AS similarity,
            created_at
        FROM customer_history
        WHERE customer_id = %s
        ORDER BY embedding <=> %s::vector
        LIMIT %s
        """
        results = self.db.execute_query(
            query, (embedding, customer_id, embedding, top_k)
        )
        return results or []

    def store_episode(
        self,
        customer_id: int,
        event_type: str,
        description: str,
        description_en: Optional[str] = None,
        resolution: Optional[str] = None,
    ) -> int:
        """
        Store an episode/event in episodic memory (with vector embedding).
        
        Args:
            customer_id: Customer ID
            event_type: Type of event ('complaint', 'refund', 'return', 'escalation')
            description: Description of event (Arabic or English)
            description_en: English version (for embedding)
            resolution: How the event was resolved
        
        Returns:
            Episode ID
        """
        if not description_en:
            if self._is_arabic(description):
                description_en = self._translate_to_english(description)
            else:
                description_en = description

        embedding = self._embed_for_storage(description_en)

        query = """
        INSERT INTO customer_history 
        (customer_id, event_type, description, description_en, embedding, resolution)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """
        conn = self.db.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        customer_id,
                        event_type,
                        description,
                        description_en,
                        embedding,
                        resolution,
                    ),
                )
                conn.commit()
                return cur.fetchone()[0]
        finally:
            self.db.put_connection(conn)

    # ======================== Knowledge Base (RAG) ========================

    def search_knowledge_base(
        self, query_text: str, top_k: int = 5, language: Optional[str] = None
    ) -> List[Dict]:
        """
        Search knowledge base using vector similarity (RAG).
        
        Args:
            query_text: Search query (Arabic or English)
            top_k: Number of results
            language: Filter by language ('ar', 'en', None for all)
        
        Returns:
            List of relevant knowledge base chunks with similarity scores
        """
        # Handle Arabic queries: translate to English for better nomic quality
        embedding_text = query_text
        if self._is_arabic(query_text):
            embedding_text = self._translate_to_english(query_text)

        embedding = self._embed_for_query(embedding_text)

        if language:
            query = """
            SELECT 
                id, chunk_text, chunk_text_en, source, language,
                1 - (embedding <=> %s::vector) AS similarity
            FROM knowledge_base_embeddings
            WHERE language = %s
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """
            results = self.db.execute_query(
                query, (embedding, language, embedding, top_k)
            )
        else:
            query = """
            SELECT 
                id, chunk_text, chunk_text_en, source, language,
                1 - (embedding <=> %s::vector) AS similarity
            FROM knowledge_base_embeddings
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """
            results = self.db.execute_query(query, (embedding, embedding, top_k))

        return results or []

    def store_knowledge_chunk(
        self,
        chunk_text: str,
        chunk_text_en: str,
        source: str,
        language: str = "ar",
        section: Optional[str] = None,
    ) -> int:
        """
        Store a chunk of knowledge (policy, FAQ, etc.) with vector embedding.
        
        Args:
            chunk_text: Original text (in document language)
            chunk_text_en: English version (used for nomic embedding)
            source: Document source ('refund_policy', 'shipping_policy', etc.)
            language: Language code ('ar' or 'en')
            section: Section name within the document
        
        Returns:
            Knowledge chunk ID
        """
        embedding = self._embed_for_storage(chunk_text_en)

        query = """
        INSERT INTO knowledge_base_embeddings 
        (chunk_text, chunk_text_en, embedding, source, language, section)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """
        conn = self.db.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (chunk_text, chunk_text_en, embedding, source, language, section),
                )
                conn.commit()
                return cur.fetchone()[0]
        finally:
            self.db.put_connection(conn)

    # ======================== Utility Methods ========================

    def create_session_id(self) -> str:
        """Generate a new session UUID."""
        return str(uuid.uuid4())

    def get_conversation_context(
        self, session_id: str, customer_id: Optional[int] = None
    ) -> str:
        """
        Build a conversation context string from history (for prompt injection).
        
        Returns:
            Formatted conversation history for inclusion in LLM prompts
        """
        history = self.get_conversation_history(session_id, limit=10)
        if not history:
            return "No previous conversation history."

        lines = []
        for msg in history:
            role = msg.get("role", "unknown").upper()
            content = msg.get("content", "")
            lines.append(f"{role}: {content}")

        return "\n".join(lines)
