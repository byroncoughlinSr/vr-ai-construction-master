"""The dashboard's AI: the project copilot, client insights and email drafts.

Runs on the planning service's providers (Groq, then Ollama, then Gemini) but
with short JSON answers instead of a construction plan, so it has its own small
chain (``complete_json``). Every prompt is grounded in a snapshot of what is in
the database and tells the model to say so when the answer isn't there — the
dashboard shows these figures to clients, so nothing may be made up.

Groq's on-demand tier counts ``max_tokens`` against 8,000 tokens a minute:
keep snapshots compact.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import date
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..config import settings
from ..models import Client, Project
from . import crm_service
from . import project_controls_service as controls
from .pm_client import PMClient, get_pm

logger = logging.getLogger(__name__)

CHAT_TIMEOUT_S = 60.0
ACTION_TYPES = ("refine_floor_plan", "create_task", "draft_email", "create_change_order", "navigate")
ROUTES = ("/", "/design", "/crm", "/timeline", "/budget", "/materials", "/resources", "/compliance", "/punch-list")
EMAIL_PURPOSES = {
    "follow_up": "a friendly follow-up that moves the conversation to the next step",
    "vr_invite": "an invitation to walk through their house in VR on a Meta Quest headset",
    "progress_update": "a construction progress update",
    "change_order": "a summary of a requested change, its cost and schedule effect, asking for approval",
    "proposal": "a cover email for the estimate/proposal",
    "custom": "the message described in the notes",
}


class AssistantError(RuntimeError):
    pass


def _clip(text: Any, limit: int) -> Any:
    """``text`` cut to ``limit`` characters with an ellipsis (other values as they are)."""
    if isinstance(text, str) and len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def _parse_json(planner, text: str) -> dict:
    """``text`` as a JSON object, repaired by the planner's JSON repair when needed; raises ValueError."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        data = json.loads(planner._extract_and_repair_json(text))
    if not isinstance(data, dict):
        raise ValueError("answer is not a JSON object")
    return data


async def complete_json(planner, system: str, user: str, what: str, max_tokens: int = 1200) -> tuple[dict, str]:
    """Ask the first provider that answers for a JSON object. Returns
    ``(data, provider)``; raises ``AssistantError`` when none can."""
    loop = asyncio.get_running_loop()

    def groq():
        """Ask Groq (JSON mode). Returns its text."""
        from groq import BadRequestError
        try:
            response = planner.groq_client.chat.completions.create(
                model=settings.groq_model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                temperature=0.4,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
            )
            return response.choices[0].message.content
        except BadRequestError as e:
            # JSON mode refused the answer; it comes back with the error, often repairable.
            failed = ((getattr(e, "body", None) or {}).get("error") or {}).get("failed_generation")
            if failed:
                return failed
            raise

    def ollama():
        """Ask Ollama (JSON format). Returns its text."""
        response = planner.ollama_client.chat(
            model=settings.ollama_model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            format="json",
            options={"temperature": 0.4, "num_predict": max_tokens, "num_ctx": 6144, "num_thread": 4},
        )
        return response["message"]["content"]

    def gemini():
        """Ask Gemini (JSON response). Returns its text."""
        import google.generativeai as genai
        response = planner.gemini_model.generate_content(
            f"{system}\n\n{user}",
            generation_config=genai.types.GenerationConfig(
                temperature=0.4, max_output_tokens=max_tokens, response_mime_type="application/json",
            ),
        )
        return response.text

    providers = [
        ("Groq", lambda: planner.groq_available, groq),
        ("Ollama", lambda: planner.ollama_available, ollama),
        ("Gemini", lambda: planner.gemini_available, gemini),
    ]
    deadline = time.monotonic() + CHAT_TIMEOUT_S
    errors = []
    for name, available, call in providers:
        if not available():
            continue
        remaining = deadline - time.monotonic()
        if remaining < 3:
            break
        try:
            text = await asyncio.wait_for(loop.run_in_executor(None, call), timeout=remaining)
            data = _parse_json(planner, text)
            logger.info(f"🧠 {what} generated by {name}")
            return data, name.lower()
        except Exception as e:  # timeout, API error or unparseable answer: try the next one
            logger.warning(f"{what}: {name} failed ({e}); trying next provider")
            errors.append(f"{name}: {e}")
    raise AssistantError("No AI provider could answer" + (f" ({'; '.join(errors)})" if errors else ": none configured"))


# --- snapshots -------------------------------------------------------------

def budget_reading(budget: dict) -> list[str]:
    """The earned value figures in words. Models misread the signs (calling a
    CPI of 0.67 "under budget"), so the meaning is stated, not left to them."""
    lines = []
    cpi, spi = budget.get("cpi"), budget.get("spi")
    if cpi is None:
        lines.append("Cost performance unknown: no expenses logged yet.")
    else:
        verdict = "over budget" if cpi < 1 else "on or under budget"
        lines.append(
            f"Cost: {verdict}. CPI {cpi:.2f} = ${cpi:.2f} of planned work done per $1 spent; "
            f"cost variance ${budget['cost_variance']:,.0f} (negative = overspent for the work done)."
        )
    if spi is None:
        lines.append("Schedule performance unknown: the schedule has no planned dates (not baselined).")
    else:
        verdict = "behind schedule" if spi < 1 else "on or ahead of schedule"
        lines.append(
            f"Schedule: {verdict}. SPI {spi:.2f} = the work done is {spi:.0%} of the work planned by today; "
            f"schedule variance ${budget['schedule_variance']:,.0f}."
        )
    lines.append(
        f"Forecast at completion (EAC = BAC / CPI) ${budget['eac']:,.0f} against a contract value (BAC) of "
        f"${budget['bac']:,.0f}: ${abs(budget['vac']):,.0f} {'over' if budget['vac'] < 0 else 'under'}. "
        f"BAC includes approved change orders only; ${budget['pending_change_orders']:,.0f} more is awaiting approval."
    )
    return lines


def project_snapshot(db: Session, project: Project, today: date, pm: Optional[PMClient] = None) -> dict:
    """What the copilot knows about a project, kept compact. The plan comes
    from pm-mcp; when it is down the snapshot says so and has no phases."""
    pm = pm or get_pm()
    plan = controls.load_plan_or_empty(pm, project)
    overview = controls.overview(db, pm, project, today, plan)
    budget = {k: v for k, v in overview["budget"].items() if k not in ("by_phase", "by_category")}
    budget["reading"] = budget_reading(overview["budget"])
    phases = []
    for phase in plan.phases:
        open_tasks = [t for t in phase["tasks"] if t["status"] not in ("done", "cancelled")]
        start, end = controls.phase_dates(phase)
        phases.append({
            "id": phase["id"],
            "name": phase["name"],
            "progress": controls.phase_progress(phase),
            "status": controls.phase_status(phase),
            "planned": [controls.iso(start), controls.iso(end)],
            "budgeted_cost": controls.phase_budget(plan, phase),
            "open_tasks": [
                {k: v for k, v in controls.serialize_task(t, phase, today).items()
                 if k in ("id", "status", "priority")} | {"name": _clip(t["title"], 80)}
                for t in open_tasks[:6]
            ],
            "more_open_tasks": max(len(open_tasks) - 6, 0),
        })
    upcoming = [
        controls.serialize_inspection(project, plan, r) for r in controls.sorted_inspections(plan)
        if r["status"] == "scheduled"
    ][:4]
    change_orders = sorted(plan.of_type("change_order"), key=lambda r: r["number"])[-5:]
    return {
        "today": today.isoformat(),
        "plan_available": plan.available,
        "project": {
            "id": project.id,
            "name": project.name,
            "status": project.status,
            "address": project.address,
            "brief": _clip(project.description, 400),
            "target_budget": project.budget,
        },
        "floor_plan": overview["floor_plan"],
        "schedule": {**overview["schedule"], "phases": phases},
        "budget": budget,
        "change_orders": [
            {k: co[k] for k in ("code", "title", "cost_impact", "schedule_impact_days", "status")}
            for co in (controls.serialize_change_order(project, r) for r in change_orders)
        ],
        "compliance": {
            **overview["compliance"],
            "permits": [
                {k: p[k] for k in ("permit_number", "permit_type", "status", "expiration_date")}
                for p in (controls.serialize_permit(project, r) for r in plan.of_type("permit"))
            ][:6],
            "upcoming_inspections": [
                {k: i[k] for k in ("inspection_type", "scheduled_date", "inspector_name")} for i in upcoming
            ],
        },
        "punch_list": {
            **{k: v for k, v in overview["punch_list"].items() if k != "open_by_room"},
            "open_by_room": overview["punch_list"]["open_by_room"][:6],
            "open_items": [
                {"code": f"PL-{p.number:03d}", "title": _clip(p.title, 80), "room": p.room,
                 "status": p.status, "priority": p.priority, "due": controls.iso(p.due_date)}
                for p in (project.punch_items or []) if p.status != "closed"
            ][:6],
        },
        "materials": overview["materials"],
        "attention": [{k: a[k] for k in ("title", "detail")} for a in overview["attention"][:8]],
        "clients": overview["clients"],
    }


def client_brief(client: Client, activities: int = 8) -> dict:
    """What the AI is told about ``client``: its fields and last ``activities`` activities."""
    data = crm_service.serialize_client(client)
    keep = (
        "id", "name", "company", "stage_label", "tier", "deal_value", "win_probability", "site_address",
        "preferred_style", "target_budget", "target_square_feet", "target_completion_date", "requirements",
        "tags", "next_follow_up_at", "next_action", "last_contact_at", "sentiment", "ai_summary", "project_name",
    )
    brief = {k: _clip(data[k], 600) for k in keep if data.get(k) not in (None, "", [])}
    brief["recent_activity"] = [
        {
            "kind": a.kind,
            "when": controls.iso(controls.as_date(a.occurred_at)),
            "summary": _clip(a.summary, 200),
            "details": _clip(a.details, 400),
            "action_items": a.action_items or None,
        }
        for a in (client.activities or [])[:activities]
    ]
    return brief


def crm_snapshot(db: Session, today: date) -> dict:
    """The pipeline in brief for the AI: open leads, value, forecast, follow-ups due."""
    clients = db.query(Client).all()
    pipe = crm_service.pipeline(clients, today)
    return {
        "open_leads": pipe["open_count"],
        "open_value": pipe["open_value"],
        "weighted_value": pipe["weighted_value"],
        "by_stage": {s["label"]: s["count"] for s in pipe["stages"] if s["count"]},
        "follow_ups_due": pipe["follow_ups_due"][:6],
        "clients": [{"id": c.id, "name": c.name, "stage": c.stage} for c in clients][:30],
    }


# --- copilot ---------------------------------------------------------------

COPILOT_SYSTEM = """You are the AI project manager inside a home builder's dashboard (projects, a sales CRM,
schedule, budget with earned value, permits, and houses designed by voice and walked in VR on a Meta Quest).
SNAPSHOT is the live data. Answer the user's last message from SNAPSHOT only. If SNAPSHOT doesn't hold the
answer, say what is missing and where in the dashboard to add it. Never invent numbers, names, dates or facts.
Be brief and practical, like a senior construction PM: short paragraphs or bullets, markdown (bold, bullets) allowed.
Money in USD. For cost and schedule health use budget.reading, which states what the figures mean; don't reinterpret them.

Answer with JSON: {"reply": "markdown", "actions": [at most 3 actions, or none]}
Offer an action only when it directly helps; the user confirms each one. Action shapes:
- {"type": "refine_floor_plan", "label": "short button text", "instruction": "the change to the house in plain words"}
  (rooms, doors, windows, roof, yard, plants, furniture; only when SNAPSHOT has a floor_plan)
- {"type": "create_task", "label": "...", "phase_id": <id from SNAPSHOT>, "name": "...", "priority": "low"|"medium"|"high"|"critical", "duration_days": n}
- {"type": "draft_email", "label": "...", "client_id": <id from SNAPSHOT>, "purpose": "follow_up"|"vr_invite"|"progress_update"|"change_order"|"proposal"}
- {"type": "create_change_order", "label": "...", "title": "...", "description": "...", "cost_impact": n (0 unless the user gave it)}
- {"type": "navigate", "label": "...", "route": "/"|"/design"|"/crm"|"/timeline"|"/budget"|"/materials"|"/resources"|"/compliance"|"/punch-list"}"""


def clean_actions(actions: Any, phase_ids: set[int], client_ids: set[int], has_floor_plan: bool) -> list[dict]:
    """Keep only well-formed actions that point at things that exist."""
    cleaned: list[dict] = []
    for action in actions if isinstance(actions, list) else []:
        if not isinstance(action, dict) or action.get("type") not in ACTION_TYPES:
            continue
        kind = action["type"]
        label = _clip(str(action.get("label") or kind.replace("_", " ").capitalize()), 60)
        if kind == "refine_floor_plan":
            instruction = str(action.get("instruction") or "").strip()
            if has_floor_plan and instruction:
                cleaned.append({"type": kind, "label": label, "instruction": _clip(instruction, 500)})
        elif kind == "create_task":
            name = str(action.get("name") or "").strip()
            priority = action.get("priority") if action.get("priority") in controls.TASK_PRIORITIES else "medium"
            try:
                days = max(float(action.get("duration_days") or 1), 0.5)
            except (TypeError, ValueError):
                days = 1.0
            if name and action.get("phase_id") in phase_ids:
                cleaned.append({"type": kind, "label": label, "phase_id": action["phase_id"],
                                "name": _clip(name, 255), "priority": priority, "duration_days": days})
        elif kind == "draft_email":
            purpose = action.get("purpose") if action.get("purpose") in EMAIL_PURPOSES else "follow_up"
            if action.get("client_id") in client_ids:
                cleaned.append({"type": kind, "label": label, "client_id": action["client_id"], "purpose": purpose})
        elif kind == "create_change_order":
            title = str(action.get("title") or "").strip()
            try:
                cost = float(action.get("cost_impact") or 0)
            except (TypeError, ValueError):
                cost = 0.0
            if title:
                cleaned.append({"type": kind, "label": label, "title": _clip(title, 255),
                                "description": _clip(str(action.get("description") or ""), 1000),
                                "cost_impact": cost})
        elif kind == "navigate" and action.get("route") in ROUTES:
            cleaned.append({"type": kind, "label": label, "route": action["route"]})
    return cleaned[:3]


async def copilot(planner, db: Session, messages: list[dict], project: Optional[Project],
                  client: Optional[Client], today: date) -> dict:
    """The copilot's answer to ``messages`` about the current ``project`` / ``client``: ``{reply, actions, source}`` (actions only ones that point at real phases or clients)."""
    snapshot: dict[str, Any] = {"crm": crm_snapshot(db, today)}
    if project is not None:
        snapshot["current_project"] = project_snapshot(db, project, today)
    else:
        snapshot["current_project"] = None
    if client is not None:
        snapshot["focused_client"] = client_brief(client)

    turns = [m for m in messages if m.get("role") in ("user", "assistant") and m.get("content")][-8:]
    conversation = "\n".join(f"{m['role'].upper()}: {_clip(m['content'], 1500)}" for m in turns)
    user = f"SNAPSHOT:\n{json.dumps(snapshot, default=str)}\n\nCONVERSATION:\n{conversation}"
    data, source = await complete_json(planner, COPILOT_SYSTEM, user, "Copilot answer", max_tokens=1000)

    phase_ids = {p["id"] for p in snapshot["current_project"]["schedule"]["phases"]} if project else set()
    client_ids = {c["id"] for c in snapshot["crm"]["clients"]}
    has_plan = bool(project is not None and snapshot["current_project"]["floor_plan"])
    reply = data.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        raise AssistantError("The AI answer had no reply")
    return {
        "reply": reply.strip(),
        "actions": clean_actions(data.get("actions"), phase_ids, client_ids, has_plan),
        "source": source,
    }


# --- CRM -------------------------------------------------------------------

INSIGHTS_SYSTEM = """You are a sales and client-relationship analyst for a custom home builder.
From CLIENT (their record and recent activity) and PROJECT (if they have one), write insights for the builder.
Use only what is given; leave a list empty rather than guess.
Answer with JSON: {"summary": "3-4 sentences: who they are, what they want, where things stand",
 "preferences": ["what they want in the house, in their words where possible"],
 "risks": ["what could stall or lose the job, or blow the budget or schedule"],
 "next_best_action": "the single most useful next step, concrete",
 "sentiment": "enthusiastic"|"positive"|"neutral"|"concerned"}"""


async def client_insights(planner, db: Session, client: Client, today: date) -> dict:
    """The AI's read on ``client``: summary, sentiment, risks, preferences and the next best action."""
    project_info = None
    if client.project is not None:
        snap = project_snapshot(db, client.project, today)
        project_info = {k: snap[k] for k in ("project", "floor_plan", "attention")}
        project_info["progress"] = snap["schedule"]["progress"]
    user = f"CLIENT:\n{json.dumps(client_brief(client, 15), default=str)}\n\nPROJECT:\n{json.dumps(project_info, default=str)}"
    data, source = await complete_json(planner, INSIGHTS_SYSTEM, user, "Client insights", max_tokens=700)

    def strings(value: Any) -> list[str]:
        """Up to six non-empty strings from a list (anything else: none)."""
        return [_clip(str(v), 300) for v in value if str(v).strip()][:6] if isinstance(value, list) else []

    summary = str(data.get("summary") or "").strip()
    if not summary:
        raise AssistantError("The AI answer had no summary")
    sentiment = data.get("sentiment") if data.get("sentiment") in crm_service.SENTIMENTS else None
    return {
        "summary": _clip(summary, 1500),
        "preferences": strings(data.get("preferences")),
        "risks": strings(data.get("risks")),
        "next_best_action": _clip(str(data.get("next_best_action") or "").strip(), 500) or None,
        "sentiment": sentiment,
        "source": source,
    }


DRAFT_SYSTEM = """You write emails for a custom home builder to their client. Warm, clear and professional;
no hype, no emojis. Plain text, short paragraphs, under 220 words. Use only facts from CLIENT and PROJECT;
where a detail is needed but unknown (a date, a price), write a placeholder in [square brackets].
Action items and the next action are things still to do: never say a change was made, priced or approved unless
PROJECT shows it (a floor plan version or change order). Don't promise a cost or a date that isn't given.
Sign off with SENDER. Answer with JSON: {"subject": "...", "body": "..."}"""


async def draft_email(planner, db: Session, client: Client, purpose: str, notes: Optional[str],
                      sender: Optional[str], today: date) -> dict:
    """An email draft to ``client`` for ``purpose`` (with ``notes``, signed by ``sender``): ``{subject, body, source}``. Never sent."""
    if purpose not in EMAIL_PURPOSES:
        raise AssistantError(f"Unknown email purpose '{purpose}'")
    project_info = None
    if client.project is not None:
        snap = project_snapshot(db, client.project, today)
        project_info = {
            "project": snap["project"],
            "floor_plan": snap["floor_plan"],
            "progress": snap["schedule"]["progress"],
            "current_phase": snap["schedule"]["current_phase"],
            "planned_finish": snap["schedule"]["planned_finish"],
            "change_orders": snap["change_orders"],
            "upcoming_inspections": snap["compliance"]["upcoming_inspections"],
        }
    user = (
        f"PURPOSE: {EMAIL_PURPOSES[purpose]}\n"
        f"NOTES FROM THE BUILDER: {_clip(notes, 1000) or '(none)'}\n"
        f"SENDER: {_clip(sender, 120) or 'The project team'}\n\n"
        f"CLIENT:\n{json.dumps(client_brief(client, 6), default=str)}\n\n"
        f"PROJECT:\n{json.dumps(project_info, default=str)}"
    )
    data, source = await complete_json(planner, DRAFT_SYSTEM, user, "Email draft", max_tokens=700)
    subject, body = str(data.get("subject") or "").strip(), str(data.get("body") or "").strip()
    if not subject or not body:
        raise AssistantError("The AI answer had no subject or body")
    return {"subject": _clip(subject, 200), "body": body, "source": source}
