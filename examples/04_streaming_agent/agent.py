"""
Example 04 — Streaming Agent (Server)
========================================
Shows how to emit multiple events over time so the client receives
real-time progress updates via Server-Sent Events (SSE).

What you will learn
-------------------
* How to emit multiple TaskStatusUpdateEvents (progress messages).
* How to emit partial TaskArtifactUpdateEvents (streaming artifact chunks).
* The difference between  lastChunk=False  (more coming) and  lastChunk=True.
* How to set capabilities=AgentCapabilities(streaming=True) to advertise
  streaming support in the Agent Card.

Simulated task
--------------
The agent pretends to "analyse" a text by going through three phases:
    Phase 1 — Tokenising     (0.5 s)
    Phase 2 — Analysing      (1.0 s)
    Phase 3 — Generating report (1.5 s)

It streams a partial artifact chunk after each phase, then finalises.

Run
---
    python examples/04_streaming_agent/agent.py

Then:
    python examples/04_streaming_agent/client.py
"""

import asyncio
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
    Message,
    Part,
    Role,
    TaskState,
    TaskStatus,
    TaskArtifactUpdateEvent,
    TaskStatusUpdateEvent,
    TextPart,
)

PORT = 9997

AGENT_CARD = AgentCard(
    name="Streaming Analysis Agent",
    description=(
        "Performs a multi-phase text analysis and streams progress updates "
        "in real time. Demonstrates Server-Sent Events (SSE) streaming."
    ),
    url=f"http://localhost:{PORT}/",
    version="1.0.0",
    capabilities=AgentCapabilities(
        streaming=True,          # ← advertise SSE support
        pushNotifications=False,
    ),
    defaultInputModes=["text/plain"],
    defaultOutputModes=["text/plain"],
    skills=[
        AgentSkill(
            id="analyse",
            name="Text Analysis",
            description="Analyses text in multiple phases and streams progress.",
            tags=["nlp", "streaming", "analysis"],
            examples=["Analyse: The quick brown fox", "analyse this: Hello World"],
        )
    ],
)


class StreamingAgentExecutor(AgentExecutor):
    """
    Processes a request in three phases, emitting events after each one.

    Event sequence emitted:
        1. TaskStatusUpdateEvent  state=working  "Phase 1: Tokenising..."
        2. TaskArtifactUpdateEvent  chunk 1/3   lastChunk=False
        3. TaskStatusUpdateEvent  state=working  "Phase 2: Analysing..."
        4. TaskArtifactUpdateEvent  chunk 2/3   lastChunk=False
        5. TaskStatusUpdateEvent  state=working  "Phase 3: Building report..."
        6. TaskArtifactUpdateEvent  chunk 3/3   lastChunk=True
        7. TaskStatusUpdateEvent  state=completed  final=True
    """

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        user_text = " ".join(
            p.root.text for p in context.message.parts if hasattr(p.root, "text")
        )

        # Extract the text to analyse (strip "analyse:" prefix if present)
        text_to_analyse = user_text
        for prefix in ["analyse:", "analyze:", "analyse this:", "analyze this:"]:
            if user_text.lower().startswith(prefix):
                text_to_analyse = user_text[len(prefix):].strip()
                break

        artifact_id = str(uuid.uuid4())  # single artifact, built in chunks
        print(f"[StreamingAgent] Starting analysis of: {text_to_analyse!r}")

        # ── Phase 1: Tokenise ────────────────────────────────────────────────
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(
                    state=TaskState.working,
                    message=Message(
                        messageId=str(uuid.uuid4()),
                        role=Role.agent,
                        parts=[Part(root=TextPart(text="Phase 1/3: Tokenising text..."))],
                    ),
                ),
                final=False,
            )
        )

        await asyncio.sleep(0.5)  # simulate work
        words = text_to_analyse.split()
        tokens_report = (
            f"=== Tokenisation ===\n"
            f"Input   : {text_to_analyse}\n"
            f"Tokens  : {words}\n"
            f"Count   : {len(words)} words\n\n"
        )

        # First chunk — append=False starts a new artifact
        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                artifact=Artifact(
                    artifactId=artifact_id,
                    name="analysis-report",
                    parts=[Part(root=TextPart(text=tokens_report))],
                ),
                last_chunk=False,  # more chunks coming
                append=False,      # start fresh
            )
        )

        # ── Phase 2: Analyse ─────────────────────────────────────────────────
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(
                    state=TaskState.working,
                    message=Message(
                        messageId=str(uuid.uuid4()),
                        role=Role.agent,
                        parts=[Part(root=TextPart(text="Phase 2/3: Analysing structure..."))],
                    ),
                ),
                final=False,
            )
        )

        await asyncio.sleep(1.0)
        avg_len = sum(len(w) for w in words) / len(words) if words else 0
        unique_words = len(set(w.lower() for w in words))
        structure_report = (
            f"=== Structure Analysis ===\n"
            f"Unique words    : {unique_words}\n"
            f"Avg word length : {avg_len:.1f} chars\n"
            f"Longest word    : {max(words, key=len, default='N/A')}\n\n"
        )

        # Second chunk — append=True continues the same artifact
        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                artifact=Artifact(
                    artifactId=artifact_id,
                    parts=[Part(root=TextPart(text=structure_report))],
                ),
                last_chunk=False,
                append=True,  # append to existing artifact
            )
        )

        # ── Phase 3: Build final report ──────────────────────────────────────
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                status=TaskStatus(
                    state=TaskState.working,
                    message=Message(
                        messageId=str(uuid.uuid4()),
                        role=Role.agent,
                        parts=[Part(root=TextPart(text="Phase 3/3: Building final report..."))],
                    ),
                ),
                final=False,
            )
        )

        await asyncio.sleep(1.5)
        chars = sum(len(w) for w in words)
        verdict = (
            "short text" if len(words) < 5
            else "medium text" if len(words) < 20
            else "long text"
        )
        summary_report = (
            f"=== Summary ===\n"
            f"Total characters : {chars}\n"
            f"Vocabulary density: {unique_words / len(words) * 100:.0f}%\n"
            f"Classification   : {verdict}\n"
        )

        # Final chunk — last_chunk=True closes the artifact
        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                artifact=Artifact(
                    artifactId=artifact_id,
                    parts=[Part(root=TextPart(text=summary_report))],
                ),
                last_chunk=True,  # ← this is the last chunk
                append=True,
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
        print("[StreamingAgent] Analysis complete.")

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
        agent_executor=StreamingAgentExecutor(),
        task_store=InMemoryTaskStore(),
    )
    app = A2AStarletteApplication(
        agent_card=AGENT_CARD, http_handler=handler
    ).build()
    print(f"Streaming Analysis Agent running on http://localhost:{PORT}")
    uvicorn.run(app, host="0.0.0.0", port=PORT)
