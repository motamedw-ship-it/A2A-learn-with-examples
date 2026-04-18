"""
Example 05 — Document Processing Pipeline / Sub-Agents
========================================================
Three specialised agents that form a document processing pipeline:

    ExtractorAgent  (port 9011) — extract structured data from raw text
    AnalyserAgent   (port 9012) — analyse the extracted data, produce insights
    FormatterAgent  (port 9013) — format insights into a human-readable report

This file contains all three agents. Run them in separate terminals:
    python examples/05_document_pipeline/agents.py extractor
    python examples/05_document_pipeline/agents.py analyser
    python examples/05_document_pipeline/agents.py formatter

Then run the pipeline orchestrator:
    python examples/05_document_pipeline/pipeline.py

What you will learn
-------------------
* How to pass structured data (DataPart) between pipeline stages.
* How artifacts carry data across agent boundaries (one agent's output
  becomes the next agent's input).
* How each agent in a chain has a narrow, well-defined responsibility.
* A realistic use-case: multi-stage document processing.
"""

import sys
import json
import uuid
import re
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


# ─────────────────────────────────────────────────────────────────────────────
# Shared helper
# ─────────────────────────────────────────────────────────────────────────────
def _get_text(parts) -> str:
    return " ".join(p.root.text for p in parts if hasattr(p.root, "text"))


def _get_json(parts) -> dict | None:
    """Extract DataPart JSON from a list of Parts, if present."""
    for part in parts:
        if hasattr(part.root, "data"):
            return part.root.data
    return None


async def _success(context, event_queue, text: str, data: dict = None):
    """Emit an artifact (text + optional JSON) and mark the task complete."""
    artifact_parts = [Part(root=TextPart(text=text))]
    if data is not None:
        artifact_parts.append(Part(root=DataPart(data=data)))

    await event_queue.enqueue_event(
        TaskArtifactUpdateEvent(
            context_id=context.context_id,
            task_id=context.task_id,
            artifact=Artifact(
                artifactId=str(uuid.uuid4()),
                parts=artifact_parts,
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


async def _fail(context, event_queue, error: str):
    await event_queue.enqueue_event(
        TaskStatusUpdateEvent(
            context_id=context.context_id,
            task_id=context.task_id,
            status=TaskStatus(
                state=TaskState.failed,
                message=Message(
                    messageId=str(uuid.uuid4()),
                    role=Role.agent,
                    parts=[Part(root=TextPart(text=error))],
                ),
            ),
            final=True,
        )
    )


# ═════════════════════════════════════════════════════════════════════════════
# AGENT 1 — Extractor
# Accepts raw text and extracts structured metadata:
#   - title, word count, sentences, emails, urls, numbers
# ═════════════════════════════════════════════════════════════════════════════
EXTRACTOR_CARD = AgentCard(
    name="Extractor Agent",
    description=(
        "Stage 1 of the document pipeline. "
        "Extracts structured metadata from raw text: "
        "word count, sentence count, emails, URLs, numbers mentioned."
    ),
    url="http://localhost:9011/",
    version="1.0.0",
    capabilities=AgentCapabilities(streaming=False),
    defaultInputModes=["text/plain"],
    defaultOutputModes=["application/json"],
    skills=[
        AgentSkill(
            id="extract",
            name="Extract Metadata",
            description="Extract structured metadata from a raw text document.",
            tags=["nlp", "extraction", "pipeline"],
            examples=["Extract from: Report Q1 2024: Revenue grew 15%..."],
        )
    ],
)


class ExtractorExecutor(AgentExecutor):
    """
    Extracts metadata from raw text.

    Input : TextPart with the document text
    Output: DataPart with extracted fields (word_count, emails, urls, etc.)
    """

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        raw_text = _get_text(context.message.parts)

        # Strip "extract from:" prefix if present
        for prefix in ["extract from:", "extract:", "process:"]:
            if raw_text.lower().startswith(prefix):
                raw_text = raw_text[len(prefix):].strip()
                break

        print(f"[Extractor] Processing {len(raw_text)} chars")

        # Extract metadata
        words = raw_text.split()
        sentences = [s.strip() for s in re.split(r"[.!?]+", raw_text) if s.strip()]
        emails = re.findall(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", raw_text, re.I)
        urls = re.findall(r"https?://[^\s,]+", raw_text)
        numbers = re.findall(r"\b\d+(?:[.,]\d+)?\b", raw_text)
        # Simple title extraction (first sentence or first 50 chars)
        title = sentences[0][:60] + "..." if sentences else raw_text[:60]

        extracted = {
            "title": title,
            "char_count": len(raw_text),
            "word_count": len(words),
            "sentence_count": len(sentences),
            "emails_found": emails,
            "urls_found": urls,
            "numbers_found": numbers[:10],  # cap at 10
            "raw_text": raw_text,           # pass to next stage
        }

        summary = (
            f"Extracted: {len(words)} words, "
            f"{len(sentences)} sentences, "
            f"{len(emails)} emails, "
            f"{len(urls)} URLs, "
            f"{len(numbers)} numbers."
        )

        await _success(context, event_queue, summary, extracted)
        print(f"[Extractor] Done: {summary}")

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        await _fail(context, event_queue, "Cancelled.")


# ═════════════════════════════════════════════════════════════════════════════
# AGENT 2 — Analyser
# Accepts the Extractor's JSON output and produces analytical insights.
# ═════════════════════════════════════════════════════════════════════════════
ANALYSER_CARD = AgentCard(
    name="Analyser Agent",
    description=(
        "Stage 2 of the document pipeline. "
        "Analyses extracted metadata and generates insights: "
        "readability score, vocabulary density, contact info presence, etc."
    ),
    url="http://localhost:9012/",
    version="1.0.0",
    capabilities=AgentCapabilities(streaming=False),
    defaultInputModes=["application/json"],
    defaultOutputModes=["application/json"],
    skills=[
        AgentSkill(
            id="analyse",
            name="Analyse Document",
            description="Analyse extracted metadata and return insights.",
            tags=["analysis", "pipeline"],
        )
    ],
)


class AnalyserExecutor(AgentExecutor):
    """
    Analyses the metadata produced by ExtractorAgent.

    Input : DataPart with extracted fields
    Output: DataPart with analytical insights
    """

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        # Try to get JSON data from the incoming message
        data = _get_json(context.message.parts)

        # Also try text (in case someone passes JSON as a string)
        if data is None:
            raw = _get_text(context.message.parts)
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await _fail(context, event_queue, "Expected JSON data from Extractor.")
                return

        print(f"[Analyser] Analysing document: {data.get('title', '(unknown)')!r}")

        word_count = data.get("word_count", 0)
        sentence_count = data.get("sentence_count", 1)
        raw_text = data.get("raw_text", "")
        emails = data.get("emails_found", [])
        urls = data.get("urls_found", [])
        numbers = data.get("numbers_found", [])

        # ── Readability (rough Flesch–Kincaid grade approximation) ────────────
        avg_words_per_sentence = word_count / max(sentence_count, 1)
        avg_chars_per_word = data.get("char_count", word_count * 5) / max(word_count, 1)
        # A very simplified readability: lower is easier
        readability_score = round(0.39 * avg_words_per_sentence + 11.8 * avg_chars_per_word - 15.59, 1)
        readability_label = (
            "Easy" if readability_score < 6
            else "Medium" if readability_score < 12
            else "Complex"
        )

        # ── Vocabulary density ────────────────────────────────────────────────
        words = raw_text.lower().split() if raw_text else []
        unique_words = len(set(words))
        vocab_density = round(unique_words / max(word_count, 1) * 100, 1)

        # ── Content type detection ────────────────────────────────────────────
        has_contact = bool(emails or urls)
        has_numbers = len(numbers) > 2

        content_type = "General text"
        if has_contact and has_numbers:
            content_type = "Business report"
        elif has_contact:
            content_type = "Contact/Correspondence"
        elif has_numbers:
            content_type = "Data-heavy document"

        insights = {
            "title": data.get("title", ""),
            "readability_score": readability_score,
            "readability_label": readability_label,
            "avg_sentence_length": round(avg_words_per_sentence, 1),
            "vocabulary_density_pct": vocab_density,
            "has_contact_info": has_contact,
            "has_numeric_data": has_numbers,
            "detected_content_type": content_type,
            "email_count": len(emails),
            "url_count": len(urls),
            "word_count": word_count,
            "sentence_count": sentence_count,
            # pass through for the formatter
            "emails_found": emails,
            "urls_found": urls,
        }

        summary = (
            f"Content type: {content_type} | "
            f"Readability: {readability_label} (score {readability_score}) | "
            f"Vocabulary density: {vocab_density}%"
        )

        await _success(context, event_queue, summary, insights)
        print(f"[Analyser] Done: {summary}")

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        await _fail(context, event_queue, "Cancelled.")


# ═════════════════════════════════════════════════════════════════════════════
# AGENT 3 — Formatter
# Accepts the Analyser's JSON output and produces a human-readable report.
# ═════════════════════════════════════════════════════════════════════════════
FORMATTER_CARD = AgentCard(
    name="Formatter Agent",
    description=(
        "Stage 3 of the document pipeline. "
        "Formats analytical insights into a polished, human-readable report."
    ),
    url="http://localhost:9013/",
    version="1.0.0",
    capabilities=AgentCapabilities(streaming=False),
    defaultInputModes=["application/json"],
    defaultOutputModes=["text/plain"],
    skills=[
        AgentSkill(
            id="format",
            name="Format Report",
            description="Convert analysis JSON into a formatted text report.",
            tags=["formatting", "pipeline"],
        )
    ],
)


class FormatterExecutor(AgentExecutor):
    """
    Formats the insights from AnalyserAgent into a readable report.

    Input : DataPart with analytical insights
    Output: TextPart with a formatted Markdown-style report
    """

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        data = _get_json(context.message.parts)

        if data is None:
            raw = _get_text(context.message.parts)
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await _fail(context, event_queue, "Expected JSON data from Analyser.")
                return

        print(f"[Formatter] Formatting report for: {data.get('title', '(unknown)')!r}")

        title = data.get("title", "Document")
        report = [
            "╔══════════════════════════════════════════╗",
            "║         DOCUMENT ANALYSIS REPORT         ║",
            "╚══════════════════════════════════════════╝",
            "",
            f"Title            : {title}",
            f"Content Type     : {data.get('detected_content_type', 'Unknown')}",
            "",
            "── Statistics ────────────────────────────",
            f"  Words           : {data.get('word_count', 0):,}",
            f"  Sentences       : {data.get('sentence_count', 0):,}",
            f"  Avg sent. length: {data.get('avg_sentence_length', 0)} words",
            "",
            "── Readability ───────────────────────────",
            f"  Score           : {data.get('readability_score', 0)} "
            f"({data.get('readability_label', 'Unknown')})",
            f"  Vocabulary      : {data.get('vocabulary_density_pct', 0)}% unique words",
            "",
            "── Contact Information ───────────────────",
        ]

        emails = data.get("emails_found", [])
        urls = data.get("urls_found", [])

        if emails:
            report.append(f"  Emails ({len(emails)}): {', '.join(emails)}")
        else:
            report.append("  No email addresses found.")

        if urls:
            report.append(f"  URLs ({len(urls)}):")
            for url in urls[:5]:  # show max 5
                report.append(f"    • {url}")
        else:
            report.append("  No URLs found.")

        report += [
            "",
            "── Flags ─────────────────────────────────",
            f"  Has contact info : {'Yes' if data.get('has_contact_info') else 'No'}",
            f"  Has numeric data : {'Yes' if data.get('has_numeric_data') else 'No'}",
            "",
            "══════════════════════════════════════════",
        ]

        formatted_report = "\n".join(report)
        await _success(context, event_queue, formatted_report)
        print("[Formatter] Report generated.")

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        await _fail(context, event_queue, "Cancelled.")


# ─────────────────────────────────────────────────────────────────────────────
# Entry point — choose which agent to run via CLI argument
# ─────────────────────────────────────────────────────────────────────────────
AGENTS = {
    "extractor": (EXTRACTOR_CARD, ExtractorExecutor, 9011),
    "analyser":  (ANALYSER_CARD,  AnalyserExecutor,  9012),
    "formatter": (FORMATTER_CARD, FormatterExecutor, 9013),
}


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in AGENTS:
        print(f"Usage: python agents.py [{' | '.join(AGENTS)}]")
        sys.exit(1)

    name = sys.argv[1]
    card, executor_cls, port = AGENTS[name]

    handler = DefaultRequestHandler(
        agent_executor=executor_cls(),
        task_store=InMemoryTaskStore(),
    )
    app = A2AStarletteApplication(
        agent_card=card, http_handler=handler
    ).build()

    print(f"[{card.name}] running on http://localhost:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port)
