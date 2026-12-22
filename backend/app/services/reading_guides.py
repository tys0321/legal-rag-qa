"""公开条文的阅读提示。根据本话题的用户措辞和已核对的正文定位，不推断个案事实。"""
from functools import lru_cache
from hashlib import sha256
import json
import re

from app.core.config import PROJECT_ROOT
from app.schemas.chat import AnswerSectionOut
from app.services.citation_verify import ARTICLE_REFERENCE_RE
from app.services.evidence_plan import validated_question


@lru_cache(maxsize=1)
def catalog() -> dict:
    path = PROJECT_ROOT / "configs" / "reading_guides.json"
    if not path.is_file():
        return {}
    entries = json.loads(path.read_text(encoding="utf-8"))
    return {(r["title"], r["article"]): r for r in entries}


def user_text(question: str) -> str:
    # 自动生成的槽位摘要包含多个备选词，不能用来证明用户问了某件事。
    return question.split("\n\n【案情要素】", 1)[0]


def _matches(text: str, groups: list[list[str]]) -> bool:
    """同一段里至少有两个不重合的线索，避免用一个词重复计分。"""
    for group in groups:
        term = next((word for word in group if word in text), None)
        if not term:
            return False
        text = text.replace(term, " ", 1)
    return len(groups) >= 2


def _applies(question: str, entry: dict) -> bool:
    text = user_text(question)
    if ARTICLE_REFERENCE_RE.search(text) or re.search(r"逐字|只列|原文|全文|照录|《[^》]+》", text):
        return False
    # 否定、意愿和已完成状态不能共用一次简单的子串匹配。
    states = re.sub(r"(?:同意|想|要|肯|准备|打算)离婚了", "离婚", text)
    if any(word in (states if word == "离婚了" else text) for word in entry.get("exclude", [])):
        return False
    # 两个独立问题中的词汇不能拼成同一争议。
    return any(_matches(section, signals)
               for section in re.split(r"[？?！!；;\n]|另一个问题|另外咨询", text)
               for signals in [entry["signals"], *entry.get("alternatives", [])])


def guide_targets(question: str) -> list[tuple[str, str]]:
    """仅提供候选法名和条号。命中后仍须校验原文、版本、主题和引用。"""
    matches = [key for key, entry in catalog().items() if _applies(question, entry)]
    # 追问明确改变关注点时，先处理最新的问题。
    latest = user_text(question).rsplit("\n补充信息：", 1)[-1]
    matches.sort(key=lambda key: not _applies(latest, catalog()[key]))
    if "\n补充信息：" in question and re.search(r"钱|流水|存款|取现|账户|转给|转走|追回|刷卡", latest):
        matches.sort(key=lambda key: key != ("中华人民共和国民法典", "第一千零九十二条"))
    return matches


def match_guide(question: str, hit: dict) -> dict | None:
    entry = catalog().get((hit.get("title"), hit.get("article")))
    if not entry:
        return None
    raw = hit.get("text") or ""
    if sha256(raw.encode()).hexdigest() != entry["sha256"]:
        return None
    if not all(anchor in raw for anchor in entry["anchors"]):
        return None
    return entry if _applies(question, entry) else None


def reading_sections(question: str, sources: list[dict]) -> tuple[list[AnswerSectionOut], str]:
    """仅为已经通过选条校验的来源添加提示，引用号沿用最终卡片顺序。"""
    notes = []
    ask = ""
    stated = user_text(question)
    current = stated.rsplit("\n补充信息：", 1)[-1]
    wants_records = re.search(r"哪些凭证|举证|证据|材料|怎么证明|如何证明|什么凭证|哪些记录", current)
    supplied = "\n补充信息：" in stated and not re.search(r"[？?]|能否|怎么|是否|如何|怎么办", current)
    for n, hit in enumerate(sources, 1):
        guide = match_guide(question, hit)
        if not guide:
            continue
        notes.append(AnswerSectionOut(kind="guide", title=guide["focus"],
                                      text=f"{guide['hint']}[{n}]。", source_refs=[n]))
        if wants_records or supplied:
            items = guide["materials"]
            listing = "、".join(items[:-1]) + "和" + items[-1] if len(items) > 1 else items[0]
            notes.append(AnswerSectionOut(
                kind="materials", items=items, text=f"可先整理{listing}。请自行保管原件，分享前遮盖个人信息。",
            ))
            continue
        if (not ask and "补充信息：" not in stated
                and re.search(r"我|本人|我们|对方|已经|刚刚|昨天|上周|怎么办", stated)
                and not any(word in stated for word in guide["known"])):
            ask = validated_question(guide["ask"])
    return notes, ask
