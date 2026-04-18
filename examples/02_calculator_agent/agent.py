"""
Example 02 — Calculator Agent (Server)
========================================
An agent with multiple skills that parses user intent and returns
structured JSON results alongside human-readable text.

What you will learn
-------------------
* How to declare multiple AgentSkills and route between them.
* How to use DataPart to return structured (JSON) data in an artifact.
* How to return an INPUT_REQUIRED status when the user's request is
  incomplete or ambiguous.
* How to return a FAILED status with a meaningful error message.

Supported operations
--------------------
The agent understands natural-language arithmetic:
    "What is 10 + 5?"   → add
    "Subtract 3 from 9" → subtract
    "Multiply 4 by 7"   → multiply
    "Divide 100 by 4"   → divide
    "100 / 4"           → divide

Run
---
    python examples/02_calculator_agent/agent.py

Then:
    python examples/02_calculator_agent/client.py
"""

import re
import uuid
import uvicorn

from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.apps import A2AStarletteApplication
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import (
    AgentCard,
    AgentCapabilities,
    AgentSkill,
    Artifact,
    DataPart,
    Message,
    Part,
    Role,
    TaskState,
    TaskStatus,
    TaskArtifactUpdateEvent,
    TaskStatusUpdateEvent,
    TextPart,
)


# ─────────────────────────────────────────────────────────────────────────────
# Agent Card — advertises four skills
# ─────────────────────────────────────────────────────────────────────────────
AGENT_CARD = AgentCard(
    name="Calculator Agent",
    description=(
        "Performs basic arithmetic (add, subtract, multiply, divide). "
        "Accepts natural-language expressions and returns both a "
        "human-readable answer and structured JSON."
    ),
    url="http://localhost:9998/",
    version="1.0.0",
    capabilities=AgentCapabilities(streaming=False, pushNotifications=False),
    defaultInputModes=["text/plain"],
    defaultOutputModes=["text/plain", "application/json"],
    skills=[
        AgentSkill(
            id="add",
            name="Addition",
            description="Add two numbers together.",
            tags=["math", "arithmetic"],
            examples=["What is 10 + 5?", "Add 3 and 7"],
        ),
        AgentSkill(
            id="subtract",
            name="Subtraction",
            description="Subtract one number from another.",
            tags=["math", "arithmetic"],
            examples=["Subtract 3 from 9", "9 - 4"],
        ),
        AgentSkill(
            id="multiply",
            name="Multiplication",
            description="Multiply two numbers together.",
            tags=["math", "arithmetic"],
            examples=["Multiply 4 by 7", "3 * 8"],
        ),
        AgentSkill(
            id="divide",
            name="Division",
            description="Divide one number by another.",
            tags=["math", "arithmetic"],
            examples=["Divide 100 by 4", "100 / 5"],
        ),
    ],
)


# ─────────────────────────────────────────────────────────────────────────────
# Intent parser — turns a natural-language string into (op, a, b)
# ─────────────────────────────────────────────────────────────────────────────
_NUMBER = r"[-+]?\d+(?:\.\d+)?"

_PATTERNS = [
    # operator-symbol forms:  "10 + 5",  "3.5 * 8"
    (re.compile(rf"({_NUMBER})\s*\+\s*({_NUMBER})"), "add"),
    (re.compile(rf"({_NUMBER})\s*-\s*({_NUMBER})"), "subtract"),
    (re.compile(rf"({_NUMBER})\s*[x*×]\s*({_NUMBER})"), "multiply"),
    (re.compile(rf"({_NUMBER})\s*[/÷]\s*({_NUMBER})"), "divide"),
    # word forms
    (re.compile(rf"add\s+({_NUMBER})\s+and\s+({_NUMBER})", re.I), "add"),
    (re.compile(rf"subtract\s+({_NUMBER})\s+from\s+({_NUMBER})", re.I), "subtract_rev"),
    (re.compile(rf"multiply\s+({_NUMBER})\s+by\s+({_NUMBER})", re.I), "multiply"),
    (re.compile(rf"divide\s+({_NUMBER})\s+by\s+({_NUMBER})", re.I), "divide"),
    # "what is X + Y" / "calculate X + Y"
    (re.compile(rf"(?:what is|calculate|compute)\s+({_NUMBER})\s*\+\s*({_NUMBER})", re.I), "add"),
    (re.compile(rf"(?:what is|calculate|compute)\s+({_NUMBER})\s*-\s*({_NUMBER})", re.I), "subtract"),
    (re.compile(rf"(?:what is|calculate|compute)\s+({_NUMBER})\s*[*x×]\s*({_NUMBER})", re.I), "multiply"),
    (re.compile(rf"(?:what is|calculate|compute)\s+({_NUMBER})\s*[/÷]\s*({_NUMBER})", re.I), "divide"),
]


def parse_expression(text: str):
    """
    Returns (operation, a, b) or None if no expression is found.
    For 'subtract_rev', a and b are swapped so the math is correct.
    """
    for pattern, op in _PATTERNS:
        m = pattern.search(text)
        if m:
            a, b = float(m.group(1)), float(m.group(2))
            if op == "subtract_rev":
                # "subtract 3 FROM 9"  →  9 − 3
                return "subtract", b, a
            return op, a, b
    return None


def compute(op: str, a: float, b: float):
    """Returns (result, error_message)."""
    if op == "add":
        return a + b, None
    if op == "subtract":
        return a - b, None
    if op == "multiply":
        return a * b, None
    if op == "divide":
        if b == 0:
            return None, "Division by zero is undefined."
        return a / b, None
    return None, f"Unknown operation: {op}"


# ─────────────────────────────────────────────────────────────────────────────
# Agent Executor
# ─────────────────────────────────────────────────────────────────────────────
class CalculatorAgentExecutor(AgentExecutor):
    """Parses arithmetic expressions and returns results."""

    async def execute(
        self,
        context: RequestContext,
        event_queue: EventQueue,
    ) -> None:
        user_text = _extract_text(context.message.parts)
        print(f"[Calculator] Received: {user_text!r}")

        parsed = parse_expression(user_text)

        # ── Case 1: No recognisable expression → ask user to clarify ─────────
        if parsed is None:
            await event_queue.enqueue_event(
                TaskStatusUpdateEvent(
                    context_id=context.context_id,
                    task_id=context.task_id,
                    status=TaskStatus(
                        state=TaskState.input_required,
                        message=Message(
                            messageId=str(uuid.uuid4()),
                            role=Role.agent,
                            parts=[
                                Part(
                                    root=TextPart(
                                        text=(
                                            "I couldn't parse a math expression from your input. "
                                            "Try: 'What is 10 + 5?' or 'Divide 100 by 4'."
                                        )
                                    )
                                )
                            ],
                        ),
                    ),
                    final=True,
                )
            )
            return

        op, a, b = parsed
        result, error = compute(op, a, b)

        # ── Case 2: Computation error (e.g. division by zero) ─────────────────
        if error:
            await event_queue.enqueue_event(
                TaskStatusUpdateEvent(
                    context_id=context.context_id,
                    task_id=context.task_id,
                    status=TaskStatus(
                        state=TaskState.failed,
                        message=Message(
                            messageId=str(uuid.uuid4()),
                            role=Role.agent,
                            parts=[Part(root=TextPart(text=f"Error: {error}"))],
                        ),
                    ),
                    final=True,
                )
            )
            return

        # ── Case 3: Success — emit two parts in a single artifact ─────────────
        # Part 1: human-readable answer (TextPart)
        # Part 2: structured data (DataPart) — useful for downstream agents
        op_symbol = {
            "add": "+", "subtract": "−", "multiply": "×", "divide": "÷"
        }[op]

        # Format nicely: drop ".0" for whole numbers
        def fmt(n):
            return int(n) if n == int(n) else n

        human_answer = f"{fmt(a)} {op_symbol} {fmt(b)} = {fmt(result)}"

        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                artifact=Artifact(
                    artifactId=str(uuid.uuid4()),
                    name="calculation-result",
                    parts=[
                        # Text representation
                        Part(root=TextPart(text=human_answer)),
                        # Structured JSON — other agents can consume this
                        Part(
                            root=DataPart(
                                data={
                                    "operation": op,
                                    "operandA": a,
                                    "operandB": b,
                                    "result": result,
                                    "expression": f"{fmt(a)} {op_symbol} {fmt(b)}",
                                }
                            )
                        ),
                    ],
                ),
                last_chunk=True,
                append=False,
            )
        )

        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(state=TaskState.completed),
                final=True,
            )
        )
        print(f"[Calculator] Result: {human_answer}")

    async def cancel(
        self,
        context: RequestContext,
        event_queue: EventQueue,
    ) -> None:
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(state=TaskState.canceled),
                final=True,
            )
        )


# ─────────────────────────────────────────────────────────────────────────────
# Helpers & bootstrap
# ─────────────────────────────────────────────────────────────────────────────
def _extract_text(parts) -> str:
    return " ".join(
        p.root.text for p in parts if hasattr(p.root, "text")
    ) or "(empty)"


def create_app():
    handler = DefaultRequestHandler(
        agent_executor=CalculatorAgentExecutor(),
        task_store=InMemoryTaskStore(),
    )
    return A2AStarletteApplication(
        agent_card=AGENT_CARD,
        http_handler=handler,
    ).build()


if __name__ == "__main__":
    print("Starting Calculator Agent on http://localhost:9998")
    uvicorn.run(create_app(), host="0.0.0.0", port=9998)
