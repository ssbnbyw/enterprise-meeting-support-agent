"""Calibrate the abstention score threshold on the fixed dataset (PR curve).

Usage:
  uv run python -m app.evals.calibration
Writes ``backend/app/evals/calibration.json``.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import make_engine
from app.evals.dataset import load_cases
from app.providers.model_gateway import MockModelProvider
from app.retrieval.calibration import CALIBRATION_PATH, TARGET_PRECISION, calibrate_threshold
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from app.retrieval.scope import classify_scope
from app.services.assistant import generate_reply
from app.services.demo_seed import seed_demo_data

VAGUE_NEGATIVE_PROBES = (
    "你好",
    "在吗",
    "这个怎么弄",
    "帮我看看这个",
    "有没有人",
    "我有个问题",
    "谢谢你的帮助",
    "嗯嗯好的",
    "随便聊聊",
    "今天心情不好",
)

# Held-out positive paraphrases used only for threshold calibration, so the
# threshold is not fitted on the exact evaluation samples it is reported on.
CALIBRATION_POSITIVE_PROBES = (
    "录制链接能设置有效期吗",
    "企业管理员怎么设置下载权限",
    "录制删掉后去哪里找回",
    "会议纪要能代替逐字稿吗",
    "为什么云录制生成失败了",
    "个人版能不能设置录制管理员",
    "同公司同事怎么看我的录制",
    "链接分享有哪些查看权限",
    "转写热词可以加多少个",
    "网络围栏是怎么限制访问的",
    "单流和多流录制有什么不同",
    "企业到期后录制还能看多久",
    "外部合作方可以申请看录制吗",
    "存储满了新录制会怎样",
    "指定主持人能管理云录制吗",
    "分享链接过期了怎么办",
    "第一次入会需要满足什么条件",
    "等候室里的成员怎么放行",
    "屏幕共享按钮是灰色",
    "摄像头被占用打不开",
    "怎么升级客户端版本",
    "企业单点登录失败怎么办",
    "套餐席位不够怎么分配",
    "开放平台Webhook回调怎么配置",
    "数据保留多久怎么删除",
    "会议人数上限是多少",
    "分组讨论室怎么结束",
    "怎样防止陌生人加入会议",
)


def compute_calibration(session: Session, provider, cases=None, *, target_precision: float = TARGET_PRECISION) -> dict:
    selected = cases or load_cases()
    positive_scores: list[float] = []
    negative_scores: list[float] = []
    negative_probes: list[str] = []

    for probe in CALIBRATION_POSITIVE_PROBES:
        reply = generate_reply(
            session, provider, tenant_id="tenant-northstar", query=probe, threshold=0.0,
            answer_mode="extractive",
        )
        if reply.meta.get("top_score") is not None and reply.meta.get("scope_reason") is None:
            positive_scores.append(float(reply.meta["top_score"]))

    for case in selected:
        if case.answerable:
            continue
        reply = generate_reply(
            session, provider, tenant_id="tenant-northstar", query=case.conversation[-1],
            history=list(case.conversation[:-1]), threshold=0.0,
            answer_mode="extractive",
        )
        if reply.meta.get("scope_reason") is None and reply.meta.get("top_score") is not None:
            negative_scores.append(float(reply.meta["top_score"]))

    for probe in VAGUE_NEGATIVE_PROBES:
        if classify_scope(probe).blocked:
            continue
        reply = generate_reply(
            session, provider, tenant_id="tenant-northstar", query=probe, threshold=0.0,
            answer_mode="extractive",
        )
        if reply.meta.get("scope_reason") is None and reply.meta.get("top_score") is not None:
            negative_scores.append(float(reply.meta["top_score"]))
            negative_probes.append(probe)

    result = calibrate_threshold(positive_scores, negative_scores, target_precision=target_precision)
    result["positive_source"] = "held_out_paraphrase_probes"
    result["negative_probes"] = negative_probes
    result["guard_blocked_negative_cases"] = sum(
        1 for case in selected if not case.answerable and classify_scope(case.conversation[-1]).blocked
    )
    return result


def main() -> None:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    provider = MockModelProvider()
    try:
        with Session(engine) as session:
            seed_demo_data(session)
            ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
            session.flush()
            result = compute_calibration(session, provider)
        payload = {
            "provider": type(provider).__name__,
            "calibrated_at": datetime.now(timezone.utc).isoformat(),
            "default_threshold": result["threshold"],
            "thresholds": {type(provider).__name__: result["threshold"]},
            **result,
        }
        CALIBRATION_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({key: value for key, value in payload.items() if key != "curve"}, ensure_ascii=False, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
