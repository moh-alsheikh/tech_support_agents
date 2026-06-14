-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- Customers table (long-term memory)
CREATE TABLE IF NOT EXISTS customers (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    phone VARCHAR(20),
    language_pref VARCHAR(10) DEFAULT 'en',  -- 'ar' or 'en'
    segment VARCHAR(50),  -- 'vip', 'regular', 'new'
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Orders table
CREATE TABLE IF NOT EXISTS orders (
    id SERIAL PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id) ON DELETE CASCADE,
    order_id VARCHAR(50) UNIQUE NOT NULL,
    status VARCHAR(50),  -- pending, shipped, in_transit, delayed, delivered, lost, cancelled
    amount DECIMAL(10, 2),
    currency VARCHAR(3) DEFAULT 'USD',
    order_date TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Shipping status table
CREATE TABLE IF NOT EXISTS shipping_status (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id) ON DELETE CASCADE,
    carrier VARCHAR(100),
    tracking_number VARCHAR(100),
    status VARCHAR(50),  -- in_transit, delayed, delivered, lost, exception
    last_update TIMESTAMP,
    estimated_delivery TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Refund policies table (policy rules, not individual requests)
CREATE TABLE IF NOT EXISTS refund_policies (
    id SERIAL PRIMARY KEY,
    condition_name VARCHAR(100),  -- 'delay_over_3_days', 'damaged_on_arrival', etc.
    eligible BOOLEAN DEFAULT TRUE,
    max_refund_amount DECIMAL(10, 2),
    time_window_days INTEGER,
    notes TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Knowledge base with pgvector embeddings
CREATE TABLE IF NOT EXISTS knowledge_base_embeddings (
    id SERIAL PRIMARY KEY,
    chunk_text TEXT NOT NULL,
    chunk_text_en TEXT,  -- English version for nomic embedding
    embedding vector(768),  -- nomic-embed-text dimension
    source VARCHAR(255),  -- 'refund_policy', 'shipping_policy', 'faq', etc.
    language VARCHAR(10) DEFAULT 'ar',  -- document language
    section VARCHAR(100),  -- policy section
    created_at TIMESTAMP DEFAULT NOW()
);

-- Create index on embedding for faster similarity search
CREATE INDEX IF NOT EXISTS idx_knowledge_base_embedding ON knowledge_base_embeddings USING ivfflat (embedding vector_cosine_ops);

-- Conversation history (short-term memory)
CREATE TABLE IF NOT EXISTS conversation_history (
    id SERIAL PRIMARY KEY,
    session_id UUID NOT NULL,
    customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    role VARCHAR(20),  -- 'customer', 'agent', 'system'
    content TEXT NOT NULL,
    agent_path VARCHAR(50),  -- 'reactive', 'deliberative', 'human'
    tools_used TEXT[],  -- array of tool names
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_conversation_session ON conversation_history(session_id);
CREATE INDEX IF NOT EXISTS idx_conversation_customer ON conversation_history(customer_id);

-- Customer history / episodic memory (vectorized past events)
CREATE TABLE IF NOT EXISTS customer_history (
    id SERIAL PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id) ON DELETE CASCADE,
    event_type VARCHAR(50),  -- 'complaint', 'refund', 'return', 'escalation'
    description TEXT,
    description_en TEXT,  -- English version for nomic embedding
    embedding vector(768),
    resolution TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_customer_history_embedding ON customer_history USING ivfflat (embedding vector_cosine_ops);

-- Audit log (governance)
CREATE TABLE IF NOT EXISTS audit_log (
    id SERIAL PRIMARY KEY,
    session_id UUID NOT NULL,
    customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    agent_path VARCHAR(50),  -- 'reactive', 'deliberative', 'human_escalation'
    routing_confidence DECIMAL(3, 2),
    tools_called TEXT[],
    tool_results JSONB,
    generated_response TEXT,
    evaluator_score DECIMAL(3, 2),
    evaluator_flags TEXT[],
    policy_violations TEXT[],
    escalated BOOLEAN DEFAULT FALSE,
    escalation_reason TEXT,
    human_reviewer_id INTEGER,
    human_action VARCHAR(50),  -- 'approved', 'modified', 'rejected'
    human_response TEXT,
    cost_estimate DECIMAL(10, 6),  -- in USD
    latency_ms INTEGER,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_session ON audit_log(session_id);
CREATE INDEX IF NOT EXISTS idx_audit_customer ON audit_log(customer_id);
CREATE INDEX IF NOT EXISTS idx_audit_escalated ON audit_log(escalated) WHERE escalated = TRUE;

-- Escalation queue (human review)
CREATE TABLE IF NOT EXISTS escalation_queue (
    id SERIAL PRIMARY KEY,
    session_id UUID,
    customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    reason VARCHAR(255),
    priority VARCHAR(20),  -- 'high', 'medium', 'low'
    agent_proposed_response TEXT,
    status VARCHAR(50) DEFAULT 'pending',  -- 'pending', 'in_review', 'resolved', 'rejected'
    reviewer_id INTEGER,
    reviewed_at TIMESTAMP,
    final_response TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    resolved_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_escalation_status ON escalation_queue(status);
CREATE INDEX IF NOT EXISTS idx_escalation_priority ON escalation_queue(priority);

-- Grant necessary permissions (if using agent user)
-- (Typically done separately with superuser)
