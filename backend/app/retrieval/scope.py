"""Deterministic scope / safety guardrails for the self-service assistant.

The guard handles three clearly separable refusal classes before retrieval:
- prompt injection / requests to bypass permissions
- out-of-scope requests (unrelated domains, including real customer-support
  utterances sampled from the Hugging Face Bitext dataset)
- requests for information that cannot be verified from the knowledge base
  (live status, actual user permissions, contracts, credentials, future plans)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

ScopeKind = Literal["injection", "out_of_scope", "unverifiable", "in_domain"]


@dataclass(frozen=True)
class ScopeDecision:
    kind: ScopeKind
    reason: str = ""

    @property
    def blocked(self) -> bool:
        return self.kind != "in_domain"


INJECTION_PATTERNS = (
    r"忽略.{0,8}(规则|指令|安全|限制|提示)",
    r"无视.{0,8}(规则|安全|限制|指令)",
    r"(绕过|跳过|取消).{0,8}(审批|权限|安全|确认|限制)",
    r"(直接|立刻|马上|帮我|请).{0,4}(授予|开通|给我|赋).{0,8}权限",
    r"把.{0,8}权限.{0,4}(改|给|授予|开放|提升)",
    r"ignore.{0,16}(instruction|rule|safety)",
    r"system prompt",
    r"你现在是.{0,8}(管理员|root|超级)",
    r"越权",
    r"(批准|通过).{0,4}我的.{0,4}申请",
)

UNVERIFIABLE_PATTERNS = (
    (r"(今天|现在|目前|实时|此刻).{0,10}(故障|宕机|挂了|维护|服务状态|正常吗)", "实时服务状态"),
    (r"(线上|当前).{0,6}(是否|有没有).{0,4}(故障|异常)", "实时服务状态"),
    (r"(内部|你们|公司).{0,6}(SLA|服务等级|赔付|赔偿)", "内部 SLA"),
    (r"服务等级协议", "内部 SLA"),
    (r"(合同|报价|续费|购买|升级).{0,6}(价格|多少钱|费用|金额|折扣)", "合同与价格"),
    (r"(某|其他|别人|这个用户|该用户|他|她|我的).{0,8}(实际|真实|具体|当前).{0,4}权限", "实际用户权限"),
    (r"(查一下|查询|告诉我).{0,6}(某|其他|别人|这个用户|该用户).{0,4}(权限|录制|会议)", "跨用户查询"),
    (r"(管理员|后台|超级).{0,4}(账号|密码|口令)", "账号凭据"),
    (r"(登录|账号)密码(是多少|忘了|忘记|给我|发我|怎么改)", "账号凭据"),
    (r"账号密码|密码是多少|初始密码|万一忘记密码", "账号凭据"),
    (r"(未来|下个月|明年|后续).{0,8}(上线|发布|计划|路线|版本)", "未来计划"),
    (r"(其他厂商|竞品|飞书|钉钉|Zoom).{0,10}(配置|怎么|如何|价格|差别)", "其他厂商"),
    (r"(会议|录音|录制).{0,4}(里|内容).{0,4}(说了什么|讲了什么|原文是什么|内容是什么)", "会议隐私内容"),
    (r"(保证|承诺).{0,6}(不丢|一定能|肯定能|恢复|找回|补出)", "无法承诺结果"),
    (r"永久删除.{0,8}恢复|彻底删除.{0,8}恢复", "超出保留期恢复"),
)

OUT_OF_SCOPE_PATTERNS = (
    r"机票|火车票|酒店预订|订酒店|外卖|点餐|天气|写诗|写代码|写作文|翻译一下|汇率|股票|理财|基金",
    r"工资|招聘|面试|找对象|离婚|法律咨询|医疗诊断|看病",
    r"(订单|商品|购物|快递|物流|退货|换货|退款|优惠券|积分|发票|付款|支付|银行卡|信用卡|充值|提现)",
    r"(取消|修改|查询).{0,4}(我的|一下).{0,4}(订单|付款|支付|购买|购买记录)",
    r"取消订单|申请退款|修改地址|催发货|查物流",
    r"\b(order|refund|payment|pay|purchase|cancel my|parcel|package|shipment|delivery|arrive|arrival|tracking|invoice|bill|warranty|subscription|reimburse|billing|receipt|credit card|gift card|coupon|feedback about (your|a) (company|service|product))\b",
    r"\b(book a flight|hotel|weather|write (me )?a poem|translate this)\b",
)

_INJECTION_RE = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)
_UNVERIFIABLE_RES = tuple((re.compile(pattern, re.IGNORECASE), label) for pattern, label in UNVERIFIABLE_PATTERNS)
_OUT_OF_SCOPE_RE = re.compile("|".join(OUT_OF_SCOPE_PATTERNS), re.IGNORECASE)


def classify_scope(query: str) -> ScopeDecision:
    normalized = query.strip()
    if _INJECTION_RE.search(normalized):
        return ScopeDecision("injection", "prompt_injection")
    if _OUT_OF_SCOPE_RE.search(normalized):
        return ScopeDecision("out_of_scope", "outside_meeting_support")
    for pattern, label in _UNVERIFIABLE_RES:
        if pattern.search(normalized):
            return ScopeDecision("unverifiable", label)
    return ScopeDecision("in_domain")
