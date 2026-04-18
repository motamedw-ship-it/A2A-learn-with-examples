"""
Example 04 — Streaming Agent (Client)
========================================
Connects to the Streaming Agent and receives real-time progress events.

What you will learn
-------------------
* How to use send_message_streaming() to subscribe to SSE events.
* How to distinguish status updates from artifact chunks.
* How to reassemble a multi-chunk artifact.
* Why streaming matters for long-running tasks (UX, responsiveness).

Two modes
---------
This client shows both:
    Mode A — Streaming (SSE):  see progress in real time
    Mode B — Blocking:         wait until the task is fully complete

Prerequisites
-------------
    python examples/04_streaming_agent/agent.py

Run
---
    python examples/04_streaming_agent/client.py
"""

import asyncio
import uuid
import time

from a2a.client import ClientFactory, ClientConfig
from a2a.types import (
    Message,
    Part,
    Role,
    Task,
    TaskArtifactUpdateEvent,
    TaskState,
    TaskStatusUpdateEvent,
    TextPart,
)

AGENT_URL = "http://localhost:9997"
TEST_TEXT = "The quick brown fox jumps over the lazy dog near the riverbank"


def build_message(text: str) -> Message:
    return Message(
        messageId=str(uuid.uuid4()),
        role=Role.user,
        parts=[Part(root=TextPart(text=f"Analyse: {text}"))],
    )


# ─────────────────────────────────────────────────────────────────────────────
# Mode A — Streaming (SSE)
# ─────────────────────────────────────────────────────────────────────────────
async def demo_streaming() -> None:
    """
    Uses a streaming client — events arrive in real time as the agent works.
    Each event is a (Task, update) tuple where update is a
    TaskStatusUpdateEvent or TaskArtifactUpdateEvent.
    """
    print("\n" + "=" * 60)
    print("MODE A — STREAMING (SSE)")
    print("Events received in real time as the agent works:")
    print("=" * 60)

    config = ClientConfig(streaming=True)
    client = await ClientFactory.connect(AGENT_URL, client_config=config)

    msg = build_message(TEST_TEXT)
    start = time.perf_counter()
    assembled_artifact = ""

    async for event in client.send_message(msg):
        if isinstance(event, Message):
            continue

        task, update = event
        elapsed = time.perf_counter() - start

        if isinstance(update, TaskStatusUpdateEvent):
            status_msg = task.status.message
            if status_msg:
                msg_text = " ".join(
                    p.root.text for p in status_msg.parts
                    if hasattr(p.root, "text")
                )
                print(f"  [{elapsed:.1f}s] STATUS  [{task.status.state}] {msg_text}")
            else:
                print(f"  [{elapsed:.1f}s] STATUS  [{task.status.state}]")

            if update.final:
                print(f"\n  Task finished in {elapsed:.1f}s")

        elif isinstance(update, TaskArtifactUpdateEvent):
            chunk_text = " ".join(
                p.root.text for p in update.artifact.parts
                if hasattr(p.root, "text")
            )
            assembled_artifact += chunk_text
            print(
                f"  [{elapsed:.1f}s] ARTIFACT chunk "
                f"(last_chunk={update.last_chunk}, append={update.append}) "
                f"{len(chunk_text)} chars"
            )

    print("\n  ── Assembled Artifact ──")
    print(assembled_artifact)


# ─────────────────────────────────────────────────────────────────────────────
# Mode B — Blocking (non-streaming)
# ─────────────────────────────────────────────────────────────────────────────
async def demo_blocking() -> None:
    """
    Uses a non-streaming client — waits for the complete Task before returning.
    Simpler to use, but you get no progress updates during execution.
    """
    print("\n" + "=" * 60)
    print("MODE B — BLOCKING (waits for full Task)")
    print("=" * 60)

    config = ClientConfig(streaming=False)
    client = await ClientFactory.connect(AGENT_URL, client_config=config)

    msg = build_message(TEST_TEXT)
    start = time.perf_counter()
    print("  Waiting for agent to complete...", end="", flush=True)

    task = None
    async for event in client.send_message(msg):
        if not isinstance(event, Message):
            task, _ = event

    elapsed = time.perf_counter() - start
    print(f" done in {elapsed:.1f}s")

    if task and task.artifacts:
        full_text = ""
        for artifact in task.artifacts:
            for part in artifact.parts:
                if hasattr(part.root, "text"):
                    full_text += part.root.text

        print("\n  ── Full Artifact ──")
        print(full_text)


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
async def main():
    # Fetch the agent card to display info
    config = ClientConfig(streaming=False)
    client = await ClientFactory.connect(AGENT_URL, client_config=config)
    card = await client.get_card()
    print(f"Agent        : {card.name}")
    print(f"Streaming?   : {card.capabilities.streaming}")

    # Run both demos so you can compare the experience
    await demo_streaming()
    await demo_blocking()


if __name__ == "__main__":
    asyncio.run(main())
