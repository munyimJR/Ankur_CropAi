"""Farm advisor: retrieve from the knowledge base, optionally let a model phrase the answer.

Every answer, AI or not, is grounded in knowledge-base entries and carries the entries it used.
Questions the knowledge base does not cover are declined rather than answered from thin air.
"""
import logging
import hashlib
import json
import uuid
from typing import List, Optional

from app.config import settings
from app.schemas.advisory import AdvisorReplyOut, AdvisorStatusOut
from app.services import advisory_ai
from app.services.advisory_ai import AIUnavailable
from app.services.advisory_retrieval import Hit, load_knowledge_base

logger = logging.getLogger(__name__)

_TOPICS = {
    "en": [
        "How do I save irrigation water in paddy?",
        "When should I apply urea?",
        "How do I manage brown planthopper?",
    ],
    "bn": [
        "ধানের জমিতে সেচ কীভাবে বাঁচাব?",
        "ইউরিয়া সার কখন দেব?",
        "কারেন্ট পোকা কীভাবে দমন করব?",
    ],
}


UNVERIFIED_SOURCE_PREFIX = "Referenced by the knowledge base, not independently verified: "


def content_fingerprint(entry: dict) -> str:
    """A short hash of the advice itself (not the search keywords, follow-ups or source list), recorded
    when someone approves an entry. Edit the advice afterwards and the hash no longer matches, so the
    sign-off lapses instead of vouching for text the reviewer never saw."""
    material = {k: entry.get(k) for k in ("id", "crops", "title", "body", "bullets", "caution")}
    blob = json.dumps(material, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def is_reviewed(entry: dict) -> bool:
    """Reviewed means a named person signed off THIS wording (scripts/kb_review.py approve). A bare
    `reviewed: true`, or a sign-off on text that has since changed, does not count."""
    return (
        bool(entry.get("reviewed"))
        and bool(str(entry.get("reviewed_by", "")).strip())
        and entry.get("reviewed_hash") == content_fingerprint(entry)
    )


def reviewers_of(entries: List[dict]) -> List[str]:
    """Reviewer names, but only when every one of these entries has been reviewed; otherwise nobody."""
    if not entries or not all(is_reviewed(e) for e in entries):
        return []
    return sorted({str(e["reviewed_by"]).strip() for e in entries})


def _citations(entry: dict) -> List[str]:
    """What the farmer sees under an answer: the knowledge-base entry itself (always real), plus any
    document titles its author recorded. A title is shown as a plain citation only if a reviewer listed
    it in `verified_sources` (they checked it against the publication); every other title is shown as a
    reference that has not been independently verified."""
    verified = {str(v).strip() for v in entry.get("verified_sources", [])}
    return [
        f"Ankur knowledge base: {entry['title']['en']}",
        *[src if src.strip() in verified else f"{UNVERIFIED_SOURCE_PREFIX}{src}" for src in entry.get("sources", [])],
    ]


class AdvisoryService:
    def status(self) -> AdvisorStatusOut:
        kb = load_knowledge_base()
        ai = settings.ai_enabled
        return AdvisorStatusOut(
            aiEnabled=ai,
            mode="ai" if ai else "kb",
            model=settings.ADVISOR_MODEL if ai else None,
            knowledgeEntries=len(kb.entries),
            reviewed=bool(kb.entries) and all(is_reviewed(e) for e in kb.entries),
            reviewedEntries=sum(is_reviewed(e) for e in kb.entries),
            reviewers=sorted({str(e["reviewed_by"]).strip() for e in kb.entries if is_reviewed(e)}),
            note=(
                "Answers are written by a model but only from the knowledge-base passages shown as sources."
                if ai
                else "Answers are knowledge-base entries chosen by keyword and relevance matching. No AI model is used."
            ),
        )

    def _unmatched(self, lang: str, ai_status: Optional[str] = None) -> AdvisorReplyOut:
        is_bn = lang == "bn"
        return AdvisorReplyOut(
            id=f"adv_{uuid.uuid4().hex[:8]}",
            topic="unmatched",
            title="আমার কাছে এই প্রশ্নের যাচাইকৃত উত্তর নেই" if is_bn else "No vetted answer for that question yet",
            body=(
                "আমার তথ্যভান্ডারে এই বিষয়ে যাচাইকৃত তথ্য নেই, তাই অনুমান করে উত্তর দিচ্ছি না। আপনি নিচের বিষয়গুলো জিজ্ঞাসা করতে পারেন।"
                if is_bn else
                "My knowledge base has nothing vetted on this, so I won't guess. You can ask about topics like these."
            ),
            bullets=_TOPICS["bn" if is_bn else "en"],
            caution=(
                "অন্য বিষয়ে স্থানীয় উপসহকারী কৃষি কর্মকর্তা বা কৃষি কল সেন্টারে (১৬১২৩) যোগাযোগ করুন।"
                if is_bn else
                "For other topics, contact your Sub-Assistant Agriculture Officer or the Krishi Call Center (16123)."
            ),
            followUps=[],
            kind="general",
            sourceCitations=[],
            matched=False,
            mode="kb",
            aiStatus=ai_status,
        )

    def _from_entry(self, hit: Hit, lang: str, ai_status: Optional[str]) -> AdvisorReplyOut:
        e = hit.entry
        return AdvisorReplyOut(
            id=f"adv_{uuid.uuid4().hex[:8]}",
            topic=e["id"],
            title=e["title"][lang],
            body=e["body"][lang],
            bullets=e["bullets"][lang],
            caution=e["caution"][lang],
            followUps=e["follow_ups"][lang],
            kind="general",
            sourceCitations=_citations(e),
            matched=True,
            mode="kb",
            aiStatus=ai_status,
            usedPassages=[e["id"]],
            reviewed=is_reviewed(e),
            reviewedBy=reviewers_of([e]),
        )

    async def answer(
        self,
        query: str,
        lang: str = "en",
        crop: Optional[str] = "rice",
        days_after_planting: Optional[int] = None,
        transport=None,
    ) -> AdvisorReplyOut:
        kb = load_knowledge_base()
        hits = kb.search(query, crop=crop, top_k=3)
        if not hits:
            return self._unmatched(lang)

        ai_status: Optional[str] = "disabled"
        if settings.ai_enabled:
            try:
                result = await advisory_ai.ask_gateway(
                    query, lang, hits, crop=crop, days_after_planting=days_after_planting, transport=transport
                )
            except AIUnavailable as exc:
                ai_status = exc.status
                if exc.status == "cannot_answer":
                    # The model, given the best passages, says they do not answer the question.
                    return self._unmatched(lang, ai_status)
                logger.info("AI advisor unavailable (%s); using the knowledge-base answer.", exc.status)
            else:
                by_id = {h.entry["id"]: h.entry for h in hits}
                used_entries = [by_id[i] for i in result.used if i in by_id]
                citations: List[str] = []
                for entry in used_entries:
                    for c in _citations(entry):
                        if c not in citations:
                            citations.append(c)
                return AdvisorReplyOut(
                    id=f"adv_{uuid.uuid4().hex[:8]}",
                    topic=used_entries[0]["id"],
                    title=result.title,
                    body=result.body,
                    bullets=result.bullets,
                    caution=used_entries[0]["caution"][lang],
                    followUps=result.follow_ups,
                    kind="general",
                    sourceCitations=citations,
                    matched=True,
                    mode="ai",
                    aiStatus=None,
                    usedPassages=[e["id"] for e in used_entries],
                    reviewed=all(is_reviewed(e) for e in used_entries),
                    reviewedBy=reviewers_of(used_entries),
                )
        return self._from_entry(hits[0], lang, ai_status)


advisory_service = AdvisoryService()
