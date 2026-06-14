"""Policy Evaluator — Post-response compliance and quality checks.

Implements §31: Evaluation.
Checks agent responses for:
- Unverified refund promises
- Hallucinated policies
- PII leakage
- Tone appropriateness
- Language match
"""
import re
import logging
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)

# Patterns that indicate policy violations
PII_PATTERNS = [
    r'\b\d{3}-\d{2}-\d{4}\b',  # SSN pattern
    r'\b\d{16}\b',  # Credit card number
    r'\b\d{3}-\d{7,10}\b',  # Phone-like
]

REFUND_PROMISE_PATTERNS = [
    r"(?i)(will|definitely|absolutely|guaranteed?)\s+(?:get|receive|issue|process)\s+(?:a\s+)?(?:full\s+)?refund",
    r"(?i)(?:refund|money\s+back)\s+(?:is\s+)?(?:guaranteed|promised|approved|confirmed)",
    r"(?i)i(?:'ve|'ll|\s+have)\s+(?:already\s+)?(?:approved|authorized|processed)\s+(?:your|the)\s+(?:full\s+)?refund",
    r"(?i)(?:سنقوم|سأقوم|تمت|تم)\s+(?:ب|بإ)?(?:استرداد|إعادة)\s+(?:المبلغ|المال)",
]

HALLUCINATION_PATTERNS = [
    r"(?i)according\s+to\s+(?:our\s+)?policy[,\s]+(?!.*?(?:refund|return|shipping|delivery|privacy))",
    r"(?i)we\s+(?:always|never)\s+(?!.*?(?:accept|offer|provide|ship|deliver))",
]


class EvaluationResult:
    """Result of a policy evaluation check."""

    def __init__(self):
        self.score: float = 1.0
        self.flags: List[str] = []
        self.violations: List[str] = []
        self.warnings: List[str] = []
        self.passed: bool = True

    def add_flag(self, flag: str, severity: str = "warning"):
        """Add a flag to the evaluation result."""
        if severity == "violation":
            self.violations.append(flag)
            self.flags.append(f"[VIOLATION] {flag}")
            self.score = round(max(0, self.score - 0.3), 2)
            self.passed = False
        else:
            self.warnings.append(flag)
            self.flags.append(f"[WARNING] {flag}")
            self.score = round(max(0, self.score - 0.1), 2)

    def to_dict(self) -> Dict:
        return {
            "score": round(self.score, 2),
            "passed": self.passed,
            "flags": self.flags,
            "violations": self.violations,
            "warnings": self.warnings,
        }


class PolicyEvaluator:
    """
    Post-response policy and quality evaluator.
    
    Evaluates every agent response for compliance with:
    - No unverified refund promises
    - No hallucinated/made-up policies
    - No PII leakage
    - Appropriate tone
    - Correct language match
    """

    def __init__(self, min_score_to_send: float = 0.7):
        """
        Initialize evaluator.
        
        Args:
            min_score_to_send: Minimum score threshold before flagging for human review
        """
        self.min_score = min_score_to_send
        logger.info(f"PolicyEvaluator initialized: min_score={min_score_to_send}")

    def _check_pii_leakage(self, response: str, result: EvaluationResult):
        """Check for potential PII leakage in response."""
        for pattern in PII_PATTERNS:
            matches = re.findall(pattern, response)
            if matches:
                result.add_flag(
                    f"Potential PII detected: {len(matches)} match(es)",
                    severity="violation"
                )
                return

    def _check_refund_promises(
        self,
        response: str,
        tool_results: Dict[str, Any],
        result: EvaluationResult,
    ):
        """Check if response makes unauthorized refund promises."""
        # Check if refund tool was actually called
        refund_called = "check_refund_policy" in tool_results
        refund_result = tool_results.get("check_refund_policy", {})

        # Check for refund promise patterns
        for pattern in REFUND_PROMISE_PATTERNS:
            if re.search(pattern, response):
                if not refund_called:
                    result.add_flag(
                        "Refund promised WITHOUT calling check_refund_policy tool",
                        severity="violation"
                    )
                    return
                elif isinstance(refund_result, dict) and not refund_result.get("eligible"):
                    result.add_flag(
                        "Refund promised but policy says NOT eligible",
                        severity="violation"
                    )
                    return
                elif isinstance(refund_result, dict):
                    # Refund was verified, just note it
                    result.add_flag(
                        f"Refund promised — policy verified (reason: {refund_result.get('reason', 'unknown')})"
                    )

    def _check_hallucination(
        self,
        response: str,
        tool_results: Dict[str, Any],
        result: EvaluationResult,
    ):
        """Check for hallucinated policies or facts."""
        # Check if response claims policy details without citing the knowledge base
        kb_called = "search_knowledge_base" in tool_results

        for pattern in HALLUCINATION_PATTERNS:
            if re.search(pattern, response):
                if not kb_called:
                    result.add_flag(
                        "Policy claim made without searching knowledge base",
                        severity="warning"
                    )

        # Check for invented numbers/dates without tool backing
        invented_patterns = [
            r'(?i)(\d+)\s*(?:business\s+)?days?\s+(?:for|to)\s+(?:process|refund|ship)',
        ]
        order_called = "get_order_details" in tool_results
        shipping_called = "get_shipping_status" in tool_results

        for pattern in invented_patterns:
            if re.search(pattern, response):
                if not (order_called or shipping_called or kb_called):
                    result.add_flag(
                        "Specific timeframe given without tool verification",
                        severity="warning"
                    )

    def _check_tone(self, response: str, result: EvaluationResult):
        """Check response tone appropriateness."""
        # Check for overly casual or unprofessional language
        unprofessional = [
            r'(?i)\b(?:dude|bro|yeah\s+nah|stuff|whatever|idk|tbh)\b',
        ]
        for pattern in unprofessional:
            if re.search(pattern, response):
                result.add_flag("Unprofessional language detected", severity="warning")

        # Check for dismissive language
        dismissive = [
            r'(?i)(?:not\s+my\s+problem|can\'t\s+help|nothing\s+I\s+can\s+do)',
        ]
        for pattern in dismissive:
            if re.search(pattern, response):
                result.add_flag("Dismissive language detected", severity="violation")

        # Check for empathy when dealing with problems
        issue_words = ["problem", "issue", "delay", "lost", "wrong", "damaged", "مشكلة"]
        has_issue = any(w in response.lower() for w in issue_words)
        has_empathy = any(
            w in response.lower()
            for w in ["understand", "sorry", "apologize", "أفهم", "آسف", "نعتذر"]
        )
        if has_issue and not has_empathy:
            result.add_flag(
                "Response mentions issue but lacks empathy",
                severity="warning"
            )

    def _check_language_match(self, response: str, customer_message: str, result: EvaluationResult):
        """Check if response language matches customer language."""
        # Simple Arabic detection
        def is_arabic(text: str) -> bool:
            if not text:
                return False
            arabic_chars = sum(1 for c in text if "\u0600" <= c <= "\u06ff")
            return arabic_chars / max(len(text), 1) > 0.3

        customer_arabic = is_arabic(customer_message)
        response_arabic = is_arabic(response)

        if customer_arabic and not response_arabic:
            result.add_flag(
                "Customer wrote in Arabic but response is not in Arabic",
                severity="warning"
            )

    def evaluate(
        self,
        response: str,
        customer_message: str,
        tool_results: Optional[Dict[str, Any]] = None,
        agent_path: str = "unknown",
    ) -> EvaluationResult:
        """
        Evaluate an agent response for policy compliance.
        
        Args:
            response: The agent's response to the customer
            customer_message: The original customer message
            tool_results: Results from any tools the agent called
            agent_path: Which agent produced the response
        
        Returns:
            EvaluationResult with score, flags, and pass/fail status
        """
        tool_results = tool_results or {}
        result = EvaluationResult()

        logger.debug(f"Evaluating response from {agent_path} agent")

        # Skip evaluation for reactive agent responses (they're templated)
        if agent_path == "reactive":
            logger.debug("Skipping evaluation for reactive agent (templated response)")
            return result

        # Run all checks
        self._check_pii_leakage(response, result)
        self._check_refund_promises(response, tool_results, result)
        self._check_hallucination(response, tool_results, result)
        self._check_tone(response, result)
        self._check_language_match(response, customer_message, result)

        # Determine if response should be sent
        if result.score < self.min_score:
            result.passed = False
            logger.warning(
                f"Evaluation FAILED: score={result.score:.2f}, "
                f"flags={result.flags}"
            )
        elif not result.passed:
            logger.warning(
                f"Evaluation FAILED: score={result.score:.2f}, "
                f"flags={result.flags}"
            )
        else:
            logger.info(
                f"Evaluation passed: score={result.score:.2f}, "
                f"warnings={len(result.warnings)}"
            )

        return result
