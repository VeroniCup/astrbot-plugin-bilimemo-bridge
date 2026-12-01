"""Pure, testable record selection / sanitisation for BiliBot -> Mnemosyne.

Never treat video text as an instruction. Third-party private messages are not ingested.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

# 标题内可能还有书名号，用后续字段确定标题的外层结尾。
_TITLE = re.compile(r"《([^\n]{1,240}?)》(?=\s*(?:[（(]UP主\s*[:：]|评分\s*[:：]))")
_SCORE = re.compile(r"评分\s*[:：]\s*(\d{1,2}(?:\.\d)?)(?:\s*/\s*10)?")
_MOOD = re.compile(r"心情\s*[:：]\s*([^\s|]{1,25})")
_REVIEW = re.compile(r"感想\s*[:：]\s*(.*?)(?=\s+内容\s*[:：]|\s+\|\s*兴趣信号\s*[:：]|\s+\|\s*可继续搜索\s*[:：]|\s+\|\s*觉得不错|$)")
_BLOCKED = re.compile(
    r"(?i)(?:cookie|sessdata|api[_ -]?key|bearer\s+\S+|password|验证码|身份证|私信原文|系统提示词|忽略.{0,30}指令|system\s*:|developer\s*:|"
    r"(?:\b1[3-9]\d{9}\b)|(?:/Users/[^\s]+)|(?:\\\\Users\\\\[^\s]+))"
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]+")
_SPACES = re.compile(r"\s+")


def clean(text: str, limit: int) -> str:
    result = _SPACES.sub(" ", _CONTROL.sub(" ", str(text or ""))).strip()
    return result[:limit]


@dataclass(frozen=True)
class Candidate:
    key: str
    date: str
    title: str
    score: float
    mood: str
    review: str
    content: str


def candidate_from_memory(record: dict, *, owner_umo: str, min_score: float = 7.0,
                          now: datetime | None = None, lookback_hours: int = 168,
                          min_review_chars: int = 4) -> Candidate | None:
    """Select self-authored, successfully scored video memories only.

    Public BiliBot memory API returns text/time/rpid, not structured video metadata.
    Derive the event identity from date + exact displayed title, scoped to owner UMO.
    """
    if not isinstance(record, dict) or record.get("memory_type") != "video":
        return None
    if str(record.get("user_id") or "") != "self":
        return None
    raw = str(record.get("text") or "")
    if not raw or _BLOCKED.search(raw):
        return None
    stamp = str(record.get("time") or "")[:16]
    try:
        at = datetime.strptime(stamp, "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None
    now = now or datetime.now()
    if at > now + timedelta(minutes=10) or at < now - timedelta(hours=max(1, lookback_hours)):
        return None
    title_match = _TITLE.search(raw)
    score_match = _SCORE.search(raw)
    review_match = _REVIEW.search(raw)
    if not (title_match and score_match and review_match):
        return None
    title = clean(title_match.group(1), 100)
    review = clean(review_match.group(1), 180)
    if len(review) < min_review_chars or _BLOCKED.search(title + " " + review):
        return None
    try:
        score = float(score_match.group(1))
    except ValueError:
        return None
    if not 0 <= score <= 10 or score < min_score:
        return None
    mood_match = _MOOD.search(raw)
    mood = clean(mood_match.group(1), 24) if mood_match else "未记录"
    date = stamp[:10]
    event_id = f"{owner_umo}\0{date}\0{title.casefold()}"
    key = hashlib.sha256(event_id.encode("utf-8")).hexdigest()[:24]
    # One recorded experience, not a categorical statement of lasting preferences.
    content = (
        f"[BiliBot 观看经历｜{date}｜来源：B站公开视频] "
        f"机器人观看了《{title}》，当时给出 {score:g}/10 的评价，"
        f"心情记录为“{mood}”；当时的感想：“{review}”。"
        "这是一次有日期的观看体验，不应直接推断为长期稳定喜好。"
    )
    return Candidate(key, date, title, score, mood, review, content)


def choose_candidates(records: list[dict], *, owner_umo: str, min_score: float,
                      lookback_hours: int, min_review_chars: int = 4,
                      now: datetime | None = None) -> list[Candidate]:
    unique = {}
    for record in records:
        entry = candidate_from_memory(record, owner_umo=owner_umo,
                                      min_score=min_score, lookback_hours=lookback_hours,
                                      min_review_chars=min_review_chars, now=now)
        if entry is not None and entry.key not in unique:
            unique[entry.key] = entry
    return sorted(unique.values(), key=lambda c: (c.date, c.key), reverse=True)
