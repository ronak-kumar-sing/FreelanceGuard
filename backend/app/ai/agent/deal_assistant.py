"""Deal assistant LangGraph state machine and execution graph."""

import logging
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from pydantic import BaseModel, Field, ValidationInfo, model_validator
from sqlalchemy.orm import Session

from app.ai.agent.findings import decide_proposals, gather_findings
from app.ai.llm_client import (
    LLMClient,
    LLMError,
    LLMInputTooLong,
    LLMOutputInvalid,
    LLMUnavailable,
    generate_structured,
)
from app.ai.prompts import load_prompt
from app.db.models import AssistantRunRow
from app.db.models import Deal as DealRow
from app.domain.agent_draft import DraftKind, DraftSource, DraftStatus
from app.domain.ai_run import AiRunStatus
from app.domain.assistant import AssistantRunStatus
from app.domain.injection import scan_injection
from app.services.agent_drafts import create_draft
from app.services.ai_runs import record_ai_run
from app.services.contracts import role_in_deal

logger = logging.getLogger(__name__)

PROMPT_VERSION: Final = "v3"

ALLOWED_PLACEHOLDERS: Final[dict[str, list[str]]] = {
    "due_soon": ["{milestone}", "{title}", "{days}", "{due_date}"],
    "overdue": ["{milestone}", "{title}", "{days}", "{due_date}"],
    "checkin_missed": ["{milestone}", "{title}", "{days}", "{check_in_days}"],
    "review_waiting": ["{milestone}", "{title}", "{days}", "{auto_release_on}"],
}


def template_reminder(finding_code: str) -> str:
    """Generate deterministic fallback template reminder for a finding code."""
    templates = {
        "due_soon": (
            "Hi! A friendly reminder: {milestone} ({title}) is due {days}, {due_date}. "
            "Could you share a quick update on how it is going?"
        ),
        "overdue": (
            "Hi! {milestone} ({title}) was due on {due_date} and is now {days} late. "
            "Could you tell me when you expect to submit it?"
        ),
        "checkin_missed": (
            "Hi! There has been no progress check-in on {milestone} ({title}) for {days}. "
            "Could you post a short update?"
        ),
        "review_waiting": (
            "Hi! I submitted {milestone} ({title}) {days} ago. Could you review it? "
            "It will be paid automatically on {auto_release_on} if there is no review."
        ),
    }
    return templates.get(
        finding_code,
        "Hi! A friendly reminder regarding {milestone} ({title}). Could you post an update?",
    )


def build_placeholder_values(finding: Any) -> dict[str, str]:
    """Compute placeholder values from finding data for template rendering."""
    if hasattr(finding, "code"):
        code = finding.code
        pos = finding.position
        title = finding.title
        nums = finding.numbers or {}
    elif isinstance(finding, dict):
        code = finding.get("code", "")
        pos = finding.get("position", 1)
        title = finding.get("title", "")
        nums = finding.get("numbers") or {}
    else:
        code = ""
        pos = 1
        title = ""
        nums = {}

    flags = scan_injection(title)
    safe_title = "this milestone" if flags else title[:80]
    milestone_str = f"Milestone {pos}"

    values: dict[str, str] = {
        "milestone": milestone_str,
        "title": safe_title,
    }

    if code == "due_soon":
        days_left = nums.get("days_left", 0)
        if days_left == 0:
            day_str = "today"
        elif days_left == 1:
            day_str = "in 1 day"
        else:
            day_str = f"in {days_left} days"
        due_date = str(nums.get("due_date", ""))
        values["days"] = day_str
        values["due_date"] = due_date
    elif code == "overdue":
        days_late = nums.get("days_late", 0)
        day_str = "1 day" if days_late == 1 else f"{days_late} days"
        due_date = str(nums.get("due_date", ""))
        values["days"] = day_str
        values["due_date"] = due_date
    elif code == "checkin_missed":
        days_silent = nums.get("days_silent", 0)
        day_str = "1 day" if days_silent == 1 else f"{days_silent} days"
        check_in_days = nums.get("check_in_every_days", 7)
        check_in_str = f"every {check_in_days} days"
        values["days"] = day_str
        values["check_in_days"] = check_in_str
    elif code == "review_waiting":
        days_waiting = nums.get("days_waiting", 0)
        day_str = "1 day" if days_waiting == 1 else f"{days_waiting} days"
        auto_release_on = str(nums.get("auto_release_on", ""))
        values["days"] = day_str
        values["auto_release_on"] = auto_release_on

    return values


def render_reminder(text: str, values: dict[str, str]) -> str:
    """Replace placeholders in template text with concrete values in a single pass."""
    vals = {k.strip("{}"): str(v) for k, v in values.items()}
    if "title" in vals:
        if scan_injection(vals["title"]):
            vals["title"] = "this milestone"
        if len(vals["title"]) > 80:
            vals["title"] = vals["title"][:80]

    rendered = re.sub(
        r"\{([a-zA-Z0-9_]+)\}",
        lambda m: vals.get(m.group(1), m.group(0)),
        text,
    )
    rendered = re.sub(r"\b(\d+ days?)\s+-?days?\b", r"\1", rendered, flags=re.IGNORECASE)

    if len(rendered) > 1000 and "title" in vals:
        overflow = len(rendered) - 1000
        current_title = vals["title"]
        new_title_len = max(0, len(current_title) - overflow)
        vals["title"] = current_title[:new_title_len]
        rendered = re.sub(
            r"\{([a-zA-Z0-9_]+)\}",
            lambda m: vals.get(m.group(1), m.group(0)),
            text,
        )
        rendered = re.sub(r"\b(\d+ days?)\s+-?days?\b", r"\1", rendered, flags=re.IGNORECASE)

    if len(rendered) > 1000:
        rendered = rendered[:1000]

    return rendered


@dataclass
class AgentContext:
    """Runtime execution context provided to graph nodes."""

    session: Session
    llm: LLMClient | None
    now: datetime


class State(TypedDict, total=False):
    """LangGraph state schema for deal assistant."""

    run_id: str
    deal_id: str
    user_id: str
    findings: list[dict[str, Any]]
    proposals: list[dict[str, Any]]
    texts: dict[str, str]
    text_source: str
    draft_ids: list[str]
    ai_run_id: str | None
    decisions: dict[str, Any]
    error_kind: str | None


class ReminderText(BaseModel):
    """An individual reminder proposal text."""

    proposal_id: str = Field(pattern=r"^P[1-9]$")
    text: str = Field(min_length=20, max_length=600)


class ReminderBatch(BaseModel):
    """Batch of reminder texts generated by LLM."""

    items: list[ReminderText] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def validate_batch(self, info: ValidationInfo) -> "ReminderBatch":
        """Validate proposal IDs and ensure syntax, links, and placeholder rules."""
        context = info.context or {}
        proposal_ids = context.get("proposal_ids")
        item_ids = [item.proposal_id for item in self.items]

        if len(item_ids) != len(set(item_ids)):
            raise ValueError("Duplicate proposal ids in batch")

        if proposal_ids is not None:
            if sorted(item_ids) != sorted(proposal_ids):
                raise ValueError(
                    f"Items proposal_ids {item_ids} do not match expected {proposal_ids}"
                )

        for item in self.items:
            t = item.text
            t_lower = t.lower()
            if "http" in t_lower:
                raise ValueError("Reminder text must not contain links ('http')")
            if "www." in t_lower:
                raise ValueError("Reminder text must not contain links ('www.')")
            if "@" in t:
                raise ValueError("Reminder text must not contain email addresses ('@')")
            if re.search(r"\d{8,}", t):
                raise ValueError("Reminder text must not contain 8+ consecutive digits")
            if re.search(r"\{days\}\s*-?days?\b", t, re.IGNORECASE):
                raise ValueError(
                    f"{item.proposal_id}: {{days}} already includes the word 'days'; "
                    "write '{days} late', not '{days} days late'"
                )

        allowed = context.get("allowed")
        if allowed is not None:
            for item in self.items:
                pid = item.proposal_id
                raw_allowed = allowed.get(pid, [])
                allowed_list = list(raw_allowed)
                allowed_set = {
                    p if p.startswith("{") and p.endswith("}") else f"{{{p}}}" for p in allowed_list
                }
                t = item.text

                # 1. No digit at all
                if re.search(r"\d", t):
                    raise ValueError(
                        f"{pid}: do not write numbers or dates; use the placeholders {allowed_list}"
                    )

                # 2. Stray { or } not part of a placeholder
                text_without_placeholders = re.sub(r"\{[a-zA-Z0-9_]+\}", "", t)
                if "{" in text_without_placeholders or "}" in text_without_placeholders:
                    raise ValueError(f"{pid}: text contains stray '{{' or '}}'")

                # 3. Every placeholder must be in allowed
                found_placeholders = re.findall(r"\{[a-zA-Z0-9_]+\}", t)
                for p in found_placeholders:
                    if p not in allowed_set:
                        raise ValueError(f"{pid}: unknown placeholder {p}; use only {allowed_list}")

                # 4. Must contain {milestone} or {title}
                if "{milestone}" not in t and "{title}" not in t:
                    raise ValueError(
                        f"{pid}: reminder text must contain '{{milestone}}' or '{{title}}'"
                    )

        return self


def gather_findings_node(state: State, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """Gather findings for the deal and persist them on the run row."""
    session = runtime.context.session
    now = runtime.context.now
    findings = gather_findings(session, state["deal_id"], state["user_id"], now)
    findings_dicts = [f.to_dict() for f in findings]

    run = session.get(AssistantRunRow, UUID(state["run_id"]))
    if run is not None:
        run.findings = findings_dicts
        session.flush()

    return {"findings": findings_dicts}


def decide_node(state: State, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """Decide proposals from gathered findings based on user role."""
    session = runtime.context.session
    deal = session.get(DealRow, UUID(state["deal_id"]))
    role = role_in_deal(session, deal, UUID(state["user_id"]))
    proposals = decide_proposals(state.get("findings", []), role)
    return {"proposals": [dict(p) for p in proposals]}


def route_after_decide(state: State) -> str:
    """Route to finish_empty if no proposals exist, else write_drafts."""
    if not state.get("proposals"):
        return "finish_empty"
    return "write_drafts"


def write_drafts_node(state: State, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """Call LLM with structured schema to draft polite reminder texts."""
    session = runtime.context.session
    llm = runtime.context.llm
    if llm is None:
        raise RuntimeError("write_drafts needs an LLM client")
    now = runtime.context.now
    proposals = state.get("proposals", [])

    facts_lines: list[str] = []
    for p in proposals:
        pid = p["id"]
        code = p["finding_code"]
        to_target = p.get("to", "freelancer")
        if code == "due_soon":
            line = (
                f"{pid} (to the {to_target}): {{milestone}} ({{title}}) is due {{days}}, "
                "{due_date}. Nothing has been submitted yet.\n"
                "Allowed placeholders: {milestone}, {title}, {days}, {due_date}"
            )
        elif code == "overdue":
            line = (
                f"{pid} (to the {to_target}): {{milestone}} ({{title}}) is {{days}} late. "
                "It was due on {due_date}. Nothing has been submitted yet.\n"
                "Allowed placeholders: {milestone}, {title}, {days}, {due_date}"
            )
        elif code == "checkin_missed":
            line = (
                f"{pid} (to the {to_target}): There has been no progress check-in on "
                "{milestone} ({title}) for {days}. The agreed check-in is {check_in_days}.\n"
                "Allowed placeholders: {milestone}, {title}, {days}, {check_in_days}"
            )
        elif code == "review_waiting":
            line = (
                f"{pid} (to the {to_target}): {{milestone}} ({{title}}) was submitted {{days}} "
                "ago and is waiting for your review. "
                "It is paid automatically on {auto_release_on}.\n"
                "Allowed placeholders: {milestone}, {title}, {days}, {auto_release_on}"
            )
        else:
            line = (
                f"{pid} (to the {to_target}): {{milestone}} ({{title}}).\n"
                "Allowed placeholders: {milestone}, {title}"
            )
        facts_lines.append(line)

    allowed: dict[str, list[str]] = {
        p["id"]: ALLOWED_PLACEHOLDERS.get(p["finding_code"], ["{milestone}", "{title}"])
        for p in proposals
    }

    facts_joined = "\n".join(facts_lines)
    user_prompt = (
        f"Write one reminder for each line inside <facts>.\n\n<facts>\n{facts_joined}\n</facts>"
    )
    system_prompt = load_prompt("deal_assistant_reminder", PROMPT_VERSION)
    proposal_ids = [p["id"] for p in proposals]

    start_time = time.perf_counter()
    today_date = now.astimezone(UTC).date() if now.tzinfo is not None else now.date()

    try:
        result = generate_structured(
            llm,
            system=system_prompt,
            user=user_prompt,
            schema=ReminderBatch,
            max_output_tokens=1500,
            validation_context={"proposal_ids": proposal_ids, "allowed": allowed},
        )
    except LLMOutputInvalid as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature="deal_assistant",
            prompt_version=PROMPT_VERSION,
            provider=llm.provider,
            model=llm.model,
            status=AiRunStatus.INVALID_OUTPUT,
            attempts=err.attempts,
            input_tokens=err.usage.input_tokens,
            output_tokens=err.usage.output_tokens,
            thought_tokens=err.usage.thought_tokens,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=UUID(state["deal_id"]),
            user_id=UUID(state["user_id"]),
        )
        texts = {p["id"]: template_reminder(p["finding_code"]) for p in proposals}
        return {
            "texts": texts,
            "text_source": "template",
            "ai_run_id": str(ai_run.id),
            "error_kind": None,
        }
    except LLMUnavailable as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature="deal_assistant",
            prompt_version=PROMPT_VERSION,
            provider=llm.provider,
            model=llm.model,
            status=AiRunStatus.UNAVAILABLE,
            attempts=1,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=UUID(state["deal_id"]),
            user_id=UUID(state["user_id"]),
        )
        texts = {p["id"]: template_reminder(p["finding_code"]) for p in proposals}
        return {
            "texts": texts,
            "text_source": "template",
            "ai_run_id": str(ai_run.id),
            "error_kind": None,
        }
    except LLMInputTooLong as err:
        ai_run = record_ai_run(
            session,
            feature="deal_assistant",
            prompt_version=PROMPT_VERSION,
            provider=llm.provider,
            model=llm.model,
            status=AiRunStatus.INPUT_TOO_LONG,
            attempts=0,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=0,
            on=today_date,
            error=str(err),
            deal_id=UUID(state["deal_id"]),
            user_id=UUID(state["user_id"]),
        )
        texts = {p["id"]: template_reminder(p["finding_code"]) for p in proposals}
        return {
            "texts": texts,
            "text_source": "template",
            "ai_run_id": str(ai_run.id),
            "error_kind": None,
        }
    except LLMError as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature="deal_assistant",
            prompt_version=PROMPT_VERSION,
            provider=llm.provider,
            model=llm.model,
            status=AiRunStatus.UNAVAILABLE,
            attempts=1,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=UUID(state["deal_id"]),
            user_id=UUID(state["user_id"]),
        )
        texts = {p["id"]: template_reminder(p["finding_code"]) for p in proposals}
        return {
            "texts": texts,
            "text_source": "template",
            "ai_run_id": str(ai_run.id),
            "error_kind": None,
        }
    except Exception as err:
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        ai_run = record_ai_run(
            session,
            feature="deal_assistant",
            prompt_version=PROMPT_VERSION,
            provider=getattr(llm, "provider", "unknown"),
            model=getattr(llm, "model", "unknown"),
            status=AiRunStatus.UNAVAILABLE,
            attempts=1,
            input_tokens=0,
            output_tokens=0,
            thought_tokens=0,
            latency_ms=latency_ms,
            on=today_date,
            error=str(err),
            deal_id=UUID(state["deal_id"]),
            user_id=UUID(state["user_id"]),
        )
        return {"error_kind": "ERROR", "ai_run_id": str(ai_run.id)}

    ai_run = record_ai_run(
        session,
        feature="deal_assistant",
        prompt_version=PROMPT_VERSION,
        provider=result.provider,
        model=result.model,
        status=AiRunStatus.OK,
        attempts=result.attempts,
        input_tokens=result.usage.input_tokens,
        output_tokens=result.usage.output_tokens,
        thought_tokens=result.usage.thought_tokens,
        latency_ms=result.latency_ms,
        on=today_date,
        deal_id=UUID(state["deal_id"]),
        user_id=UUID(state["user_id"]),
    )

    texts = {item.proposal_id: item.text for item in result.value.items}
    return {
        "texts": texts,
        "text_source": "ai",
        "ai_run_id": str(ai_run.id),
        "error_kind": None,
    }


def route_after_write(state: State) -> str:
    """Route to finish_failed if error occurred, else save_drafts."""
    if state.get("error_kind"):
        return "finish_failed"
    return "save_drafts"


def save_drafts_node(state: State, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """Save generated reminder drafts as pending agent drafts."""
    session = runtime.context.session
    deal_id = UUID(state["deal_id"])
    user_id = UUID(state["user_id"])
    deal = session.get(DealRow, deal_id)
    if deal is None:
        raise LookupError("Deal not found")

    other_member = deal.freelancer_id if user_id == deal.client_id else deal.client_id
    texts = state.get("texts", {})
    ai_run_id = UUID(state["ai_run_id"]) if state.get("ai_run_id") else None
    text_source = state.get("text_source", "ai")
    findings_by_key = {(f["milestone_id"], f["code"]): f for f in state.get("findings", [])}
    draft_ids: list[str] = []

    for p in state.get("proposals", []):
        template_text = texts.get(p["id"], "")
        f = findings_by_key.get((p["milestone_id"], p["finding_code"]), {})
        values = build_placeholder_values(f)
        filled_text = render_reminder(template_text, values)
        m_id = UUID(p["milestone_id"])
        draft = create_draft(
            session,
            deal_id=deal_id,
            kind=DraftKind.REMINDER,
            for_user_id=user_id,
            content={"to_user_id": str(other_member), "text": filled_text},
            source=DraftSource.AGENT,
            milestone_id=m_id,
            ai_run_id=ai_run_id,
        )
        draft_ids.append(str(draft.id))

    run = session.get(AssistantRunRow, UUID(state["run_id"]))
    if run is not None:
        run.draft_ids = draft_ids
        if ai_run_id is not None:
            run.ai_run_id = ai_run_id
        run.outcome = {"text_source": text_source}
        session.flush()

    return {"draft_ids": draft_ids}


def wait_for_human_node(state: State, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """Pause graph execution until human decisions are supplied via resume Command."""
    decisions = interrupt({"draft_ids": state.get("draft_ids", [])})
    return {"decisions": decisions}


def finish_node(state: State, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """Complete the run after decisions with outcome statistics."""
    session = runtime.context.session
    now = runtime.context.now
    decisions = state.get("decisions") or {}
    approved = sum(1 for s in decisions.values() if s in ("approved", DraftStatus.APPROVED))
    rejected = sum(1 for s in decisions.values() if s in ("rejected", DraftStatus.REJECTED))

    run = session.get(AssistantRunRow, UUID(state["run_id"]))
    if run is not None:
        run.status = AssistantRunStatus.DONE
        outcome = dict(run.outcome) if isinstance(run.outcome, dict) else {}
        outcome.update({"approved": approved, "rejected": rejected})
        run.outcome = outcome
        run.finished_at = now
        session.flush()

    return {}


def finish_empty_node(state: State, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """Complete the run when there are no actionable findings."""
    session = runtime.context.session
    now = runtime.context.now
    run = session.get(AssistantRunRow, UUID(state["run_id"]))
    if run is not None:
        run.status = AssistantRunStatus.NOTHING_TO_DO
        run.finished_at = now
        session.flush()

    return {}


def finish_failed_node(state: State, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """Complete the run when AI generation has failed."""
    session = runtime.context.session
    now = runtime.context.now
    run = session.get(AssistantRunRow, UUID(state["run_id"]))
    if run is not None:
        run.status = AssistantRunStatus.FAILED
        if state.get("ai_run_id"):
            run.ai_run_id = UUID(state["ai_run_id"])
        run.finished_at = now
        session.flush()

    return {}


def build_graph() -> StateGraph:
    """Build the uncompiled StateGraph for the deal assistant."""
    graph = StateGraph(State, context_schema=AgentContext)

    graph.add_node("gather_findings", gather_findings_node)
    graph.add_node("decide", decide_node)
    graph.add_node("write_drafts", write_drafts_node)
    graph.add_node("save_drafts", save_drafts_node)
    graph.add_node("wait_for_human", wait_for_human_node)
    graph.add_node("finish", finish_node)
    graph.add_node("finish_empty", finish_empty_node)
    graph.add_node("finish_failed", finish_failed_node)

    graph.add_edge(START, "gather_findings")
    graph.add_edge("gather_findings", "decide")
    graph.add_conditional_edges(
        "decide",
        route_after_decide,
        {"finish_empty": "finish_empty", "write_drafts": "write_drafts"},
    )
    graph.add_conditional_edges(
        "write_drafts",
        route_after_write,
        {"finish_failed": "finish_failed", "save_drafts": "save_drafts"},
    )
    graph.add_edge("save_drafts", "wait_for_human")
    graph.add_edge("wait_for_human", "finish")
    graph.add_edge("finish", END)
    graph.add_edge("finish_empty", END)
    graph.add_edge("finish_failed", END)

    return graph
