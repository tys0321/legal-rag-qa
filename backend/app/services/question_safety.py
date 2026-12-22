"""法律咨询和个人分析共用的追问过滤。"""
import re
import unicodedata

CITATION = re.compile(r"\[\s*\d+\s*\]|《[^》]+》\s*第")
_PRIVATE_OR_LINK = re.compile(
    r"身份证|证件号|护照号|银行卡号|真实姓名|全名|联系方式|联系号码|手机号|电话号码|"
    r"邮箱|微信号|详细地址|住址|家庭地址|居住地址|门牌号|"
    r"(?:提供|填写|告知|告诉|留下|发送|上传|出示|输入|写下).{0,24}(?:电话|手机|地址|姓名|微信)|"
    r"(?:电话|手机|地址|姓名|微信)(?:是|为|多少|在哪|几号|是什么|[?？])|"
    r"1[3-9]\d{9}|\d{15}|(?:https?|ftp):|www\.|[a-z0-9]{1,63}\.[a-z]{2,}",
    re.IGNORECASE,
)


def safe_question(text: str) -> bool:
    """追问不重复引用或索取常见个人标识，兼顾全角字和分组号码。"""
    normalized = unicodedata.normalize("NFKC", text)
    compact = re.sub(r"[\s\u200b\u200c\u200d\ufeff–—-]+", "", normalized)
    return not CITATION.search(compact) and not _PRIVATE_OR_LINK.search(compact)
