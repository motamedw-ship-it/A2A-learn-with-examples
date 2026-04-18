# A2A (Agent-to-Agent) Protocol — Learning Repository

A hands-on guide to building **interoperable AI agents** using the
[A2A Protocol](https://a2a-protocol.org) — Google's open standard for
agent-to-agent communication.

---

## Table of Contents

1. [What is A2A?](#what-is-a2a)
2. [Core Concepts](#core-concepts)
3. [Architecture](#architecture)
4. [Installation](#installation)
5. [Examples](#examples)
6. [Use Cases](#use-cases)
7. [Protocol Reference](#protocol-reference)
8. [A2A vs Other Protocols](#a2a-vs-other-protocols)
9. [Troubleshooting](#troubleshooting)
10. [Resources](#resources)

---

## What is A2A?

**A2A (Agent-to-Agent)** is an open protocol that lets AI agents communicate
with each other, regardless of which framework or vendor built them.

Before A2A, if you had a LangChain agent and a CrewAI agent, they couldn't
talk to each other. A2A solves this by defining a common HTTP+JSON-RPC
interface that any agent can implement.

Think of it like **HTTP for agents**: just as HTTP lets any browser talk to
any web server, A2A lets any agent framework talk to any other.

```
Without A2A:                      With A2A:
                                        
 LangChain ──✗── CrewAI           LangChain ──────▶ A2A ◀──── CrewAI
 AutoGen   ──✗── Gemini            AutoGen   ──────▶ A2A ◀──── Gemini
 Custom    ──✗── GPT               Custom    ──────▶ A2A ◀──── GPT
                                  
 (incompatible interfaces)        (universal interface)
```

### Key Properties

| Property | Description |
|----------|-------------|
| **Transport** | HTTP + JSON-RPC 2.0 (also gRPC) |
| **Discovery** | Agent Card served at `/.well-known/agent.json` |
| **Streaming** | Server-Sent Events (SSE) for real-time updates |
| **Auth** | API keys, OAuth2, mTLS — declared in the Agent Card |
| **Framework** | Any language, any LLM, any framework |

---

## Core Concepts

### 1. Agent Card

Every A2A agent publishes a JSON document at `/.well-known/agent.json`
that describes what it can do. Think of it as the agent's "business card".

```json
{
  "name": "Calculator Agent",
  "description": "Performs arithmetic calculations.",
  "url": "http://localhost:9998/",
  "version": "1.0.0",
  "capabilities": {
    "streaming": false,
    "pushNotifications": false
  },
  "skills": [
    {
      "id": "add",
      "name": "Addition",
      "description": "Add two numbers.",
      "examples": ["What is 10 + 5?"]
    }
  ]
}
```

Clients fetch this card to discover:
- What skills the agent has
- Whether it supports streaming
- What authentication it requires
- What input/output formats it accepts

---

### 2. Tasks

A **Task** is the unit of work in A2A. When a client sends a message,
the agent creates (or continues) a Task to track the work.

```
Task lifecycle:

  SUBMITTED ──▶ WORKING ──▶ COMPLETED
                  │
                  ├──▶ INPUT_REQUIRED  (agent needs more info)
                  ├──▶ AUTH_REQUIRED   (credentials needed)
                  ├──▶ FAILED          (error occurred)
                  └──▶ CANCELED        (client cancelled)
```

Each Task has:
- A unique `id`
- A `contextId` (groups related tasks, like a conversation)
- A `state` (from the lifecycle above)
- A list of `messages` (the conversation history)
- A list of `artifacts` (the outputs)

---

### 3. Messages

Messages are the conversation turns between user and agent.

```
Message
 ├── role: "user" | "agent"
 └── parts: [Part, ...]
              ├── TextPart   → plain text
              ├── FilePart   → file URL or base64-encoded bytes
              └── DataPart   → structured JSON object
```

**TextPart** — plain text:
```python
Part(root=TextPart(text="What is 10 + 5?"))
```

**DataPart** — structured data (great for passing between agents):
```python
Part(root=DataPart(data={"word_count": 42, "language": "en"}))
```

**FilePart** — file reference or inline bytes:
```python
Part(root=FilePart(fileUrl="https://example.com/report.pdf", mediaType="application/pdf"))
# or inline:
Part(root=FilePart(bytes="SGVsbG8=", mediaType="text/plain"))
```

---

### 4. Artifacts

**Artifacts** represent the output *data* of a task — the result the
agent produced. The distinction matters:

| Messages | Artifacts |
|----------|-----------|
| Conversation turns | Task outputs |
| "Processing your request..." | The actual result |
| Status updates | Data files, reports, structured results |
| Ephemeral | Persistent, retrievable |

An agent can emit multiple artifacts (e.g. a report + a data file),
and each artifact can have multiple parts (text + JSON).

---

### 5. Streaming (SSE)

For long-running tasks, agents can stream events as they work:

```
Client                            Agent
  │                                │
  │── tasks/sendSubscribe ────────▶│
  │                                │ (starts working)
  │◀─── TaskStatusUpdateEvent ─────│  "Phase 1/3: Tokenising..."
  │◀─── TaskArtifactUpdateEvent ───│  (chunk 1, lastChunk=false)
  │◀─── TaskStatusUpdateEvent ─────│  "Phase 2/3: Analysing..."
  │◀─── TaskArtifactUpdateEvent ───│  (chunk 2, lastChunk=false)
  │◀─── TaskArtifactUpdateEvent ───│  (chunk 3, lastChunk=true)
  │◀─── TaskStatusUpdateEvent ─────│  state=COMPLETED, final=true
  │                                │
```

Events are delivered as Server-Sent Events (SSE) — a standard HTTP
feature that keeps the connection open and pushes data as it arrives.

---

### 6. Push Notifications (Webhooks)

For very long tasks (minutes/hours), the client can register a webhook
URL. The agent POSTs updates to that URL instead of keeping the HTTP
connection open.

```
Client                            Agent
  │── tasks/pushNotification/set ▶│  "POST to https://my-server.com/callback"
  │── tasks/sendSubscribe ────────▶│
  │ (connection closes)            │ (agent continues working...)
  │                                │
  │◀──────── POST /callback ───────│  (hours later) result arrives
```

---

## Architecture

### Single Agent

```
┌──────────────────────────────────────────────────────┐
│  A2A Agent Server                                    │
│                                                      │
│  GET /.well-known/agent.json  ──▶ AgentCard          │
│  POST /                       ──▶ JSON-RPC Handler   │
│                                       │              │
│                               ┌───────▼──────────┐   │
│                               │  AgentExecutor   │   │
│                               │  execute()       │   │
│                               │  cancel()        │   │
│                               └───────┬──────────┘   │
│                                       │              │
│                                   EventQueue         │
│                               (push results here)    │
└──────────────────────────────────────────────────────┘
```

### Multi-Agent System

```
┌─────────────┐     A2A      ┌──────────────────┐
│   Client    │ ──────────▶  │  Orchestrator    │
└─────────────┘              │                  │
                             │  classify intent │
                             └────────┬─────────┘
                                      │
                      ┌───────────────┼────────────────┐
                      │ A2A           │ A2A             │ A2A
                      ▼               ▼                 ▼
              ┌──────────────┐ ┌──────────────┐ ┌──────────────┐
              │  Math Agent  │ │  Text Agent  │ │  Search Agent│
              └──────────────┘ └──────────────┘ └──────────────┘
```

The Orchestrator is itself a full A2A agent. Clients don't know about
the sub-agents — they only talk to the Orchestrator.

---

## Installation

```bash
# Clone / navigate to this repo
cd A2A

# Create a virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

**Python version:** 3.10 or newer is required.

**Verify the SDK is installed:**
```bash
python -c "import a2a; print('a2a-sdk OK')"
```

---

## Examples

All examples follow the same pattern:
1. Start one or more **agent servers** in separate terminals.
2. Run the **client** to send messages to the agent(s).

---

### Example 01 — Echo Agent

**Concepts:** AgentCard, AgentExecutor, EventQueue, basic Task lifecycle.

The simplest possible A2A agent. Receives text and echoes it back.

```bash
# Terminal 1 — start the agent
python examples/01_echo_agent/agent.py

# Terminal 2 — run the client
python examples/01_echo_agent/client.py
```

**What happens:**
```
Connected to agent  : 'Echo Agent'
Description         : Returns the user's message back, prefixed with 'Echo: '.

Sending  → 'Hello, A2A world!'
Task ID  → 7f3a1b2c-...
State    → completed
Artifact → 'Echo: Hello, A2A world!'
```

**Key code pattern (agent side):**
```python
class EchoAgentExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        user_text = extract_text(context.message.parts)

        # Push the result as an artifact
        await event_queue.enqueue_event(
            TaskArtifactUpdateEvent(
                artifact=Artifact(parts=[Part(root=TextPart(text=f"Echo: {user_text}"))]),
                lastChunk=True,
            )
        )
        # Signal completion
        await event_queue.enqueue_event(
            TaskStatusUpdateEvent(state=TaskState.completed, final=True)
        )
```

---

### Example 02 — Calculator Agent

**Concepts:** Multiple skills, DataPart, INPUT_REQUIRED state, FAILED state.

Parses natural-language arithmetic and returns both a human answer
and structured JSON data.

```bash
# Terminal 1
python examples/02_calculator_agent/agent.py

# Terminal 2
python examples/02_calculator_agent/client.py
```

**Expected output (excerpt):**
```
Input : 'What is 10 + 5?'
Answer: 10 + 5 = 15
JSON  : {
    "operation": "add",
    "operandA": 10.0,
    "operandB": 5.0,
    "result": 15.0,
    "expression": "10 + 5"
}

Input : '100 / 0'
✗ FAILED: Division by zero is undefined.

Input : 'What is the weather?'
⚠ INPUT_REQUIRED: I couldn't parse a math expression from your input.
```

**Key code pattern — multiple Part types in one artifact:**
```python
await event_queue.enqueue_event(
    TaskArtifactUpdateEvent(
        artifact=Artifact(
            parts=[
                Part(root=TextPart(text="10 + 5 = 15")),         # human-readable
                Part(root=DataPart(data={"result": 15, ...})),    # machine-readable
            ]
        ),
        lastChunk=True,
    )
)
```

---

### Example 03 — Multi-Agent Orchestrator

**Concepts:** Agent-to-agent calls, intent routing, A2AClient inside an executor.

Three servers — an Orchestrator and two sub-agents.

```bash
# Terminal 1
python examples/03_multi_agent/math_agent.py

# Terminal 2
python examples/03_multi_agent/text_agent.py

# Terminal 3
python examples/03_multi_agent/orchestrator.py

# Terminal 4
python examples/03_multi_agent/client.py
```

**Expected output (excerpt):**
```
Query   : 'What is 15 + 27?'
Answer  : [Math Agent] 15 + 27 = 42

Query   : 'Reverse: Hello World'
Answer  : [Text Agent] Reversed: 'dlroW olleH'

Query   : 'Count words in: The quick brown fox jumped'
Answer  : [Text Agent] 'The quick brown fox jumped' has 5 words.
```

**The key pattern — Orchestrator calling a sub-agent:**
```python
async def call_sub_agent(agent_url: str, user_text: str) -> str:
    async with httpx.AsyncClient(timeout=30) as http_client:
        # 1. Discover the sub-agent
        sub_client = await A2AClient.create(
            httpx_client=http_client,
            base_url=agent_url,
        )
        # 2. Send a message  
        request = SendMessageRequest(
            id=str(uuid.uuid4()),
            params=MessageSendParams(
                message=Message(
                    role=Role.user,
                    parts=[Part(root=TextPart(text=user_text))],
                )
            ),
        )
        # 3. Receive the Task result
        response = await sub_client.send_message(request)
        return extract_result(response)
```

---

### Example 04 — Streaming Agent

**Concepts:** SSE streaming, partial artifact chunks, progress messages.

A multi-phase analysis agent that streams progress in real time.
The client shows both streaming and blocking modes side by side.

```bash
# Terminal 1
python examples/04_streaming_agent/agent.py

# Terminal 2
python examples/04_streaming_agent/client.py
```

**Expected output:**
```
MODE A — STREAMING (SSE)
Events received in real time as the agent works:
  [0.0s] STATUS  [working] Phase 1/3: Tokenising text...
  [0.5s] ARTIFACT chunk (lastChunk=False, append=False) 87 chars
  [0.5s] STATUS  [working] Phase 2/3: Analysing structure...
  [1.5s] ARTIFACT chunk (lastChunk=False, append=True) 112 chars
  [1.5s] STATUS  [working] Phase 3/3: Building final report...
  [3.0s] ARTIFACT chunk (lastChunk=True, append=True) 96 chars
  [3.0s] STATUS  [completed]

  Task finished in 3.0s
```

**The key agent-side pattern for streaming:**
```python
# Emit partial chunks as the work progresses
await event_queue.enqueue_event(
    TaskArtifactUpdateEvent(
        artifact=Artifact(artifactId=artifact_id, parts=[...]),
        lastChunk=False,   # more chunks coming
        append=False,      # start a new artifact
    )
)
# ... more work ...
await event_queue.enqueue_event(
    TaskArtifactUpdateEvent(
        artifact=Artifact(artifactId=artifact_id, parts=[...]),
        lastChunk=True,    # final chunk
        append=True,       # append to existing artifact
    )
)
```

---

### Example 05 — Document Processing Pipeline

**Concepts:** Sequential pipeline, DataPart chaining, multi-stage orchestration.

Three agents in a linear pipeline: Extract → Analyse → Format.

```bash
# Terminal 1
python examples/05_document_pipeline/agents.py extractor

# Terminal 2
python examples/05_document_pipeline/agents.py analyser

# Terminal 3
python examples/05_document_pipeline/agents.py formatter

# Terminal 4
python examples/05_document_pipeline/pipeline.py
```

**Expected output (for the Q1 report sample):**
```
  Stage 1/3 — Extracting metadata... done (0.1s)
    → Extracted: 72 words, 4 sentences, 2 emails, 1 URLs, 8 numbers.
  Stage 2/3 — Analysing... done (0.1s)
    → Content type: Business report | Readability: Medium (score 9.2) | Vocabulary density: 82%
  Stage 3/3 — Formatting report... done (0.1s)

╔══════════════════════════════════════════╗
║         DOCUMENT ANALYSIS REPORT         ║
╚══════════════════════════════════════════╝

Title            : Q1 2024 Business Report — Acme Corp
Content Type     : Business report

── Statistics ────────────────────────────
  Words           : 72
  Sentences       : 4
  Avg sent. length: 18.0 words

── Readability ───────────────────────────
  Score           : 9.2 (Medium)
  Vocabulary      : 82% unique words

── Contact Information ───────────────────
  Emails (2): sarah.johnson@acme.com, partnerships@acme.com
  URLs (1):
    • https://acme.com/reports/q1-2024
```

---

## Use Cases

### Use Case 1: Customer Support Triage

```
User query
    │
    ▼
┌────────────────────┐
│  Triage Agent      │  classifies: billing / technical / sales
└────────┬───────────┘
         │
    ┌────▼────┐    ┌──────────────┐    ┌──────────────┐
    │Billing  │    │  Technical   │    │  Sales       │
    │Agent    │    │  Agent       │    │  Agent       │
    └─────────┘    └──────────────┘    └──────────────┘
```

Each specialist agent has deep knowledge of one domain. The Triage
Agent routes without needing to know anything about each domain.

---

### Use Case 2: Research & Report Generation

```
Research Orchestrator
    │
    ├──▶  Web Search Agent     → find sources
    ├──▶  PDF Extractor Agent  → extract text from PDFs
    ├──▶  Summariser Agent     → summarise each source
    └──▶  Report Writer Agent  → assemble final report
```

Each agent is independently deployable and replaceable. Swap the
Web Search Agent for a different search provider without touching
anything else.

---

### Use Case 3: Code Review Pipeline

```
PR Review Orchestrator
    │
    ├──▶  Security Analyser Agent  → check for vulnerabilities
    ├──▶  Style Checker Agent      → check formatting / conventions
    ├──▶  Test Coverage Agent      → analyse test coverage
    └──▶  Summary Agent            → write the review comment
```

---

### Use Case 4: Data Enrichment

```
CSV row
    │
    ├──▶  Address Normaliser Agent   → standardise addresses
    ├──▶  Company Lookup Agent       → enrich company data
    ├──▶  Deduplication Agent        → detect duplicates
    └──▶  Validation Agent           → flag inconsistencies
```

---

### Use Case 5: Autonomous Personal Assistant

```
User: "Plan my day — I have emails to reply to,
       a report to write, and a 3pm meeting."
    │
    ▼
Planner Agent
    │
    ├──▶  Email Agent      → drafts replies
    ├──▶  Calendar Agent   → adds meeting details
    └──▶  Writer Agent     → creates report outline
```

Each agent is an independent service. The Planner doesn't care
which LLM or framework powers each sub-agent.

---

## Protocol Reference

### JSON-RPC Methods

| Method | Description | Returns |
|--------|-------------|---------|
| `message/send` | Send a message, wait for complete response | `Task` or `Message` |
| `message/stream` | Send a message, stream updates via SSE | `AsyncIterator[Event]` |
| `tasks/get` | Get the current state of a task | `Task` |
| `tasks/cancel` | Cancel a running task | `Task` |
| `tasks/resubscribe` | Reconnect to an in-progress task's SSE stream | `AsyncIterator[Event]` |
| `tasks/pushNotification/set` | Register a webhook for task updates | `Config` |
| `tasks/pushNotification/get` | Get webhook configuration | `Config` |

### Task States

| State | Terminal? | Meaning |
|-------|-----------|---------|
| `submitted` | No | Task received, queued |
| `working` | No | Agent actively processing |
| `completed` | **Yes** | Task finished successfully |
| `failed` | **Yes** | An error occurred |
| `canceled` | **Yes** | Client requested cancellation |
| `rejected` | **Yes** | Agent declined the task |
| `input_required` | No | Agent needs more info from user |
| `auth_required` | No | Authentication credentials needed |

### Agent Card Fields

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Human-readable name |
| `description` | Yes | What the agent does |
| `url` | Yes | Base URL of the agent |
| `version` | Yes | Semver version string |
| `capabilities.streaming` | No | Supports SSE streaming |
| `capabilities.pushNotifications` | No | Supports webhooks |
| `skills` | Yes | List of capabilities |
| `defaultInputModes` | No | Accepted MIME types for input |
| `defaultOutputModes` | No | Produced MIME types for output |

---

## A2A vs Other Protocols

### A2A vs MCP (Model Context Protocol)

| | A2A | MCP |
|-|-----|-----|
| **Purpose** | Agent ↔ Agent communication | Agent ↔ Tool communication |
| **Direction** | Peer-to-peer | Client ↔ Server (asymmetric) |
| **Use case** | Orchestrating agents | Giving agents tools (search, DB, etc.) |
| **Complementary?** | **Yes** — use both together |  |

```
Human
  │
  ▼
Orchestrator Agent
  │                    ← A2A: agent calling another agent
  ▼
Researcher Agent
  │                    ← MCP: agent using a tool
  ▼
Web Search Tool
```

### A2A vs OpenAI Assistants API

| | A2A | OpenAI Assistants |
|-|-----|-------------------|
| **Vendor** | Open standard (any vendor) | OpenAI-specific |
| **LLM** | Any LLM | GPT only |
| **Framework** | Any | OpenAI SDK |
| **Interop** | Any agent can call any agent | Closed ecosystem |

### A2A vs LangGraph / CrewAI

A2A is **not** a framework — it's a protocol. LangGraph, CrewAI, and
similar frameworks can implement A2A as their communication layer,
allowing their agents to interoperate with agents built in other frameworks.

---

## Troubleshooting

### `Connection refused` when running the client

The agent server is not running. Start it first:
```bash
python examples/01_echo_agent/agent.py
```

### `ImportError: No module named 'a2a'`

```bash
pip install -r requirements.txt
# or
pip install a2a-sdk[http-server]
```

### API changed / method not found

Check the installed SDK version:
```bash
pip show a2a-sdk
```

The examples are written for `a2a-sdk >= 0.2.0`. If you're using a
different version, consult the changelog:
[github.com/a2aproject/a2a-python/releases](https://github.com/a2aproject/a2a-python/releases)

### How to see the raw JSON-RPC traffic

Add this to any client to log every HTTP request:
```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

Or use `httpx` event hooks:
```python
async def log_request(request):
    print(f"→ {request.method} {request.url}")
    print(f"  Body: {request.content.decode()}")

async with httpx.AsyncClient(event_hooks={"request": [log_request]}) as http_client:
    ...
```

### Agent Card not found (404)

The Agent Card is served at `/.well-known/agent.json`. Confirm:
```bash
curl http://localhost:9999/.well-known/agent.json
```

---

## Resources

### Official

| Resource | URL |
|----------|-----|
| A2A Protocol Specification | https://a2a-protocol.org/latest/specification/ |
| A2A Python SDK (a2a-sdk) | https://github.com/a2aproject/a2a-python |
| A2A Protocol GitHub | https://github.com/a2aproject/A2A |
| SDK on PyPI | https://pypi.org/project/a2a-sdk/ |
| SDK API Docs | https://a2a-protocol.org/latest/sdk/python/api/ |
| Official Examples | https://github.com/a2aproject/A2A/tree/main/samples |

### Tutorials & Articles

| Resource | URL |
|----------|-----|
| Multi-Agent Communication with A2A Python SDK | https://towardsdatascience.com/multi-agent-communication-with-the-a2a-python-sdk/ |
| A2A Protocol Development Guide | https://dev.to/czmilo/a2a-protocol-development-guide-1f49 |
| Google A2A Python SDK Tutorial | https://a2aprotocol.ai/docs/guide/google-a2a-python-sdk-tutorial |
| A Developer's Deep Dive into Google A2A Protocol | https://medium.com/@SuryaDeepSingh/a-developers-deep-dive-into-the-google-a2a-protocol-80dcb83c5014 |

### Related Protocols

| Protocol | Purpose | URL |
|----------|---------|-----|
| MCP (Model Context Protocol) | Agent ↔ Tool | https://modelcontextprotocol.io |
| OpenAI Agents SDK | OpenAI-specific agent framework | https://platform.openai.com/docs/agents |
| Google ADK | Google's agent framework (uses A2A) | https://google.github.io/adk-docs/ |

---

## Project Structure

```
A2A/
├── README.md                         ← This file
├── requirements.txt                  ← Python dependencies
├── CLAUDE.md                         ← Claude Code guidance
│
└── examples/
    ├── 01_echo_agent/
    │   ├── agent.py                  ← Simplest A2A agent
    │   └── client.py                 ← Client for echo agent
    │
    ├── 02_calculator_agent/
    │   ├── agent.py                  ← Multi-skill agent with DataPart
    │   └── client.py                 ← Handles all response states
    │
    ├── 03_multi_agent/
    │   ├── math_agent.py             ← Arithmetic sub-agent (port 9001)
    │   ├── text_agent.py             ← Text operations sub-agent (port 9002)
    │   ├── orchestrator.py           ← Routes to sub-agents (port 9000)
    │   └── client.py                 ← Only talks to orchestrator
    │
    ├── 04_streaming_agent/
    │   ├── agent.py                  ← Multi-phase streaming agent
    │   └── client.py                 ← Streaming vs blocking comparison
    │
    └── 05_document_pipeline/
        ├── agents.py                 ← Three pipeline agents in one file
        └── pipeline.py               ← Sequential pipeline runner
```
