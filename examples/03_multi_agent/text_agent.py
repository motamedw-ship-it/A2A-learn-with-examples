"""
Example 03 — Multi-Agent Orchestrator / Text Sub-Agent
========================================================
Handles text operations: word count, character count, reverse, upper/lower.

Port: 9002
See math_agent.py and orchestrator.py for the full picture.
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

PORT = 9002

AGENT_CARD = AgentCard(
    name="Text Sub-Agent",
    description="Handles text operations: word count, char count, reverse, uppercase, lowercase.",
    url=f"http://localhost:{PORT}/",
    version="1.0.0",
    capabilities=AgentCapabilities(streaming=False),
    defaultInputModes=["text/plain"],
    defaultOutputModes=["text/plain", "application/json"],
    skills=[
        AgentSkill(
            id="word_count",
            name="Word Count",
            description="Count words in a text.",
            tags=["text"],
            examples=["How many words in: Hello world"],
        ),
        AgentSkill(
            id="char_count",
            name="Character Count",
            description="Count characters in a text.",
            tags=["text"],
            examples=["Count characters in: Hello"],
        ),
        AgentSkill(
            id="reverse",
            name="Reverse Text",
            description="Reverse the characters in a string.",
            tags=["text"],
            examples=["Reverse: Hello"],
        ),
        AgentSkill(
            id="uppercase",
            name="Uppercase",
            description="Convert text to UPPERCASE.",
            tags=["text"],
            examples=["Uppercase: hello world"],
        ),
        AgentSkill(
            id="lowercase",
            name="Lowercase",
            description="Convert text to lowercase.",
            tags=["text"],
            examples=["Lowercase: HELLO WORLD"],
        ),
    ],
)


def _detect_operation(text: str):
    """
    Detect which text operation the user wants.

    Returns (operation, target_text) or (None, None).
    """
    low = text.lower()

    def _target(keyword):
        """Extract text after a keyword like 'reverse: ...'."""
        idx = low.find(keyword)
        if idx == -1:
            return text.strip()
        after = text[idx + len(keyword):].strip(" :\"'")
        return after if after else text.strip()

    if any(k in low for k in ["word count", "count words", "how many words"]):
        return "word_count", _target("words")
    if any(k in low for k in ["char count", "count char", "how many char", "character count"]):
        return "char_count", _target("char")
    if "reverse" in low:
        return "reverse", _target("reverse")
    if any(k in low for k in ["uppercase", "upper case", "all caps"]):
        return "uppercase", _target("uppercase")
    if any(k in low for k in ["lowercase", "lower case"]):
        return "lowercase", _target("lowercase")

    return None, None


class TextAgentExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        user_text = " ".join(
            p.root.text for p in context.message.parts if hasattr(p.root, "text")
        )
        print(f"[TextAgent] Received: {user_text!r}")

        op, target = _detect_operation(user_text)

        if op is None:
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
                                            "I can handle: word count, char count, reverse, "
                                            "uppercase, lowercase. "
                                            "Example: 'Reverse: Hello World'"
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

        # Perform the operation
        if op == "word_count":
            count = len(target.split())
            human = f"'{target}' has {count} word{'s' if count != 1 else ''}."
            data = {"operation": op, "input": target, "word_count": count}
        elif op == "char_count":
            count = len(target)
            human = f"'{target}' has {count} character{'s' if count != 1 else ''}."
            data = {"operation": op, "input": target, "char_count": count}
        elif op == "reverse":
            rev = target[::-1]
            human = f"Reversed: '{rev}'"
            data = {"operation": op, "input": target, "result": rev}
        elif op == "uppercase":
            up = target.upper()
            human = f"Uppercase: '{up}'"
            data = {"operation": op, "input": target, "result": up}
        elif op == "lowercase":
            lo = target.lower()
            human = f"Lowercase: '{lo}'"
            data = {"operation": op, "input": target, "result": lo}

        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                context_id=context.context_id,
                task_id=context.task_id,
                artifact=Artifact(
                    artifactId=str(uuid.uuid4()),
                    parts=[
                        Part(root=TextPart(text=human)),
                        Part(root=DataPart(data=data)),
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
        print(f"[TextAgent] Result: {human}")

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
        agent_executor=TextAgentExecutor(),
        task_store=InMemoryTaskStore(),
    )
    app = A2AStarletteApplication(
        agent_card=AGENT_CARD, http_handler=handler
    ).build()
    print(f"Text Sub-Agent running on http://localhost:{PORT}")
    uvicorn.run(app, host="0.0.0.0", port=PORT)
