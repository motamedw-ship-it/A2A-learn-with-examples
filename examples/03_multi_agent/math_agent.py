"""
Example 03 — Multi-Agent Orchestrator / Math Sub-Agent
========================================================
This file is one of three servers in the multi-agent example:

    math_agent.py    ← YOU ARE HERE  (port 9001)
    text_agent.py    (port 9002)
    orchestrator.py  (port 9000)  ← the entry point for the client

Architecture
------------
                  ┌──────────────────┐
    Client ──────▶│  Orchestrator    │ :9000
                  │  (routes intent) │
                  └────────┬─────────┘
                           │
              ┌────────────▼────────────┐
              │                         │
    ┌─────────▼──────────┐   ┌──────────▼──────────┐
    │   Math Agent       │   │   Text Agent         │
    │  add/sub/mul/div   │   │  word-count/reverse  │
    │  :9001             │   │  :9002               │
    └────────────────────┘   └─────────────────────┘

What you will learn
-------------------
* How to build a specialised sub-agent that only handles one domain.
* How the Orchestrator (a normal AgentExecutor) calls other agents
  over HTTP using A2AClient — this IS the core A2A pattern.
* How context flows from a human user → orchestrator → sub-agent → back.

Run (three separate terminals)
------
    # Terminal 1
    python examples/03_multi_agent/math_agent.py

    # Terminal 2
    python examples/03_multi_agent/text_agent.py

    # Terminal 3
    python examples/03_multi_agent/orchestrator.py

Then in a fourth terminal:
    python examples/03_multi_agent/client.py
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

PORT = 9001

AGENT_CARD = AgentCard(
    name="Math Sub-Agent",
    description="Handles arithmetic calculations: add, subtract, multiply, divide.",
    url=f"http://localhost:{PORT}/",
    version="1.0.0",
    capabilities=AgentCapabilities(streaming=False),
    defaultInputModes=["text/plain"],
    defaultOutputModes=["text/plain", "application/json"],
    skills=[
        AgentSkill(
            id="arithmetic",
            name="Arithmetic",
            description="Evaluate an arithmetic expression.",
            tags=["math"],
            examples=["10 + 5", "100 / 4", "3 * 7"],
        )
    ],
)

_NUM = r"[-+]?\d+(?:\.\d+)?"
_OPS = [
    (re.compile(rf"({_NUM})\s*\+\s*({_NUM})"), "add"),
    (re.compile(rf"({_NUM})\s*-\s*({_NUM})"), "subtract"),
    (re.compile(rf"({_NUM})\s*[x*×]\s*({_NUM})"), "multiply"),
    (re.compile(rf"({_NUM})\s*[/÷]\s*({_NUM})"), "divide"),
]


def _parse(text: str):
    for pat, op in _OPS:
        m = pat.search(text)
        if m:
            return op, float(m.group(1)), float(m.group(2))
    return None, None, None


def _compute(op, a, b):
    if op == "add":
        return a + b, None
    if op == "subtract":
        return a - b, None
    if op == "multiply":
        return a * b, None
    if op == "divide":
        if b == 0:
            return None, "Division by zero"
        return a / b, None
    return None, f"Unknown op: {op}"


class MathAgentExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        text = " ".join(
            p.root.text for p in context.message.parts if hasattr(p.root, "text")
        )
        op, a, b = _parse(text)

        if op is None:
            await event_queue.enqueue_event(
                TaskStatusUpdateEvent(
                    context_id=context.context_id,
                    task_id=context.task_id,
                    status=TaskStatus(
                        state=TaskState.failed,
                        message=Message(
                            messageId=str(uuid.uuid4()),
                            role=Role.agent,
                            parts=[Part(root=TextPart(text="No arithmetic expression found."))],
                        ),
                    ),
                    final=True,
                )
            )
            return

        result, err = _compute(op, a, b)
        if err:
            await event_queue.enqueue_event(
                TaskStatusUpdateEvent(
                    context_id=context.context_id,
                    task_id=context.task_id,
                    status=TaskStatus(
                        state=TaskState.failed,
                        message=Message(
                            messageId=str(uuid.uuid4()),
                            role=Role.agent,
                            parts=[Part(root=TextPart(text=err))],
                        ),
                    ),
                    final=True,
                )
            )
            return

        sym = {"add": "+", "subtract": "−", "multiply": "×", "divide": "÷"}[op]
        fmt = lambda n: int(n) if n == int(n) else n
        answer = f"{fmt(a)} {sym} {fmt(b)} = {fmt(result)}"

        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                artifact=Artifact(
                    artifactId=str(uuid.uuid4()),
                    parts=[
                        Part(root=TextPart(text=answer)),
                        Part(root=DataPart(data={"op": op, "a": a, "b": b, "result": result})),
                    ],
                ),
                last_chunk=True,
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

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(state=TaskState.canceled),
                final=True,
            )
        )


if __name__ == "__main__":
    handler = DefaultRequestHandler(
        agent_executor=MathAgentExecutor(),
        task_store=InMemoryTaskStore(),
    )
    app = A2AStarletteApplication(
        agent_card=AGENT_CARD, http_handler=handler
    ).build()
    print(f"Math Sub-Agent running on http://localhost:{PORT}")
    uvicorn.run(app, host="0.0.0.0", port=PORT)
