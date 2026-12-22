"""检索专用的主题词，不修改引文或生成上下文。"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import re
from pathlib import Path

from app.core.config import PROJECT_ROOT


@lru_cache(maxsize=1)
def _catalog() -> dict:
    path = Path(PROJECT_ROOT) / "configs" / "article_topics.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def topics(title: str, article: str, text: str) -> tuple[str, ...]:
    row = _catalog().get(title, {}).get(article)
    if not row or hashlib.sha256(text.encode("utf-8")).hexdigest() != row["sha256"]:
        return ()
    return tuple(row["terms"].split())


def search_text(title: str, article: str, text: str) -> str:
    terms = topics(title, article, text)
    return f"{' '.join(terms)}\n{text}" if terms else text


# 只在相关性检查时合并同义表达，不能作为原文的一部分。
_SYNONYMS = (
    ("房东", "出租人"), ("租客", "承租人"), ("房租", "租金"),
    ("公司", "用人单位"), ("老板", "用人单位"), ("上班", "用工"),
    ("工资", "劳动报酬"), ("欠薪", "拖欠劳动报酬"), ("双倍", "二倍"),
    ("网购", "网络购物"), ("商家", "经营者"), ("卖家", "经营者"),
    ("定制", "定作"), ("订做", "定作"), ("定做", "定作"),
    ("孩子", "子女"), ("家暴", "家庭暴力"), ("抚养权", "直接抚养"),
    ("七天", "七日"), ("治疗费", "医疗费"), ("交强险", "机动车强制保险"),
)


def related_terms(text: str) -> set[str]:
    return {replacement for word, replacement in _SYNONYMS if word in text}


# 日常说法只提供检索线索。例如周末工作不必然构成加班，不能用这些推测核验引文。
# 两组线索同时出现才尝试匹配已有主题，匹配不到就沿用原排序。
_TOPIC_HINTS = (
    ("周末|周[六日天]|星期[六日天]|双休|休息日", "干活|上班|出勤|排班|值班|加班", "休息日加班"),
    ("调休|补.{0,4}假", "加班|工时|工资|上班|干活", "补休"),
    ("租房|房东|出租人|租客|租金|退租", "保证金|押款|抵押金", "押金"),
    ("转给|转手|再租|分租", "租来|租的|租下|房东|房主", "转租"),
    ("储值|充卡|充值|办卡", "店|商家|消费|余额|退款|退钱", "预付卡"),
    ("事先|预先|统一|模板|不能改|单方拟", "条款|合同文本|协议内容", "格式条款"),
    ("赔偿|违约|交货|交付|履约", "调低|调减|酌减|赔.{0,4}太多", "调整违约金"),
    ("交强险|强制保险", "超.{0,5}限额|先赔|先后|不够赔|剩下|赔完", "赔付顺序"),
    ("行政|政府|机关", "先.{0,8}复[议查]|复议后才|复议才能", "复议前置"),
    ("强制执行|行政机关|行政决定", "书面通知|书面提醒|催促|催告书", "书面催告"),
    ("行政|政府|机关", "诉讼时效|起诉期限|多久.{0,4}起诉", "行政诉讼时效"),
    ("平台|网站", "负责|担责|担负|责任|赔偿|赔钱", "平台责任"),
)


def ranking_hints(query: str) -> set[str]:
    sentences = re.split(r"[。！？?!；;\n]", query)
    return {topic for sentence in sentences if sentence
            for anchor, cue, topic in _TOPIC_HINTS
            if re.search(anchor, sentence) and re.search(cue, sentence)}
