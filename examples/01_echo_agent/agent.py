"""
Example 01 — Echo Agent (Server)
=================================
The simplest possible A2A agent.

What it does
------------
Receives any text message from a client and replies with the same text
prefixed by "Echo: ". Nothing more — perfect for understanding the
skeleton of every A2A server.

What you will learn
-------------------
* How to write an AgentExecutor (the core logic class).
* How to define an AgentCard (the agent's public identity).
* How to wire everything into a Starlette HTTP app and run it.
* How the EventQueue works (push model for results).

Key concepts
------------
AgentCard   — JSON document published at /.well-known/agent.json
              It tells clients what this agent can do.
AgentExecutor — Your business logic. Implement execute() and cancel().
EventQueue  — Instead of returning a value, you push events into this
              queue. Events can be status updates OR artifact payloads.
InMemoryTaskStore — Stores task state between requests (dev-only).

Run
---
    python examples/01_echo_agent/agent.py

Then in another terminal:
    python examples/01_echo_agent/client.py
"""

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
    Part,
    TextPart,
    TaskState,
    TaskStatus,
    TaskStatusUpdateEvent,
    TaskArtifactUpdateEvent,
)


# ─────────────────────────────────────────────────────────────────────────────
# 1. Agent Card
#    Describes this agent to the outside world.
#    Clients fetch this from  GET /.well-known/agent.json
# ─────────────────────────────────────────────────────────────────────────────
AGENT_CARD = AgentCard(
    name="Echo Agent",
    description=(
        "Returns the user's message back, prefixed with 'Echo: '. "
        "Used as a minimal A2A server example."
    ),
    url="http://localhost:9999/",
    version="1.0.0",
    capabilities=AgentCapabilities(
        streaming=False,          # This agent does NOT stream
        pushNotifications=False,  # No webhook support
    ),
    defaultInputModes=["text/plain"],
    defaultOutputModes=["text/plain"],
    skills=[
        AgentSkill(
            id="echo",
            name="Echo",
            description="Echoes back the exact text you send.",
            tags=["demo", "echo"],
            examples=["Hello, agent!", "What is the weather?"],
        )
    ],
)


# ─────────────────────────────────────────────────────────────────────────────
# 2. Agent Executor
#    The brain of your agent. Every incoming message lands in execute().
# ─────────────────────────────────────────────────────────────────────────────
class EchoAgentExecutor(AgentExecutor):
    """Minimal AgentExecutor that echoes the user's input."""

    async def execute(
        self,
        context: RequestContext,
        event_queue: EventQueue,
    ) -> None:
        """
        Called once per incoming message/task.

        Parameters
        ----------
        context    : Holds the incoming Message and any existing Task state.
        event_queue: Push your results here — status updates and artifacts.
        """

        # ── Step A: Extract text from the incoming message ───────────────────
        # A Message has a list of Parts. Each Part can be text, a file, or
        # structured JSON data. Here we only care about text parts.
        user_text = _extract_text(context.message.parts)

        print(f"[EchoAgent] Received: {user_text!r}")

        # ── Step B: Build the response text ──────────────────────────────────
        response_text = f"Echo: {user_text}"

        # ── Step C: Emit an Artifact event ───────────────────────────────────
        # Artifacts represent the *output data* of a task (think: results).
        # You can have multiple artifacts per task (e.g. a report + a chart).
        # context_id and task_id are required in SDK 0.3.x events.
        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                artifact=Artifact(
                    artifactId=str(uuid.uuid4()),
                    name="echo-response",
                    parts=[Part(root=TextPart(text=response_text))],
                ),
                # lastChunk=True  means this artifact is complete (not streaming)
                last_chunk=True,
                append=False,
            )
        )

        # ── Step D: Signal that the task is done ─────────────────────────────
        # final=True tells the SDK to close the task.
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(state=TaskState.completed),
                final=True,
            )
        )

        print(f"[EchoAgent] Replied: {response_text!r}")

    async def cancel(
        self,
        context: RequestContext,
        event_queue: EventQueue,
    ) -> None:
        """Called when a client sends tasks/cancel."""
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(state=TaskState.canceled),
                final=True,
            )
        )


# ─────────────────────────────────────────────────────────────────────────────
# 3. Helper
# ─────────────────────────────────────────────────────────────────────────────
def _extract_text(parts) -> str:
    """Concatenate all TextPart values from a list of Parts."""
    texts = []
    for part in parts:
        # part.root is the actual typed object (TextPart / FilePart / DataPart)
        if hasattr(part.root, "text"):
            texts.append(part.root.text)
    return " ".join(texts) if texts else "(empty message)"


# ─────────────────────────────────────────────────────────────────────────────
# 4. Server bootstrap
# ─────────────────────────────────────────────────────────────────────────────
def create_app():
    """
    Wire up the executor, task store, and HTTP app.

    DefaultRequestHandler routes JSON-RPC calls to the executor.
    InMemoryTaskStore keeps task state in RAM (fine for dev/demos).
    A2AStarletteApplication creates a Starlette ASGI app that exposes:
        POST /               — JSON-RPC endpoint
        GET  /.well-known/agent.json — Agent Card
    """
    handler = DefaultRequestHandler(
        agent_executor=EchoAgentExecutor(),
        task_store=InMemoryTaskStore(),
    )
    return A2AStarletteApplication(
        agent_card=AGENT_CARD,
        http_handler=handler,
    ).build()


if __name__ == "__main__":
    print("Starting Echo Agent on http://localhost:9999")
    print("Agent Card: http://localhost:9999/.well-known/agent.json")
    uvicorn.run(create_app(), host="0.0.0.0", port=9999)
