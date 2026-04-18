"""
Example 02 — Calculator Agent (Client)
========================================
Shows how to inspect DataPart artifacts returned by an agent.

What you will learn
-------------------
* How to extract both TextPart and DataPart from an artifact.
* How to handle INPUT_REQUIRED and FAILED task states.
* How to iterate over multiple test inputs and display the results.

Prerequisites
-------------
Calculator Agent must be running:
    python examples/02_calculator_agent/agent.py

Run
---
    python examples/02_calculator_agent/client.py
"""

import asyncio
import json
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


AGENT_URL = "http://localhost:9998"

# Test inputs: valid expressions, edge cases, and an invalid input
TEST_INPUTS = [
    "What is 10 + 5?",
    "Subtract 3 from 9",
    "Multiply 4 by 7",
    "Divide 100 by 4",
    "100 / 0",                  # → division by zero (FAILED)
    "What is the weather?",     # → no expression (INPUT_REQUIRED)
    "3.5 * 8",
    "Calculate 1000 / 8",
]


def make_message(text: str) -> Message:
    return Message(
        messageId=str(uuid.uuid4()),
        role=Role.user,
        parts=[Part(root=TextPart(text=text))],
    )


def display_task(user_input: str, task: Task) -> None:
    """Pretty-print a Task response, handling all outcome states."""
    state = task.status.state

    if state == TaskState.completed:
        for artifact in task.artifacts or []:
            for part in artifact.parts:
                if hasattr(part.root, "text"):
                    print(f"  Answer: {part.root.text}")
                elif hasattr(part.root, "data"):
                    # DataPart — print the structured JSON
                    data = part.root.data
                    print(f"  JSON  : {json.dumps(data, indent=4)}")

    elif state == TaskState.input_required:
        # Agent needs more information from the user
        msg = task.status.message
        if msg:
            clarification = " ".join(
                p.root.text for p in msg.parts if hasattr(p.root, "text")
            )
            print(f"  INPUT_REQUIRED: {clarification}")

    elif state == TaskState.failed:
        msg = task.status.message
        if msg:
            error_text = " ".join(
                p.root.text for p in msg.parts if hasattr(p.root, "text")
            )
            print(f"  FAILED: {error_text}")

    else:
        print(f"  Unexpected state: {state}")


async def main():
    config = ClientConfig(streaming=False)
    client = await ClientFactory.connect(AGENT_URL, client_config=config)

    card = await client.get_card()
    print(f"Agent  : {card.name}")
    print(f"Skills : {', '.join(s.id for s in card.skills)}")
    print("─" * 50)

    for text in TEST_INPUTS:
        print(f"  Input : {text!r}")
        async for event in client.send_message(make_message(text)):
            if isinstance(event, Message):
                print(f"  Reply : {event}")
            else:
                task, update = event
                display_task(text, task)
        print()


if __name__ == "__main__":
    asyncio.run(main())
