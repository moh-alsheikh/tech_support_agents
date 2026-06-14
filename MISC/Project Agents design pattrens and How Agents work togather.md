## Project Agents design pattrens and How Agents work togather

1. **Reactive Agent**
2. **Deliberative Agent**
3. **Human Escalation Path**

The main controller that chooses between them is the **Hybrid Orchestrator**.

You can think of the system like this:

```text
Customer message
   ↓
Hybrid Orchestrator
   ↓
Does this look risky?
   ├── yes → Human escalation
   └── no
        ↓
   Can rules handle it confidently?
        ├── yes → Reactive Agent
        └── no → Deliberative Agent
```

---

## 1. Hybrid Orchestrator

File:

```text
src/agents/hybrid_orchestrator.py
```

This is the **traffic controller** of the system.

It receives every customer message and decides:

- Should we answer immediately?
- Should we use the LLM?
- Should we escalate to a human?

The main method is:

```python
process(customer_message, session_id=None, customer_id=None)
```

### Step-by-step process

### Step 1: Generate or receive session ID

If no session ID is passed, the orchestrator creates one.

```python
session_id = session_id or str(uuid.uuid4())
```

This keeps all messages connected to one conversation.

---

### Step 2: Ask Reactive Agent to classify the message

```python
reactive_decision = self.reactive.route(customer_message)
```

The reactive agent does not answer yet in every case. First, it classifies:

- intent
- confidence
- matched rule
- whether tools are needed
- whether to delegate to deliberative

Example output:

```python
RoutingDecision(
    path="reactive",
    confidence=0.95,
    matched_intent="password_reset",
    response="I've sent a password reset link..."
)
```

---

### Step 3: Check escalation risk

Before sending the message to any agent, the orchestrator checks if the case is risky.

It checks:

- legal keywords
- fraud/scam keywords
- angry sentiment
- refund amount threshold
- reactive decision path

Examples of risky keywords:

```python
"lawyer", "attorney", "sue", "lawsuit", "fraud", "scam"
```

Arabic examples are also included:

```python
"حقوقي", "محامي", "مقاضاة", "دعوى", "احتيال"
```

Refund amount is extracted from messages like:

```text
I want a refund of $500
500 dollars
95 USD
```

If risk is detected, it does **not** go to the LLM first. It escalates.

---

## 2. Reactive Agent

File:

```text
src/agents/reactive_agent.py
```

The reactive agent is the simplest and fastest agent.

It is:

- rule-based
- deterministic
- no LLM
- cheap
- fast
- predictable

It loads rules from:

```text
config/routing_rules.yaml
```

Example rule:

```yaml
- name: password_reset
  keywords: ["password", "reset", "forgot", "forgot password"]
  intent: password_reset
  confidence: 0.95
  response: "I've sent a password reset link..."
```

### How it works

The reactive agent lowercases the message:

```python
message_lower = customer_message.lower()
```

Then it checks every rule:

```python
matched_keywords = [kw for kw in keywords if kw.lower() in message_lower]
```

If a keyword matches, it creates a routing decision.

---

### Reactive Agent handles simple known cases

Example:

```text
I forgot my password, can you help me reset it?
```

Matches:

```yaml
password_reset
```

Then returns:

```python
path="reactive"
confidence=0.95
response="I've sent a password reset link..."
```

The orchestrator then stores the agent response in memory and returns it to the UI.

---

### Reactive Agent can also use simple tool-backed templates

For example:

```text
Where is my order ORD-002?
```

This matches:

```yaml
order_status_simple
```

The reactive agent says:

```python
path="reactive"
tools_to_call=["get_order_details", "get_shipping_status"]
response=None
```

Then the orchestrator handles the deterministic template in:

```python
_handle_reactive_template()
```

It does direct DB lookups:

```python
order = self.db.fetch_order(order_id)
shipping = self.db.fetch_shipping_status(order["id"])
```

Then builds a response without the LLM:

```text
Order ORD-002 is currently in_transit.
It is with FedEx under tracking number...
```

This is still reactive because:

- no LLM reasoning
- no dynamic planning
- no agent loop
- deterministic DB lookup

---

### Reactive Agent delegates complex cases

This is important.

If the message sounds like a simple order status request but includes anomaly language, it delegates.

Example:

```text
My order ORD-003 hasn't arrived and tracking stopped updating 2 days ago.
What's going on?
```

The keyword “tracking” matches simple order status, but the message also includes:

```text
hasn't arrived
stopped updating
what's going on
```

So it returns:

```python
path="deliberative"
confidence=0.7
reason="Order-status rule matched, but anomaly language requires deliberative handling"
```

This prevents the reactive agent from giving a shallow answer to a complex issue.

---

## 3. Deliberative Agent

File:

```text
src/agents/deliberative_agent.py
```

This is the LLM-powered agent.

It uses:

- Anthropic Claude
- LangChain agent tooling
- customer context
- conversation memory
- episodic memory
- tools
- persona prompt

It is used for cases that need reasoning.

Example:

```text
My order ORD-003 hasn't arrived and tracking stopped updating 2 days ago.
What's going on?
```

This is not just “where is my order?” It requires:

- checking order data
- checking shipping status
- understanding delay
- maybe checking policy
- responding empathetically
- respecting language preference

---

### Deliberative Agent process

The main method is:

```python
process(customer_message, session_id, customer_id=None)
```

### Step 1: Store customer message

```python
self.memory.store_message(
    session_id=session_id,
    customer_id=customer_id,
    role="customer",
    content=customer_message,
)
```

This saves the user message in:

```text
conversation_history
```

---

### Step 2: Build system prompt

The agent loads persona from:

```text
config/prompts/persona_system.xml
```

The persona includes:

- identity
- tone
- language preference
- responsibilities
- boundaries
- workflow
- examples

Then `_build_system_prompt()` adds customer context.

If customer ID exists, it fetches profile:

```python
profile = self.memory.get_customer_profile(customer_id)
```

From:

```text
customers
```

Example profile:

```text
Name: Fatima
Language preference: ar
Segment: regular
Email: fatima.ahmed@example.com
```

Then it searches episodic memory:

```python
self.memory.search_episodic_memory(customer_id, customer_message)
```

This finds similar previous interactions for the same customer.

Example:

```text
This customer had a delayed order complaint before.
```

So the LLM can respond with context.

---

### Step 3: Load conversation history

It gets previous messages:

```python
history = self.memory.get_conversation_history(session_id)
```

Then converts them into LangChain message objects:

```python
HumanMessage(...)
AIMessage(...)
```

This lets the LLM see the current conversation.

---

### Step 4: Create LangChain agent

The project creates the agent like this:

```python
agent = create_agent(
    model=self.llm,
    tools=self.tools,
    system_prompt=system_prompt,
)
```

Available tools:

```python
get_order_details
get_shipping_status
check_refund_policy
search_knowledge_base
create_support_ticket
```

These tools live in:

```text
src/tools/support_tools.py
```

---

### Step 5: LLM decides which tools to call

The LLM sees the message and available tools.

For example:

```text
My order ORD-003 hasn't arrived...
```

The LLM may call:

```python
get_order_details(order_id="ORD-003")
get_shipping_status(order_id="ORD-003")
```

The tool returns real database data:

```python
{
  "order_id": "ORD-003",
  "status": "delayed",
  "amount": 200.0,
  "currency": "USD"
}
```

Shipping tool returns:

```python
{
  "carrier": "DHL",
  "tracking_number": "...",
  "status": "delayed",
  "estimated_delivery": "..."
}
```

Then the LLM uses the tool results to write the final response.

---

### Step 6: Store response

After the LLM finishes, the system stores the agent reply:

```python
self.memory.store_message(
    role="agent",
    content=response,
    agent_path="deliberative",
    tools_used=tools_used,
)
```

---

### Step 7: Store episodic memory

The system stores the interaction as an episode:

```python
self.memory.store_episode(
    customer_id=customer_id,
    event_type="support_interaction",
    description=customer_message,
    resolution=response,
)
```

This becomes long-term episodic memory.

It is embedded using Ollama and stored in:

```text
customer_history
```

So future interactions can retrieve it.

---

## 4. Human Escalation Path

This is not an LLM agent. It is a safety path.

It is triggered when the system thinks the issue should not be handled automatically.

Examples:

```text
I will sue you.
This is fraud.
I want a $500 refund.
My order was lost and I want a full refund now.
```

The orchestrator checks:

```python
_should_escalate()
```

It can trigger escalation because of:

- legal keywords
- fraud/scam keywords
- angry sentiment
- refund amount above threshold
- risky agent result

The refund threshold is configured in the orchestrator:

```python
refund_threshold_usd=80.0
```

So this message escalates:

```text
My order ORD-007 for $95 was lost! I want a full refund NOW.
```

Because:

```text
95 > 80
```

---

### What happens during escalation?

The orchestrator creates a row in:

```text
escalation_queue
```

With:

- session ID
- customer ID
- reason
- priority
- proposed response
- status

Then it returns a safe message:

```text
I understand this is important. Your case has been escalated to our specialist team...
```

It does not let the AI promise a refund.

That is very important.

The agent proposes. Human reviews. System executes.

---

## 5. Memory System

File:

```text
src/memory/memory_manager.py
```

The memory system supports several types of memory.

### Short-term memory

Stored in:

```text
conversation_history
```

Used for the current conversation.

Example:

```text
Customer: Where is my order?
Agent: Can you provide your order ID?
Customer: ORD-003
```

---

### Long-term memory

Stored in:

```text
customers
```

Contains:

- name
- email
- phone
- language preference
- segment

Example:

```text
Customer prefers Arabic.
Customer is VIP.
```

The deliberative agent uses this in the prompt.

---

### Episodic memory

Stored in:

```text
customer_history
```

This is vectorized memory.

It stores past events like:

```text
Customer complained about delayed shipping.
Resolution: provided tracking update.
```

Used to retrieve similar previous problems.

---

### Knowledge base memory / RAG

Stored in:

```text
knowledge_base_embeddings
```

Contains policy and FAQ chunks.

Examples:

- refund policy
- shipping policy
- lost order policy
- Arabic FAQ
- English FAQ

The tool:

```python
search_knowledge_base()
```

searches it using vector similarity.

Embeddings are created through Ollama:

```text
nomic-embed-text
```

---

## 6. Tools Layer

File:

```text
src/tools/support_tools.py
```

Tools are how the LLM interacts with the real system.

The deliberative agent does not directly query the database. It calls tools.

### Tool 1: `get_order_details`

Input:

```python
order_id
```

Returns:

```python
status
amount
currency
order_date
customer_id
```

---

### Tool 2: `get_shipping_status`

Input:

```python
order_id
```

Returns:

```python
carrier
tracking_number
status
last_update
estimated_delivery
```

---

### Tool 3: `check_refund_policy`

Input:

```python
order_id
reason
```

Returns:

```python
eligible
max_refund_amount
time_window_days
notes
policy_condition
```

This is critical because the LLM should not promise refunds without calling this.

---

### Tool 4: `search_knowledge_base`

Input:

```python
query
language
```

Returns policy/FAQ chunks from vector search.

---

### Tool 5: `create_support_ticket`

Creates a ticket in:

```text
escalation_queue
```

Used when the LLM decides something needs human review.

---

## 7. Guardrails and Evaluation

Files:

```text
src/evaluation/policy_evaluator.py
src/evaluation/guardrails.py
```

After the agent generates a response, the frontend can call:

```python
guardrails.audit_and_guard()
```

This checks:

- PII leakage
- unauthorized refund promises
- hallucinated policy claims
- tone issues
- language mismatch

Example violation:

```text
I have approved your full refund.
```

If the refund tool was not called, this is flagged.

Example PII violation:

```text
Your card 1234567812345678...
```

This is flagged.

---

### Evaluator result

The evaluator returns:

```python
score
passed
flags
violations
warnings
```

Example:

```python
{
  "score": 0.4,
  "passed": False,
  "violations": [
    "Potential PII detected",
    "Refund promised WITHOUT calling check_refund_policy tool"
  ]
}
```

---

### Audit logging

Every evaluated response is logged in:

```text
audit_log
```

With:

- session ID
- customer ID
- agent path
- tools called
- tool results
- generated response
- evaluator score
- flags
- latency
- escalation status

This gives observability.

---

### Guardrail escalation

If evaluation fails, it creates a human review item in:

```text
escalation_queue
```

So unsafe responses can be reviewed.

---

## 8. Frontend Interaction

File:

```text
src/frontend/app.py
```

The UI has:

### Customer Chat tab

Customer sends message.

Frontend calls:

```python
_orchestrator.process(...)
```

Then shows:

- agent response
- agent path
- confidence
- tools used
- latency
- escalation status

Then it calls guardrails:

```python
_guardrails.audit_and_guard(...)
```

---

### Admin Dashboard tab

Contains:

1. Escalation Queue
2. Monitoring
3. Conversation History

---

### Escalation Queue

Shows tickets from:

```text
escalation_queue
```

Admin can:

- filter by status
- view detail
- approve
- reject

Resolving updates the ticket:

```python
resolve_escalation()
```

---

### Monitoring

Shows:

- total messages
- total tickets
- pending tickets
- average evaluator score
- agent path breakdown

---

### Conversation History

Shows sessions from:

```text
conversation_history
```

Admin can replay a session.

---

## 9. Full Example Flow

### Example 1: Password reset

Customer:

```text
I forgot my password.
```

Flow:

```text
Frontend
 → Hybrid Orchestrator
 → Reactive Agent
 → Rule match: password_reset
 → Return canned response
 → Store conversation
 → Guardrails audit
```

No LLM. No tools. Fast.

---

### Example 2: Simple order status

Customer:

```text
Where is my order ORD-002?
```

Flow:

```text
Frontend
 → Hybrid Orchestrator
 → Reactive Agent
 → Rule match: order_status_simple
 → Orchestrator extracts ORD-002
 → DB fetch order
 → DB fetch shipping
 → Return deterministic status response
 → Store conversation
 → Guardrails audit
```

No LLM. Uses database.

---

### Example 3: Complex delayed order

Customer:

```text
My order ORD-003 hasn't arrived and tracking stopped updating.
```

Flow:

```text
Frontend
 → Hybrid Orchestrator
 → Reactive Agent detects order status keyword
 → Also detects anomaly phrase
 → Delegates to Deliberative Agent
 → Store customer message
 → Build system prompt with persona + customer profile
 → Retrieve conversation history
 → Search episodic memory
 → Claude decides tools
 → Calls get_order_details
 → Calls get_shipping_status
 → Writes response
 → Store response
 → Store episode
 → Guardrails audit
```

Uses LLM and tools.

---

### Example 4: Risky refund/legal issue

Customer:

```text
I will sue you unless you refund my $95 lost order.
```

Flow:

```text
Frontend
 → Hybrid Orchestrator
 → Risk check
 → legal keyword detected
 → refund amount above threshold
 → Create escalation ticket
 → Return safe escalation message
 → Store conversation
 → Admin reviews ticket
```

LLM is bypassed for safety.

---

## 10. What Makes This a Hybrid Agent System

This is not just one chatbot.

It uses different agent behaviors depending on the case:

```text
Simple known task
 → Reactive rules

Complex uncertain task
 → Deliberative LLM + tools + memory

Risky/high-stakes task
 → Human escalation
```

That is the core idea.

The system balances:

- speed
- cost
- reasoning
- safety
- human control

The strongest architectural idea is:

```text
Do not use the LLM for everything.
Use the simplest safe path that can solve the case.
```

That is a mature agent design principle.