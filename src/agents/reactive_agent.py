"""Reactive Agent - Rule-based handler for simple, known cases."""
import re
import logging
from typing import Dict, List, Optional, Any
import yaml

logger = logging.getLogger(__name__)


class RoutingDecision:
    """Result of routing decision."""

    def __init__(
        self,
        path: str,  # 'reactive', 'deliberative', 'human'
        confidence: float,  # 0-1
        matched_intent: Optional[str] = None,
        matched_rule: Optional[str] = None,
        response: Optional[str] = None,
        tools_to_call: Optional[List[str]] = None,
        reason: str = "",
    ):
        self.path = path
        self.confidence = confidence
        self.matched_intent = matched_intent
        self.matched_rule = matched_rule
        self.response = response
        self.tools_to_call = tools_to_call or []
        self.reason = reason

    def to_dict(self) -> Dict:
        return {
            "path": self.path,
            "confidence": self.confidence,
            "matched_intent": self.matched_intent,
            "matched_rule": self.matched_rule,
            "response": self.response,
            "tools_to_call": self.tools_to_call,
            "reason": self.reason,
        }


class ReactiveAgent:
    """
    Rule-based agent for simple support cases.
    
    Implements Chapter §10: Reactive Agents.
    Uses simple keyword matching and predefined rules.
    No LLM, fast (~0ms), zero cost.
    """

    def __init__(self, rules_config_path: str):
        """
        Initialize reactive agent with routing rules.
        
        Args:
            rules_config_path: Path to routing_rules.yaml
        """
        self.rules = self._load_rules(rules_config_path)
        logger.info(f"Reactive agent loaded {len(self.rules)} rules")

    def _load_rules(self, config_path: str) -> List[Dict]:
        """Load routing rules from YAML file."""
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f)
                return config.get("routing_rules", [])
        except Exception as e:
            logger.error(f"Failed to load routing rules: {e}")
            return []

    def _extract_order_id(self, text: str) -> Optional[str]:
        """Extract order ID from text (e.g., ORD-001)."""
        match = re.search(r"ORD-\d{3,5}", text, re.IGNORECASE)
        return match.group(0) if match else None

    def route(self, customer_message: str) -> RoutingDecision:
        """
        Classify incoming message and decide routing.
        
        Returns:
        - RoutingDecision with high confidence if rule matches
        - RoutingDecision to 'deliberative' if confidence low or no clear match
        
        Args:
            customer_message: The customer's message
        
        Returns:
            RoutingDecision object
        """
        message_lower = customer_message.lower()

        # Try to match against rules
        for rule in self.rules:
            keywords = rule.get("keywords", [])
            if not keywords:
                continue

            # Check if any keyword is in the message
            matched_keywords = [kw for kw in keywords if kw.lower() in message_lower]

            if matched_keywords:
                confidence = rule.get("confidence", 0.5)
                intent = rule.get("intent")
                rule_name = rule.get("name")

                complex_order_phrases = [
                    "hasn't arrived",
                    "has not arrived",
                    "stopped updating",
                    "no update",
                    "delayed",
                    "lost",
                    "what's going on",
                    "what is going on",
                ]
                if rule_name == "order_status_simple" and any(
                    phrase in message_lower for phrase in complex_order_phrases
                ):
                    return RoutingDecision(
                        path="deliberative",
                        confidence=0.7,
                        matched_intent=intent,
                        matched_rule=rule_name,
                        reason=(
                            "Order-status rule matched, but anomaly language "
                            "requires deliberative handling"
                        ),
                    )

                # If confidence is below threshold, delegate to deliberative
                if confidence < 0.8:
                    return RoutingDecision(
                        path="deliberative",
                        confidence=confidence,
                        matched_intent=intent,
                        matched_rule=rule_name,
                        reason=f"Matched rule '{rule_name}' but confidence {confidence:.2f} < 0.8 threshold",
                    )

                # If rule requires order ID but none found, delegate
                if rule.get("requires_order_id"):
                    order_id = self._extract_order_id(customer_message)
                    if not order_id:
                        return RoutingDecision(
                            path="deliberative",
                            confidence=0.5,
                            matched_intent=intent,
                            reason="Rule requires order ID but none found in message",
                        )

                # If response_template is True, need to build response dynamically
                if rule.get("response_template"):
                    order_id = self._extract_order_id(customer_message)
                    tools = rule.get("tools_required", [])
                    return RoutingDecision(
                        path="reactive",
                        confidence=confidence,
                        matched_intent=intent,
                        matched_rule=rule_name,
                        response=None,  # Will be built with tool results
                        tools_to_call=tools,
                        reason=f"Matched rule '{rule_name}' with high confidence",
                    )

                # Standard canned response
                response = rule.get("response")
                return RoutingDecision(
                    path="reactive",
                    confidence=confidence,
                    matched_intent=intent,
                    matched_rule=rule_name,
                    response=response,
                    tools_to_call=rule.get("tools_required", []),
                    reason=f"Matched rule '{rule_name}' with high confidence",
                )

        # No rule matched - delegate to deliberative
        return RoutingDecision(
            path="deliberative",
            confidence=0.0,
            reason="No reactive rule matched; delegating to deliberative agent",
        )

    def handle_simple_case(
        self,
        customer_message: str,
        tool_results: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """
        Generate a response for simple cases.
        
        If tool results are provided, they can be interpolated into the response.
        
        Args:
            customer_message: The customer message
            tool_results: Optional results from tool calls (for template responses)
        
        Returns:
            Response text, or None if cannot handle
        """
        decision = self.route(customer_message)

        if decision.path != "reactive" or not decision.response:
            return None

        # If tool results provided, try to interpolate
        if tool_results:
            response = decision.response
            # Simple template replacement: {tool_name} -> result
            for tool, result in tool_results.items():
                if isinstance(result, dict):
                    for key, value in result.items():
                        placeholder = f"{{{tool}_{key}}}"
                        response = response.replace(placeholder, str(value))
            return response

        return decision.response


def init_reactive_agent(rules_config_path: str) -> ReactiveAgent:
    """Factory function to initialize reactive agent."""
    return ReactiveAgent(rules_config_path)
