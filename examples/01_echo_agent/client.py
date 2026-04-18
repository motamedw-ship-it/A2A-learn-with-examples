"""
Example 01 — Echo Agent (Client)
=================================
Demonstrates how to talk to an A2A agent from Python.

What you will learn
-------------------
* How A2AClient discovers an agent via its Agent Card.
* How to build a SendMessageRequest.
* How to interpret the Task response (artifacts + state).

Prerequisites
-------------
The Echo Agent server must be running:
    python examples/01_echo_agent/agent.py

Run
---
    python examples/01_echo_agent/client.py
"""

import asyncio
import uuid

from a2a.client import ClientFactory, ClientConfig
from a2a.types import (
    Message,
    Part,
    Role,
    Task,
    TextPart,
)


AGENT_URL = "http://localhost:9999"


# ─────────────────────────────────────────────────────────────────────────────
# Helper — build a user message from a plain string
# ─────────────────────────────────────────────────────────────────────────────
def user_message(text: str) -> Message:
    """
    Constructs a user-role Message with a single TextPart.

    The A2A message model:
        Message
          ├── role  : "user" | "agent"
          └── parts : list[Part]
                        └── Part.root : TextPart | FilePart | DataPart
    """
    return Message(
        messageId=str(uuid.uuid4()),
        role=Role.user,
        parts=[Part(root=TextPart(text=text))],
    )


# ─────────────────────────────────────────────────────────────────────────────
# Helper — extract text from an artifact or message
# ─────────────────────────────────────────────────────────────────────────────
def extract_text(parts) -> str:
    return " ".join(
        p.root.text for p in parts if hasattr(p.root, "text")
    )


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
async def main():
    # ── Step 1: Connect to the agent ──────────────────────────────────────
    # ClientFactory.connect fetches /.well-known/agent.json to discover
    # the agent's capabilities, then returns a ready-to-use Client.
    config = ClientConfig(streaming=False)
    client = await ClientFactory.connect(AGENT_URL, client_config=config)

    card = await client.get_card()
    print(f"Connected to agent  : {card.name!r}")
    print(f"Description         : {card.description}")
    print(f"Skills              : {[s.id for s in card.skills]}")
    print()

    # ── Step 2: Send messages ─────────────────────────────────────────────
    texts_to_send = [
        "Hello, A2A world!",
        "Can you echo this back?",
        "Testing 1 2 3",
    ]

    for text in texts_to_send:
        msg = user_message(text)
        print(f"Sending  → {text!r}")

        # send_message() returns an async iterator of events.
        # Each event is either a (Task, event) tuple or a Message.
        async for event in client.send_message(msg):
            if isinstance(event, Message):
                # Direct Message response (stateless agents)
                print(f"Message  → {extract_text(event.parts)!r}")
            else:
                # (Task, update_event) tuple — task-based agents
                task, update = event
                print(f"Task ID  → {task.id}")
                print(f"State    → {task.status.state}")
                if task.artifacts:
                    for artifact in task.artifacts:
                        text_out = extract_text(artifact.parts)
                        print(f"Artifact → {text_out!r}")

        print()


if __name__ == "__main__":
    asyncio.run(main())
