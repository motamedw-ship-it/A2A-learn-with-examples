"""
Example 03 — Multi-Agent Orchestrator
========================================
The Orchestrator is itself a full A2A agent.  It:
  1. Receives a message from the human client.
  2. Classifies the intent (math vs text).
  3. Calls the appropriate sub-agent over HTTP using A2AClient.
  4. Packages the sub-agent's response as its own artifact.

This demonstrates the core A2A design principle:
    "Agents are autonomous services. Orchestration is just one agent
     talking to another using the same A2A protocol."

Port  : 9000
Delegates to:
    Math Sub-Agent  http://localhost:9001
    Text Sub-Agent  http://localhost:9002
"""

import uuid
import asyncio
import uvicorn
import httpx

from a2a.client import ClientFactory, ClientConfig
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
    Message,
    Part,
    Role,
    Task,
    TaskState,
    TaskStatus,
    TaskArtifactUpdateEvent,
    TaskStatusUpdateEvent,
    TextPart,
)

PORT = 9000
MATH_AGENT_URL = "http://localhost:9001"
TEXT_AGENT_URL = "http://localhost:9002"

AGENT_CARD = AgentCard(
    name="Orchestrator Agent",
    description=(
        "Routes requests to specialised sub-agents. "
        "Handles arithmetic (via Math Agent) and text operations (via Text Agent). "
        "This is the entry point for the multi-agent system."
    ),
    url=f"http://localhost:{PORT}/",
    version="1.0.0",
    capabilities=AgentCapabilities(streaming=False),
    defaultInputModes=["text/plain"],
    defaultOutputModes=["text/plain"],
    skills=[
        AgentSkill(
            id="route",
            name="Route Request",
            description=(
                "Automatically routes your request to the right specialist agent: "
                "Math Agent for arithmetic, Text Agent for text operations."
            ),
            tags=["orchestration", "routing"],
            examples=[
                "What is 10 + 5?",
                "Reverse: Hello World",
                "Divide 100 by 4",
                "Count words in: The quick brown fox",
            ],
        )
    ],
)


# ─────────────────────────────────────────────────────────────────────────────
# Intent classifier
# ─────────────────────────────────────────────────────────────────────────────
_MATH_KEYWORDS = {
    "add", "plus", "+", "subtract", "minus", "-", "multiply", "times",
    "*", "×", "divide", "/", "÷", "calculate", "compute", "math",
    "what is", "result of",
}

_TEXT_KEYWORDS = {
    "word", "words", "char", "character", "reverse", "uppercase", "lowercase",
    "upper", "lower", "count", "length",
}


def _classify(text: str) -> str:
    """Returns 'math', 'text', or 'unknown'."""
    low = text.lower()
    math_score = sum(1 for kw in _MATH_KEYWORDS if kw in low)
    text_score = sum(1 for kw in _TEXT_KEYWORDS if kw in low)

    if math_score > text_score:
        return "math"
    if text_score > 0:
        return "text"

    # Fallback: check for raw operators or digits
    import re
    if re.search(r"\d+\s*[+\-*/÷×]\s*\d+", low):
        return "math"

    return "unknown"


# ─────────────────────────────────────────────────────────────────────────────
# Sub-agent caller — the heart of A2A agent-to-agent communication
# ─────────────────────────────────────────────────────────────────────────────
async def call_sub_agent(agent_url: str, user_text: str) -> str:
    """
    Send a message to a sub-agent and return its text response.

    This is the fundamental A2A pattern:
        1. Use ClientFactory.connect to discover the sub-agent (fetches its Agent Card).
        2. Build a Message and send it.
        3. Extract the result from the Task response.
    """
    config = ClientConfig(streaming=False)
    sub_client = await ClientFactory.connect(agent_url, client_config=config)

    msg = Message(
        messageId=str(uuid.uuid4()),
        role=Role.user,
        parts=[Part(root=TextPart(text=user_text))],
    )

    async for event in sub_client.send_message(msg):
        if isinstance(event, Message):
            return " ".join(
                p.root.text for p in event.parts if hasattr(p.root, "text")
            )

        # (Task, update_event) tuple
        task, update = event
        state = task.status.state

        if state == TaskState.completed and task.artifacts:
            for artifact in task.artifacts:
                for part in artifact.parts:
                    if hasattr(part.root, "text"):
                        return part.root.text

        elif state == TaskState.failed:
            msg_obj = task.status.message
            if msg_obj:
                err_text = " ".join(
                    p.root.text for p in msg_obj.parts if hasattr(p.root, "text")
                )
                return f"Sub-agent error: {err_text}"

        elif state == TaskState.input_required:
            msg_obj = task.status.message
            if msg_obj:
                req_text = " ".join(
                    p.root.text for p in msg_obj.parts if hasattr(p.root, "text")
                )
                return f"Sub-agent needs more info: {req_text}"

    return "(No result from sub-agent)"


# ─────────────────────────────────────────────────────────────────────────────
# Orchestrator Executor
# ─────────────────────────────────────────────────────────────────────────────
class OrchestratorExecutor(AgentExecutor):
    """
    Routes incoming requests to the correct sub-agent.

    Flow:
        receive message → classify intent → call sub-agent → relay result
    """

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        user_text = " ".join(
            p.root.text for p in context.message.parts if hasattr(p.root, "text")
        )
        print(f"[Orchestrator] Received: {user_text!r}")

        # ── Emit WORKING status so the client knows we're busy ────────────────
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(
                    state=TaskState.working,
                    message=Message(
                        messageId=str(uuid.uuid4()),
                        role=Role.agent,
                        parts=[Part(root=TextPart(text="Classifying your request..."))],
                    ),
                ),
                final=False,
            )
        )

        # ── Classify intent ───────────────────────────────────────────────────
        intent = _classify(user_text)
        print(f"[Orchestrator] Intent classified as: {intent!r}")

        if intent == "unknown":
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
                                            "I couldn't determine whether this is a math or text request. "
                                            "Examples: '10 + 5' or 'Reverse: Hello World'."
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

        # ── Delegate to sub-agent ─────────────────────────────────────────────
        target_url = MATH_AGENT_URL if intent == "math" else TEXT_AGENT_URL
        agent_name = "Math Agent" if intent == "math" else "Text Agent"

        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(
                    state=TaskState.working,
                    message=Message(
                        messageId=str(uuid.uuid4()),
                        role=Role.agent,
                        parts=[Part(root=TextPart(text=f"Delegating to {agent_name}..."))],
                    ),
                ),
                final=False,
            )
        )

        # This is the actual A2A call: Orchestrator → Sub-Agent
        sub_result = await call_sub_agent(target_url, user_text)
        print(f"[Orchestrator] Sub-agent ({agent_name}) replied: {sub_result!r}")

        # ── Return the result as an artifact ──────────────────────────────────
        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                artifact=Artifact(
                    artifactId=str(uuid.uuid4()),
                    name="orchestrator-result",
                    parts=[
                        Part(
                            root=TextPart(
                                text=f"[{agent_name}] {sub_result}"
                            )
                        )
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


# ─────────────────────────────────────────────────────────────────────────────
# Bootstrap
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    handler = DefaultRequestHandler(
        agent_executor=OrchestratorExecutor(),
        task_store=InMemoryTaskStore(),
    )
    app = A2AStarletteApplication(
        agent_card=AGENT_CARD, http_handler=handler
    ).build()
    print(f"Orchestrator running on http://localhost:{PORT}")
    print(f"  → Math Agent at {MATH_AGENT_URL}")
    print(f"  → Text Agent at {TEXT_AGENT_URL}")
    uvicorn.run(app, host="0.0.0.0", port=PORT)
