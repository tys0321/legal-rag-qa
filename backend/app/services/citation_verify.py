"""引用验证层：剥离无法在检索材料中落地的法名/条号/[n] 标注。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

_CITE_NUM_RE = re.compile(r"\[(\d+)\]")
_NUMBER = r"[零〇一二三四五六七八九十百千0-9]+"
_SUBARTICLE = rf"(?:(?<=条)[ \t]*之[ \t]*(?P<suffix>{_NUMBER}))?"
_LAW_ART_RE = re.compile(
    rf"(?:《(?P<law>[^》\n]+)》[ \t]*)?第[ \t]*(?P<num>{_NUMBER})[ \t]*(?P<unit>(?(law)[条章款]|[条章]))"
    + _SUBARTICLE
)
ARTICLE_REFERENCE_RE = re.compile(rf"第[ \t]*({_NUMBER})[ \t]*([条章款])" + _SUBARTICLE)
_SENTENCE = re.compile(r"[^。！？；\n]+")
_VERSION = re.compile(r"[（(](\d{4}[^()（）]*)[）)]$")
_TITLE = re.compile(r"《([^》\n]+)》(?:[ \t]*([（(]\d{4}[^()（）\n]*[）)]))?")
_LEGAL_TITLE = re.compile(r"(?:法|法典|条例|规定|解释|细则|办法|规则|决定)$")
_CURRENT = re.compile(r"^(?:现行有效)|(?:该法|本法|该条例|该条|该版本|该规定|》|条|目前|仍|确认|属于|为|是)现行有效")
_DATE = r"\d{4}年\d{1,2}月\d{1,2}日"
_EFFECT_DATE = re.compile(
    rf"(?:生效|施行)(?:日期|时间)?(?:为|是|自|：)?({_DATE})|({_DATE})(?:起|开始)?(?:正式)?(?:生效|施行)"
)
_JOINED_ARTICLE = re.compile(r"(?:\[\d+\]|\s)*(?:、|和|及|以及|与)(?:\s*)")
# 只拦截高确定性的无出处断言。事实陈述、建议与一般提问可不带引用。
_ASSERTION = re.compile(
    r"(?:必须|依法应当|有义务|无需|无须)(?:向.{1,10}?)?(?:支付|赔偿|退还|返还|承担|履行|赔付)"
    r"|(?:有权|无权)(?:要求|解除|索赔|拒绝|主张)|(?:一定|必然)(?:胜诉|败诉|违法)"
    r"|(?:诉讼时效|仲裁时效|法定期限)(?:是|为|只有)\s*[0-9一二三四五六七八九十]"
)


@dataclass
class VerifyResult:
    answer: str
    sources: list[dict]
    stripped_citations: list[str] = field(default_factory=list)
    verified_ratio: float = 1.0
    ok: bool = True
    issues: list[str] = field(default_factory=list)


def _number(value: str) -> int:
    """统一第39条与第三十九条等编号。"""
    if len(value) > 16:
        return -1
    if value.isdecimal():
        return int(value)
    if re.search(r"[一二三四五六七八九]{2}", value):
        return -1
    total = digit = 0
    units = {"十": 10, "百": 100, "千": 1000}
    for char in value.replace("〇", "零"):
        if char in units:
            total += (digit or 1) * units[char]
            digit = 0
        elif char in "零一二三四五六七八九":
            digit = "零一二三四五六七八九".index(char)
        else:
            return -1
    return total + digit


def _law_name(title: str) -> str:
    name = re.sub(r"[\s《》]", "", title).removeprefix("中华人民共和国")
    return _VERSION.sub("", name)


def _matches_title(title: str, law: str) -> bool:
    if _law_name(title) != _law_name(law):
        return False
    # 允许省略版本。回答主动指定版本时，材料也要能确认同一版本。
    requested, actual = (_VERSION.search(re.sub(r"[\s《》]", "", s)) for s in (law, title))
    return not requested or bool(actual and requested[1] == actual[1])


def _ref_index(ref: re.Match) -> int:
    return int(ref[1]) if len(ref[1]) <= 9 else 0


def _check_claim(text: str, refs: list[re.Match], hits: list[dict], question: bool) -> list[str]:
    """补查只有法名、没有明确条号的引用。语义与适用条件仍需独立复核。"""
    issues = []
    if not question and not re.search(r"是否|能否|尚不确定|无法判断|不能确定|无法确认|待核实其", text):
        if not refs and _ASSERTION.search(text):
            issues.append("uncited_assertion")
        if _CURRENT.search(re.sub(r"[\s*]", "", text)) and (
            not refs or any(not 1 <= _ref_index(r) <= len(hits)
                            or hits[_ref_index(r) - 1].get("effective_status") != "现行有效" for r in refs)
        ):
            issues.append("unconfirmed_status")
    titles = list(_TITLE.finditer(text))
    if not question and (any(_LEGAL_TITLE.search(_law_name(t[1])) for t in titles)
                         or re.search(r"施行|本法|该法|法规|条例|法条|该规定", text)):
        for date in _EFFECT_DATE.finditer(re.sub(r"[\s*]", "", text)):
            value = date[1] or date[2]
            cited = [hits[_ref_index(r) - 1] for r in refs if 1 <= _ref_index(r) <= len(hits)]
            if not any(value in (h.get("text") or "") or value in (h.get("effective_detail") or "")
                       for h in cited):
                issues.append("unconfirmed_effective_date")
    for i, title in enumerate(titles):
        if not _LEGAL_TITLE.search(_law_name(title[1])):
            continue
        end = titles[i + 1].start() if i + 1 < len(titles) else len(text)
        nearby = [_ref_index(r) for r in refs if title.end() <= r.start() < end]
        law = title[1] + (title[2] or "")
        if nearby and not any(1 <= n <= len(hits) and _matches_title(hits[n - 1].get("title") or "", law)
                              for n in nearby):
            issues.append("law_mismatch")
    return issues


@lru_cache(maxsize=4096)
def article_key(label: str) -> tuple[int, str, int] | None:
    """将检索和引用核对用到的编号统一为（主编号，单位，附加编号）。"""
    match = ARTICLE_REFERENCE_RE.match(label.strip())
    if not match:
        return None
    base = _number(match[1])
    suffix = _number(match["suffix"]) if match["suffix"] else 0
    if base <= 0 or (match["suffix"] and suffix <= 0):
        return None
    return base, match[2], suffix


def article_label(hit: dict) -> str:
    """旧切片曾丢失条号后缀，只允许从正文开头的同一条号恢复。"""
    label = str(hit.get("article") or "").strip()
    heading = ARTICLE_REFERENCE_RE.match(str(hit.get("text") or "").lstrip())
    if not heading or heading[2] != "条":
        return label
    if not label:
        return heading[0]
    if heading["suffix"] and article_key(label) == (_number(heading[1]), "条", 0):
        return heading[0]
    return label


def _supports(hit: dict, law: str | None, num: str, unit: str, suffix: str | None) -> bool:
    if law and not _matches_title(hit.get("title") or "", law):
        return False
    if unit == "条":
        label = article_label(hit)
    else:
        field = {"章": "chapter", "款": "paragraph"}[unit]
        heading = ARTICLE_REFERENCE_RE.match(str(hit.get("text") or "").lstrip())
        label = str(hit.get(field) or (heading[0] if heading else ""))
    expected = article_key(f"第{num}{unit}" + (f"之{suffix}" if suffix else ""))
    return expected is not None and expected == article_key(label)


def requested_excerpts(question: str, hits: list[dict], *, summary: bool = False) -> list[dict]:
    """明确索要具名条文原文时，阻止同号异法或相似片段代替目标条文。"""
    if not summary and not re.search(r"原文|逐字|全文|照录|逐条列出", question):
        return hits
    targets = []
    for title in _TITLE.finditer(question):
        if not _LEGAL_TITLE.search(_law_name(title[1])):
            continue
        rest = question[title.end():].lstrip()
        while article := _LAW_ART_RE.match(rest):
            if article["law"] or article["unit"] != "条":
                break
            targets.append({**article.groupdict(), "law": title[1] + (title[2] or "")})
            rest = re.sub(r"^\s*(?:、|，|和|及|与)\s*", "", rest[article.end():])
    if not targets:
        return hits
    selected = set()
    for target in targets:
        matches = {i for i, hit in enumerate(hits) if _supports(hit, **target)}
        if not matches:
            return []
        selected.update(matches)
    return [hit for i, hit in enumerate(hits) if i in selected]


def verify_answer(answer: str, hits: list[dict], *, strict: bool = False) -> VerifyResult:
    """逐句核对法名、条号和编号，最后按首次引用顺序重排。"""
    stripped: list[str] = []
    issues: list[str] = []
    numbering: dict[int, int] = {}

    def check_sentence(sentence: re.Match) -> str:
        text = sentence[0]
        refs = list(_CITE_NUM_RE.finditer(text))
        if strict:
            question = answer[sentence.end():sentence.end() + 1] == "？" or text.rstrip().endswith("?")
            issues.extend(_check_claim(text, refs, hits, question))
        articles = [
            m for m in _LAW_ART_RE.finditer(text)
            if strict or m["law"]
        ]
        if not articles:
            return text
        rejected = []
        law = None
        for i, article in enumerate(articles):
            # 《甲法》第一条[1]和第二条[2] 中的省略法名只在紧邻的并列条号间继承。
            if (article["law"] or not i
                    or not _JOINED_ARTICLE.fullmatch(text[articles[i - 1].end():article.start()])):
                law = article["law"]
            # 只将当前条文与它后面的引用组关联，下一条法名/条号开始新的判断。
            until = articles[i + 1].start() if i + 1 < len(articles) else len(text)
            nearby = [r for r in refs if article.end() <= r.start() < until]
            supporting = {
                n for n, h in enumerate(hits, 1)
                if _supports(h, law, article["num"], article["unit"], article["suffix"])
            }
            if not supporting or (strict and not nearby):
                rejected.append((article, "（条文依据待核实）"))
            for ref in nearby:
                if _ref_index(ref) not in supporting:
                    rejected.append((ref, ""))
        for token, replacement in reversed(rejected):
            stripped.append(token[0])
            text = text[:token.start()] + replacement + text[token.end():]
        return text

    def renumber(match: re.Match) -> str:
        old = _ref_index(match)
        if not 1 <= old <= len(hits):
            stripped.append(match.group())
            return ""
        new = numbering.setdefault(old, len(numbering) + 1)
        return f"[{new}]"

    checked = _SENTENCE.sub(check_sentence, answer)
    cleaned = _CITE_NUM_RE.sub(renumber, checked)
    total = len(_LAW_ART_RE.findall(answer)) + len(_CITE_NUM_RE.findall(answer))
    return VerifyResult(
        answer=cleaned.strip(),
        sources=[hits[n - 1] for n in numbering],
        stripped_citations=stripped,
        verified_ratio=1.0 - len(stripped) / total if total else 0.0,
        ok=not stripped and not issues,
        issues=issues,
    )
