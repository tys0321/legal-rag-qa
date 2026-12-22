"""网络侵权求助步骤。根据用户所述进展提供渠道信息，不认定责任。"""
import json
import re
from functools import lru_cache

from app.core.config import PROJECT_ROOT

_HARM = re.compile(r"网暴|造谣|诽谤|污蔑|谣言|辱骂|侮辱|骂我|挂我|开盒|人肉|隐私|私密|偷拍|照片|肖像|我的视频|个人信息|手机号|住址|聊天记录")
_POST = re.compile(r"网暴|开盒|人肉|挂我|网[上络]|群[里聊内]|发到|发在|发了|发帖|发出|发布|曝光|公开|公布|朋友圈|平台|转发|原帖|散布|传播|上传|短视频|微博|抖音|小红书|贴吧")
_HELP = re.compile(r"怎么办|咋办|怎么做|怎么处理|如何处理|如何应对|维权|求助|举报|投诉|取证|删[除帖]|制止|阻止|找谁|应对|怎么解决|怎么让|帮我")
_LOOKUP = re.compile(r"逐字|第[一二三四五六七八九十百千零0-9]+条|旧版|修订前|全文")


@lru_cache(maxsize=1)
def actions():
    return json.loads((PROJECT_ROOT / "configs/publication_actions.json").read_text("utf8"))


def publication_help(text: str) -> bool:
    text = text.split("\n\n【案情要素】", 1)[0]
    latest = text.rsplit("\n补充信息：", 1)[-1]
    if _LOOKUP.search(latest) or re.search(r"(?:怎么|如何)(?:发布|曝光|公开|发帖造谣)", latest):
        return False
    if re.search(r"我(?:要|想|打算)(?:曝光|公开|散布|人肉|开盒)|个人信息处理者|平台(?:收集|储存|处理)个人信息", latest):
        return False
    return bool(_POST.search(text) and _HARM.search(text) and _HELP.search(text))


def publication_steps(text: str, absent: set[str]) -> tuple[str, str]:
    latest = text.rsplit("\n补充信息：", 1)[-1]
    data = actions()
    gone = re.search(r"(?:原帖|帖子|原文|内容|视频|照片).{0,4}(?:已删|被删|删了|删除了|看不到|找不到|已撤回)|已经删了", text)
    complained = re.search(r"(?:已经?|向平台(?=.{2}[了过]))(?:投诉|举报|申诉)(?:了|过)?|(?:投诉|举报)(?:了|过|被|没用|无果|失败)|"
                            r"(?:平台|客服).{0,8}(?:驳回|不处理|没反应|不理|没回|不管|拒绝|不受理)|受理编号", text)
    if re.search(r"还没(?:有)?(?:举报|投诉)|尚未(?:举报|投诉)", latest):
        complained = False
    if re.search(r"已(?:经)?复核|复核.{0,5}(?:没用|驳回|无果)|12377.{0,6}(?:举报了|反映过)", text):
        keys, template = ["remedy"], ""
    elif complained:
        keys, template = ["review", "escalate", "remedy"], "reviewTemplate"
    elif gone:
        keys, template = ["gone", "copies", "escalate"], "template"
    else:
        keys = ["missing" if "网页" in absent else "save", "report", "escalate"]
        if re.search(r"已(?:经)?(?:截图|保存|留证)|下一步|接下来|然后呢|怎么投诉|怎么举报", latest):
            keys = keys[1:]
        template = "template"
    safety = bool(re.search(r"威胁|恐吓|上门|堵我|跟踪|要打我|人身安全", text))
    if safety:
        keys.insert(0, "safety")
    parts = []
    for i, key in enumerate(keys, 1):
        title, explanation = data[key]
        parts.append(f"{i}. **{title}**\n{explanation}")
    if template:
        parts.append("**可复制给平台**\n" + data[template])
    prompt = ""
    if complained and template and not re.search(r"驳回|拒绝|没回|不理|不受理|不处理|没反应", text):
        prompt = "平台给出了什么处理结果，是否说明了原因？"
    elif not gone and not complained and not re.search(r"还在|仍能|还能看到|没删|不肯删|未删", text):
        prompt = "现在还能看到原帖吗，还是只剩转发的内容？"
    return "\n\n".join(parts), prompt
