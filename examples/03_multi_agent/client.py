"""
Example 03 — Multi-Agent Orchestrator (Client)
================================================
Sends varied requests to the Orchestrator and shows how it routes them.

The client only talks to the Orchestrator (port 9000). It has no knowledge
of the sub-agents — that's the orchestrator's job.

Prerequisites
-------------
All three servers must be running (in separate terminals):
    python examples/03_multi_agent/math_agent.py
    python examples/03_multi_agent/text_agent.py
    python examples/03_multi_agent/orchestrator.py

Run
---
    python examples/03_multi_agent/client.py
"""

import asyncio
import uuid

from a2a.client import ClientFactory, ClientConfig
from a2a.types import (
    Message,
    Part,
    Role,
    Task,
    TaskState,
    TextPart,
)

ORCHESTRATOR_URL = "http://localhost:9000"

QUERIES = [
    # Math queries → will be routed to Math Agent
    "What is 15 + 27?",
    "Multiply 8 by 9",
    "Divide 144 by 12",
    "100 - 37",
    # Text queries → will be routed to Text Agent
    "Reverse: Hello World",
    "Count words in: The quick brown fox jumped over the lazy dog",
    "Uppercase: hello a2a world",
    # Ambiguous → orchestrator will ask for clarification
    "Can you help me?",
]


async def main():
    config = ClientConfig(streaming=False)
    client = await ClientFactory.connect(ORCHESTRATOR_URL, client_config=config)

    card = await client.get_card()
    print(f"Connected to: {card.name}")
    print("=" * 60)

    for query in QUERIES:
        print(f"\nQuery   : {query!r}")

        msg = Message(
            messageId=str(uuid.uuid4()),
            role=Role.user,
            parts=[Part(root=TextPart(text=query))],
        )

        async for event in client.send_message(msg):
            if isinstance(event, Message):
                print(f"Reply   : {event}")
                continue

            task, update = event
            state = task.status.state

            if state == TaskState.completed and task.artifacts:
                for artifact in task.artifacts:
                    for part in artifact.parts:
                        if hasattr(part.root, "text"):
                            print(f"Answer  : {part.root.text}")

            elif state == TaskState.input_required:
                status_msg = task.status.message
                clarify = " ".join(
                    p.root.text for p in status_msg.parts if hasattr(p.root, "text")
                ) if status_msg else "Clarification needed."
                print(f"Needs more info: {clarify}")

            elif state == TaskState.failed:
                status_msg = task.status.message
                err = " ".join(
                    p.root.text for p in status_msg.parts if hasattr(p.root, "text")
                ) if status_msg else "Unknown error."
                print(f"Error: {err}")

    print("\n" + "=" * 60)
    print("Done.")


if __name__ == "__main__":
    asyncio.run(main())
