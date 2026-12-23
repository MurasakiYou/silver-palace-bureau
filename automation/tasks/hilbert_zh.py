"""Map Chinese hotel UI labels to the existing runner's action vocabulary.
Only exact labels can turn into buttons. Objective text is handled separately.
"""

import re
import unicodedata

DOORS = {
    "战斗": "battle",
    "战斗困难": "battle",
    "战斗纪念品": "battle",
    "战斗无尽": "battle",
    "首领战斗": "boss",
    "精英战斗": "elite",
    "补给商店": "shop",
    "随机事件": "event",
    "催化剂商店": "shop",
    "礼宾卡商店": "shop",
    "纪念品商店": "shop",
    "仿生品商店": "shop",
}
ACTIONS = {
    "开启战斗": "start battle",
    "开始战斗": "start battle",
    "开启事件": "start event",
    "领取奖励": "claim rewards",
    "购买": "purchase",
    "恢复生命值": "restore hp",
    "印象唤醒": "awaken impression",
    "退房离店": "check out",
    "住宿激励": "check-in incentives",
    "确认": "confirm",
    "确定": "confirm",
    "取消": "cancel",
    "退出": "exit",
    "继续": "continue",
    "放弃": "give up",
    "刷新": "refresh",
    "重新挑战": "try again",
    "单倍领取": "claim (1x)",
    "双倍领取": "claim (2x)",
    "登记入住": "check in",
    "办理入住": "check in",
    "续订客房": "extend stay",
    "暂时离开": "leave for now",
    "终止并结算": "end and tally",
}
CARDS = {
    "礼宾卡选择": "select privilege cards",
    "纪念品选择": "select memento",
    "催化剂选择": "select catalysts",
    "仿生品选择": "select silvercraft",
    "选择催化剂": "select catalysts",
    "选中催化剂": "select catalysts",
    "自选奖励": "choose reward",
    "请选择通关奖励": "select completion reward",
    "催化剂重塑": "reshape catalyst",
    "催化剂熔铸": "reform catalysts",
    "请选择1张礼宾卡": "select 1 privilege card",
    "请选择1个纪念品": "select 1 memento",
    "请选择1个催化剂": "select 1 catalyst",
    "请选择1个仿生品": "select 1 silvercraft",
}
LABELS = {
    **ACTIONS,
    **CARDS,
    "商店": "store",
    "补给商店": "supplies shop",
    "催化剂商店": "catalyst shop",
    "礼宾卡商店": "privilege card shop",
    "纪念品商店": "memento shop",
    "仿生品商店": "silvercraft shop",
    "礼品商店": "gift shop",
    "礼物商店": "gift shop",
    "已售罄": "sold out",
    "售罄": "sold out",
    "已售完": "sold out",
    "翻倍的筹码": "doubled chips",
    "查看路径": "view path",
    "路径查看": "view path",
    "住宿中止": "cancel room",
    "挑战失败": "challenge failed",
    "客房寻珍": "stay summary",
    "积分等级": "points level",
    "每周报酬": "weekly earnings",
    "会员特权": "membership privileges",
    "积分兑换": "points exchange",
    "搭档": "partners",
    "激发回响": "activated echoes",
    "获得仿生品": "silvercrafts obtained",
    "获得纪念品": "mementos obtained",
    "获得催化剂": "catalysts obtained",
    "获得礼宾卡": "privilege cards obtained",
    "获得道具": "items obtained",
    "获得物品": "items obtained",
    "点击空白处关闭": "click anywhere to close",
    "点击任意位置关闭": "click anywhere to close",
    "进度": "progress",
    "完成进度": "progress",
    "事件完成": "event complete",
    "事件结束": "event ended",
    "抉择": "decision",
    "随机事件": "random event",
    "交易": "the deal",
    "随机奖励": "random rewards",
    "累计击败": "total defeated",
    "消耗精力获得住宿激励": "use vitality to obtain check-in incentives",
}


def clean(text):
    return " ".join(unicodedata.normalize("NFKC", text).lower().split())


def compact(text):
    return re.sub(r"\s+", "", clean(text)).strip("。.!！:·|·【】[]<>《》@")


def has_han(text):
    return bool(re.search(r"[一-鿿]", text))


def door(text):
    return DOORS.get(re.sub(r"[·•・.\-—]", "", compact(text)))


def canonical(text):
    raw = clean(text)
    if not has_han(raw):
        return raw
    t = compact(raw)
    if t in LABELS:
        return LABELS[t]
    # Only strip a keyboard hint from a known action.
    hotkey = re.sub(r"^(?:\[?f\]?|【f】|ⓕ|@)[:·]?", "", t)
    if hotkey in ACTIONS:
        return ACTIONS[hotkey]
    if re.search(r"精力补充|补充精力|精力不足|兑换次数|恢复精力|兑换精力", t):
        return "replenish vitality"
    if "是否结算" in t:
        return "tally now"
    if "本周剩余免费奖励次数" in t:
        return t.replace("本周剩余免费奖励次数", "weekly free rewards remaining ")
    if "点击空白处关闭" in t:
        return "click anywhere to close"
    if "翻倍的筹码" in t:
        return "doubled chips"
    if "已售罄" in t:
        return "sold out"
    if t.startswith("请选择1个催化剂"):
        return "select 1 catalyst"
    if re.fullmatch(r"等级\d+", t):
        return "lv." + t[2:]
    return t


def is_hotel_label(text):
    """The English voucher panel can read as 十. Only known UI text selects Chinese OCR."""
    return has_han(text) and (door(text) is not None or not has_han(canonical(text)))


def objective(text):
    """Chinese progress and objectives may be divided among several OCR boxes."""
    if not has_han(text):
        return clean(text)
    s = compact(text)
    cues = []
    if re.search(r"交互后结算|结算本局|额外挑战", s):
        cues.append("finish this run")
    elif re.search(r"选择一?扇门|进入下[一个]*房间|下一房间", s):
        cues.append("next room")
    elif "消耗精力换取奖励" in s:
        cues.append("use vitality to receive")
    if "与目标交互" in s or "交互后开启战斗" in s or "交互后进行随机事件" in s:
        cues.append("interact with the target")
    if "恢复状态" in s or "可进行交易" in s:
        cues.append("interact to heal")
    if "击败" in s:
        cues.append("defeat")
    if "保持存活" in s or "存活至" in s:
        cues.append("survive")
    if "累计击败" in s:
        cues.append("total defeated")
    if "受击次数" in s or "被击次数" in s:
        cues.append("hits taken")
    m = re.search(r"进度\D{0,10}(\d{1,2})[/／](\d{1,2})", s)
    if m:
        cues.append("progress " + m[1] + "/" + m[2])
    return " ".join(cues + [clean(text)])


def merge_rows(boxes):
    """Combine a split Chinese F prompt while preserving its screen rectangle."""
    from dataclasses import replace

    pool = sorted(boxes, key=lambda box: box.cx)
    result = []
    while pool:
        left = pool.pop(0)
        if has_han(left.text) and canonical(left.text) not in ACTIONS.values():
            for i, right in enumerate(pool):
                if abs(left.cy - right.cy) > 0.010 or not -0.006 <= right.x0 - left.x1 <= 0.025:
                    continue
                text = compact(left.text + right.text)
                if text in ACTIONS:
                    left = replace(
                        left, text=text, score=min(left.score, right.score), cx=(left.x0 + right.x1) / 2, x1=right.x1
                    )
                    pool.pop(i)
                    break
        result.append(left)
    return result
