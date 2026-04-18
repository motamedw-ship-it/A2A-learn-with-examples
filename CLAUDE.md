# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run an example agent (replace XX with example number)
python examples/01_echo_agent/agent.py
python examples/01_echo_agent/client.py

# Example 03 requires three servers before the client
python examples/03_multi_agent/math_agent.py     # port 9001
python examples/03_multi_agent/text_agent.py     # port 9002
python examples/03_multi_agent/orchestrator.py   # port 9000
python examples/03_multi_agent/client.py

# Example 05 pipeline agents
python examples/05_document_pipeline/agents.py extractor   # port 9011
python examples/05_document_pipeline/agents.py analyser    # port 9012
python examples/05_document_pipeline/agents.py formatter   # port 9013
python examples/05_document_pipeline/pipeline.py
```

## Architecture

This is an **A2A (Agent-to-Agent) protocol** learning repository. A2A is Google's open HTTP+JSON-RPC 2.0 standard for agent interoperability. SDK: `a2a-sdk` on PyPI.

### Every agent server follows this pattern

```
AgentCard (identity/capabilities JSON)
    +
AgentExecutor (your logic: execute() + cancel())
    +
InMemoryTaskStore (state between requests)
    +
DefaultRequestHandler (JSON-RPC routing)
    +
A2AStarletteApplication → Starlette ASGI app
    +
uvicorn (server)
```

### Every client follows this pattern

```python
async with httpx.AsyncClient() as http_client:
    client = await A2AClient.create(httpx_client=http_client, base_url=URL)
    response = await client.send_message(SendMessageRequest(...))
    # response.root is a Task or Message
```

### Core SDK imports

```python
# Types
from a2a.types import (
    AgentCard, AgentCapabilities, AgentSkill,
    Artifact, DataPart, FilePart, TextPart, Part,
    Message, MessageSendParams, Role,
    SendMessageRequest, SendStreamingMessageRequest,
    Task, TaskState, TaskArtifactUpdateEvent, TaskStatusUpdateEvent,
)
# Server
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.apps import A2AStarletteApplication
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
# Client
from a2a.client import A2AClient
```

### Part wrapping

All Part types are wrapped in a `Part` discriminated union:
```python
Part(root=TextPart(text="hello"))
Part(root=DataPart(data={"key": "value"}))
Part(root=FilePart(fileUrl="...", mediaType="..."))
```

Extract text from parts with:
```python
text = " ".join(p.root.text for p in parts if hasattr(p.root, "text"))
```

### Agent ports

| Agent | Port |
|-------|------|
| 01 Echo | 9999 |
| 02 Calculator | 9998 |
| 03 Orchestrator | 9000 |
| 03 Math sub-agent | 9001 |
| 03 Text sub-agent | 9002 |
| 04 Streaming | 9997 |
| 05 Extractor | 9011 |
| 05 Analyser | 9012 |
| 05 Formatter | 9013 |
