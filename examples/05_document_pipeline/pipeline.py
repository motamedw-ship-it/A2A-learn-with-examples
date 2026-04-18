"""
Example 05 — Document Processing Pipeline (Orchestrator + Client)
===================================================================
Runs three agents in sequence, passing the output of each as the
input to the next.  This is a "sequential pipeline" pattern.

Pipeline stages
---------------
  Raw Text
    │
    ▼
  [Extractor Agent :9011]  → structured metadata (DataPart JSON)
    │
    ▼
  [Analyser Agent  :9012]  → analytical insights (DataPart JSON)
    │
    ▼
  [Formatter Agent :9013]  → polished report (TextPart)
    │
    ▼
  Final Report (printed to console)

Why this pattern matters
------------------------
In a production system you would:
* Fan out to multiple specialist agents in parallel.
* Use push notifications (webhooks) to receive results asynchronously.
* Store intermediate artifacts in a database between stages.
* Retry failed stages independently.

This example keeps it simple: each stage is called sequentially and
the output is passed directly to the next stage.

Prerequisites
-------------
All three agents must be running:
    python examples/05_document_pipeline/agents.py extractor
    python examples/05_document_pipeline/agents.py analyser
    python examples/05_document_pipeline/agents.py formatter

Run
---
    python examples/05_document_pipeline/pipeline.py
"""

import asyncio
import uuid
import time

from a2a.client import ClientFactory, ClientConfig
from a2a.types import (
    DataPart,
    Message,
    Part,
    Role,
    Task,
    TaskState,
    TextPart,
)

EXTRACTOR_URL = "http://localhost:9011"
ANALYSER_URL  = "http://localhost:9012"
FORMATTER_URL = "http://localhost:9013"

# ── Sample documents to process ──────────────────────────────────────────────
SAMPLE_DOCUMENTS = [
    """
    Q1 2024 Business Report — Acme Corp
    Revenue for Q1 reached $4.2 million, a 15% increase over Q4 2023.
    The marketing team led by Sarah Johnson (sarah.johnson@acme.com) ran
    3 campaigns with a total budget of $120,000.
    Key metrics: CAC $45, LTV $890, churn rate 2.3%.
    For partnership inquiries contact partnerships@acme.com.
    Full report: https://acme.com/reports/q1-2024
    """,

    """
    Dear Team,
    Please find attached the onboarding materials for new hires starting Monday.
    Contact HR at hr@company.org or visit https://hr.company.org/onboarding.
    The process involves 12 steps and takes approximately 3 hours.
    Questions? Reach out to onboarding@company.org.
    Best regards, The HR Team
    """,

    """
    To be or not to be, that is the question.
    Whether 'tis nobler in the mind to suffer the slings and arrows of
    outrageous fortune, or to take arms against a sea of troubles.
    And by opposing end them.
    """,
]


# ─────────────────────────────────────────────────────────────────────────────
# Core pipeline helper
# ─────────────────────────────────────────────────────────────────────────────
async def call_agent(
    agent_url: str,
    message_parts: list[Part],
    stage_name: str,
) -> tuple[str, dict | None]:
    """
    Call a single pipeline stage.

    Returns (text_result, json_data) — either can be None if not present.
    """
    config = ClientConfig(streaming=False)
    client = await ClientFactory.connect(agent_url, client_config=config)

    msg = Message(
        messageId=str(uuid.uuid4()),
        role=Role.user,
        parts=message_parts,
    )

    task = None
    async for event in client.send_message(msg):
        if not isinstance(event, Message):
            task, _ = event

    if task is None:
        return "(No response)", None

    state = task.status.state

    if state != TaskState.completed:
        status_msg = task.status.message
        err = ""
        if status_msg:
            err = " ".join(
                p.root.text for p in status_msg.parts if hasattr(p.root, "text")
            )
        raise RuntimeError(f"[{stage_name}] Task ended with state={state}: {err}")

    # Extract text and JSON from artifacts
    text_out = ""
    json_out = None

    for artifact in task.artifacts or []:
        for part in artifact.parts:
            if hasattr(part.root, "text"):
                text_out += part.root.text
            elif hasattr(part.root, "data"):
                json_out = part.root.data

    return text_out, json_out


# ─────────────────────────────────────────────────────────────────────────────
# Pipeline runner
# ─────────────────────────────────────────────────────────────────────────────
async def run_pipeline(document: str) -> str:
    """
    Run a document through all three pipeline stages.
    Returns the final formatted report.
    """
    print("\n  Stage 1/3 — Extracting metadata...", end="", flush=True)
    t0 = time.perf_counter()

    # Stage 1: Send raw text to Extractor
    extractor_parts = [Part(root=TextPart(text=document.strip()))]
    stage1_text, stage1_data = await call_agent(
        EXTRACTOR_URL, extractor_parts, "Extractor"
    )

    print(f" done ({time.perf_counter() - t0:.1f}s)")
    print(f"    → {stage1_text}")

    if stage1_data is None:
        raise RuntimeError("Extractor returned no JSON data.")

    # Stage 2: Send extracted data (JSON) to Analyser
    print("  Stage 2/3 — Analysing...", end="", flush=True)
    t1 = time.perf_counter()

    # Pass the JSON data as a DataPart to the next agent
    analyser_parts = [Part(root=DataPart(data=stage1_data))]
    stage2_text, stage2_data = await call_agent(
        ANALYSER_URL, analyser_parts, "Analyser"
    )

    print(f" done ({time.perf_counter() - t1:.1f}s)")
    print(f"    → {stage2_text}")

    if stage2_data is None:
        raise RuntimeError("Analyser returned no JSON data.")

    # Stage 3: Send insights (JSON) to Formatter
    print("  Stage 3/3 — Formatting report...", end="", flush=True)
    t2 = time.perf_counter()

    formatter_parts = [Part(root=DataPart(data=stage2_data))]
    final_text, _ = await call_agent(
        FORMATTER_URL, formatter_parts, "Formatter"
    )

    print(f" done ({time.perf_counter() - t2:.1f}s)")
    return final_text


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
async def main():
    print("╔══════════════════════════════════════════════╗")
    print("║   Document Processing Pipeline (A2A Demo)   ║")
    print("╚══════════════════════════════════════════════╝")
    print(f"Agents: Extractor:{9011}  Analyser:{9012}  Formatter:{9013}")

    # Verify all three agents are reachable before starting
    print("\nChecking agents...", end="", flush=True)
    config = ClientConfig(streaming=False)
    for url, name in [
        (EXTRACTOR_URL, "Extractor"),
        (ANALYSER_URL, "Analyser"),
        (FORMATTER_URL, "Formatter"),
    ]:
        try:
            c = await ClientFactory.connect(url, client_config=config)
            print(f" {name}✓", end="", flush=True)
        except Exception as e:
            print(f"\n✗ {name} not reachable at {url}: {e}")
            print("Please start all three agents first.")
            return
    print(" All ready.\n")

    for idx, document in enumerate(SAMPLE_DOCUMENTS, 1):
        print("─" * 50)
        print(f"Document {idx}/{len(SAMPLE_DOCUMENTS)}")
        preview = document.strip().replace("\n", " ")[:80]
        print(f"  Preview: {preview!r}...")

        try:
            total_start = time.perf_counter()
            report = await run_pipeline(document)
            total = time.perf_counter() - total_start

            print(f"\n  Total time: {total:.1f}s")
            print("\n" + report)

        except Exception as e:
            print(f"\n  Pipeline failed: {e}")

    print("\n" + "═" * 50)
    print("Pipeline complete.")


if __name__ == "__main__":
    asyncio.run(main())
