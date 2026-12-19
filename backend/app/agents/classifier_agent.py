"""
AI Complaint Classification Agent.

Analyzes complaint text (and optional image when OpenAI vision is configured)
WITHOUT EVER sending protected student identity details.
Stores validated structured JSON in `ai_analysis`.
"""

import json
from typing import Optional

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.agents.openai_client import AIConfigurationError, call_openai_chat
from app.core.config import get_settings
from app.core.constants import DEFAULT_CATEGORIES, DEFAULT_DEPARTMENTS
from app.models import AIAnalysis, Complaint
from app.schemas.ai import AIClassificationOutput
from app.services.complaint_service import find_similar_complaints
from app.services.privacy_service import redact_complaint_for_ai
from app.services.storage_service import storage_service
from app.utils.similarity import extract_top_keywords, rule_based_priority_suggestion

settings = get_settings()

_VALID_PRIORITIES = {"Critical", "High", "Medium", "Low"}


def analyze_complaint(db: Session, complaint: Complaint, include_image: bool = True) -> AIAnalysis:
    """
    Runs complaint analysis.
    - Never passes student name, PRN, email, or creator user_id to OpenAI.
    - If OPENAI_API_KEY is missing, records an honest 'unconfigured' status with deterministic
      similarity & transparent rule-based priority criteria (never pretends to be an LLM output).
    """
    redacted = redact_complaint_for_ai(complaint)
    similar = find_similar_complaints(db, complaint, top_k=5)
    similar_codes = [s["complaint_code"] for s in similar]
    baseline_priority, baseline_reason = rule_based_priority_suggestion(
        f"{complaint.title} {complaint.description}"
    )
    keywords = extract_top_keywords(f"{complaint.title} {complaint.description}")

    # Graceful path when OpenAI API key is not configured
    if not settings.openai_configured:
        record = AIAnalysis(
            complaint_id=complaint.id,
            model_used="unconfigured-baseline-rules",
            summary=f"{complaint.main_category} / {complaint.subcategory} issue at {complaint.location}: {complaint.title}",
            suggested_category=complaint.main_category,
            suggested_subcategory=complaint.subcategory,
            suggested_priority=baseline_priority,
            suggested_department=None,
            keywords=keywords,
            reasoning=f"OPENAI_API_KEY is not configured; baseline safety rule applied. {baseline_reason}",
            similar_complaint_ids=similar_codes,
            recommended_actions=[
                "Configure OPENAI_API_KEY to enable full AI reasoning and multimodal image analysis.",
                "Admin should review and confirm priority and department assignment.",
            ],
            confidence=0.5,
            status="unconfigured",
            error_message="OPENAI_API_KEY is not configured on the backend server.",
        )
        complaint.ai_priority = baseline_priority
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    dept_names = [d[0] for d in DEFAULT_DEPARTMENTS]
    cat_guide = {k: [s[0] for s in v] for k, v in DEFAULT_CATEGORIES.items()}

    system_prompt = (
        "You are the CampusCare AI Complaint Classification Agent for a college.\n"
        "You assist human college administrators. Do NOT reject or close complaints automatically.\n"
        "Return ONLY valid JSON matching these exact keys:\n"
        "summary (string), suggested_category (Campus|Department|Hostel), "
        "suggested_subcategory (string), suggested_priority (Critical|High|Medium|Low), "
        "suggested_department (string), keywords (array of strings), reasoning (string), "
        "similar_complaint_ids (array of CC-codes), recommended_actions (array of strings), "
        "confidence (float 0.0 to 1.0).\n\n"
        "Priority criteria:\n"
        "- Critical: Fire hazards, exposed electrical wiring, gas leak, immediate safety/harassment risks.\n"
        "- High: Major water leakage, power outage, broken security locks, food safety hazards, urgent exam issue.\n"
        "- Medium: Broken classroom equipment, Wi-Fi outages, lab gear, timetable/attendance issues.\n"
        "- Low: Minor aesthetic or routine maintenance requests.\n"
        f"Available categories: {json.dumps(cat_guide)}\n"
        f"Available departments: {json.dumps(dept_names)}\n"
    )

    user_content: list[dict] | str
    text_payload = (
        "Analyze this identity-redacted complaint:\n"
        f"{json.dumps(redacted, indent=2)}\n"
        f"Pre-matched similar complaint codes (by TF-IDF/location/time): {json.dumps(similar_codes)}"
    )

    image_data_url: Optional[str] = None
    if include_image:
        for att in complaint.attachments:
            if att.kind == "submission_evidence" and att.content_type.startswith("image/"):
                image_data_url = storage_service.read_as_data_url_if_image(
                    att.storage_key, att.content_type, att.storage_backend
                )
                if image_data_url:
                    break

    if image_data_url:
        user_content = [
            {"type": "text", "text": text_payload},
            {"type": "image_url", "image_url": {"url": image_data_url, "detail": "low"}},
        ]
    else:
        user_content = text_payload

    try:
        raw_text = call_openai_chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            json_mode=True,
            max_tokens=700,
            temperature=0.1,
        )
        parsed_dict = json.loads(raw_text)
        validated = AIClassificationOutput.model_validate(parsed_dict)
        priority = validated.suggested_priority if validated.suggested_priority in _VALID_PRIORITIES else baseline_priority

        record = AIAnalysis(
            complaint_id=complaint.id,
            model_used=settings.OPENAI_MODEL,
            summary=validated.summary,
            suggested_category=validated.suggested_category,
            suggested_subcategory=validated.suggested_subcategory,
            suggested_priority=priority,
            suggested_department=validated.suggested_department,
            keywords=validated.keywords or keywords,
            reasoning=validated.reasoning,
            similar_complaint_ids=list(dict.fromkeys([*validated.similar_complaint_ids, *similar_codes])),
            recommended_actions=validated.recommended_actions,
            confidence=validated.confidence,
            raw_structured_json=validated.model_dump(),
            status="completed",
        )
        # Save AI recommendation separately; keep admin able to override final_priority
        complaint.ai_priority = priority
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
    except (AIConfigurationError, ValidationError, json.JSONDecodeError, Exception) as exc:
        err_msg = f"{type(exc).__name__}: {str(exc)[:300]}"
        record = AIAnalysis(
            complaint_id=complaint.id,
            model_used=settings.OPENAI_MODEL,
            summary=f"{complaint.main_category} / {complaint.subcategory} at {complaint.location}",
            suggested_category=complaint.main_category,
            suggested_subcategory=complaint.subcategory,
            suggested_priority=baseline_priority,
            keywords=keywords,
            reasoning=f"AI call failed safely; baseline rule applied. {baseline_reason}",
            similar_complaint_ids=similar_codes,
            recommended_actions=["Review complaint manually and re-run AI analysis if needed."],
            confidence=0.4,
            status="failed",
            error_message=err_msg,
        )
        complaint.ai_priority = baseline_priority
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
