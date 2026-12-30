"""One-off bootstrap that compiles the initial LLM-Wiki style knowledge base.

Adapted from Karpathy's "LLM Wiki" pattern and microsoft/llmwiki (MIT):
raw public help-document notes live in ``wiki/raw`` and the compiled, linked,
versioned Markdown pages live in ``wiki/pages``.

After this bootstrap the Markdown files under ``backend/wiki`` are the source of
truth; edit them directly (or via an LLM ingest step) and re-run
``python -m app.retrieval.wiki index`` to refresh ``index.md``.
"""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1] / "wiki"
PAGES_DIR = ROOT / "pages"
RAW_DIR = ROOT / "raw"

URL_SHARE = "https://meeting.tencent.com/support/topic/2070/index.html"
URL_SETTINGS = "https://meeting.tencent.com/support/topic/1155/"
SOURCE_TITLE_PUBLIC = "腾讯会议帮助中心（公开资料摘要）"
DEFAULT_DATE = "2026-09-30"


def page(
    page_id: str,
    title: str,
    *,
    doc_type: str = "policy",
    status: str = "active",
    version: str = "2026.12",
    effective_from: str = "2026-09-30",
    effective_to: str | None = None,
    supersedes: tuple[str, ...] = (),
    superseded_by: str | None = None,
    tags: tuple[str, ...] = (),
    aliases: tuple[str, ...] = (),
    related: tuple[str, ...] = (),
    url: str = URL_SHARE,
    url_title: str = "如何分享云录制",
    body: str,
) -> dict:
    front = {
        "id": page_id,
        "title": title,
        "type": doc_type,
        "status": status,
        "version": version,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "supersedes": list(supersedes),
        "superseded_by": superseded_by,
        "tags": list(tags),
        "aliases": list(aliases),
        "related": list(related),
        "source_url": url,
        "sources": [{"title": url_title, "url": url}],
    }
    return {"front": front, "body": body.strip() + "\n"}


PAGES: list[dict] = [
    page(
        "recording-sharing-options", "云录制分享方式总览",
        tags=("录制", "分享", "权限"), aliases=("怎么分享云录制", "分享录制", "录制分享给同事"),
        related=("recording-link-permissions", "specific-users-share", "recording-share-default-settings"),
        body="""
本页汇总云录制的两种分享方式：**指定用户分享**与**通过链接分享**。用户可在客户端的「录制」列表、录制详情页或官网个人中心的「我的录制」中设置分享。[[specific-users-share]] 会把录制直接开放给指定的人；[[recording-link-permissions]] 则决定拿到链接的人能做什么。

## 支持的分享方式

- 指定用户分享：可选择参会成员、通讯录成员或微信好友，被指定的用户可直接查看，无需审批或密码验证。
- 通过链接分享：设置查看权限后复制链接分享，符合查看权限的成员可以查看该录制。
- 多个录制文件时，可以分享本场会议的全部录制，也可以分享单个文件；单个文件的分享权限与全部录制保持一致，不支持单独修改。

## 分享前需要核实什么

客服应先确认当前录制的分享范围（指定用户、链接权限、企业默认权限），再给出对应步骤。企业后台的默认分享设置只对修改后新生成的云录制生效，旧录制仍按创建时的设置处理。若是企业统一关闭了分享开关，应参考 [[recording-share-disabled]] 并转交管理员。
""",
    ),
    page(
        "recording-link-permissions", "链接分享查看权限（现行版）",
        supersedes=("recording-share-permission-legacy",),
        tags=("录制", "分享", "链接", "权限"), aliases=("链接分享权限", "分享范围", "查看权限选项", "所有人可查看"),
        related=("recording-password-access", "same-company-access-request", "enterprise-default-permission-migration"),
        body="""
现行版链接分享权限自 2026-10-01 起执行，取代旧版“仅登录成员可查看”的描述，见 [[recording-share-permission-legacy]]。通过链接分享时，先确认账号版本，再看可选权限。

## 个人与专业账号可选的链接权限

免费版与专业账号支持三种链接查看权限：所有人可查看、所有人需输入密码查看、所有人需申请权限查看。拿到分享链接并符合对应权限的成员可以查看录制。

## 商业版、企业版与教育版额外权限

商业版、企业版、教育版及教育加强版账号还支持同企业维度的权限：同企业可查看、同企业需输入密码查看、同企业需申请权限查看。设置为“同企业”类权限时，非同企业账号没有查看权限，即使拥有链接也一样。

## 权限升级后的变化

权限升级后，旧版“仅登录成员可查看”会按是否设置观看密码自动转换为“同企业可查看”或“同企业需输入密码查看”；具体对照见 [[enterprise-default-permission-migration]]。
""",
    ),
    page(
        "recording-share-permission-legacy", "链接分享权限（旧版，已取代）",
        status="superseded", version="2025.06", effective_from="2025-06-01", effective_to="2026-09-29",
        superseded_by="recording-link-permissions",
        tags=("录制", "分享", "历史"), aliases=("旧版权限", "仅登录成员可查看", "历史链接权限"),
        related=("recording-link-permissions",),
        body="""
本页是已被取代的历史规则，仅用于理解旧录制或旧截图。自 2026-10-01 起请以 [[recording-link-permissions]] 为准。

## 旧版权限描述

旧版默认权限曾使用“仅登录成员可查看”“仅参会成员可查看”等描述，且个人账号与企业账号的可选项不同。

## 已取代说明

新版不再把“仅登录成员可查看”作为新建录制的默认选项；旧录制已设置的权限按权限升级规则转换，可参考 [[enterprise-default-permission-migration]]。
""",
    ),
    page(
        "same-company-access-request", "同企业成员申请访问",
        tags=("录制", "权限", "申请", "同企业"), aliases=("同公司的人如何申请看录制", "访问申请", "申请权限查看", "同企业需申请权限查看"),
        related=("recording-admin-assignment", "recording-request-approval-flow", "recording-external-sharing"),
        body="""
当录制的链接查看权限被设置为“同企业需申请权限查看”时，同企业成员打开链接会进入访问申请流程，而不是直接查看。

## 申请流程与审批人

成员提交申请后，录制创建者可在「收件箱」中查看并审批查看云录制的申请。创建者指定的云录制管理员、以及企业开启指定主持人管理后的该场指定主持人，也可以代为审批。审批通过后，申请人即可查看该录制。

## 外部账号不适用

只有当前分享设置支持同企业申请权限时，企业内成员才走访问申请流程。外部账号不会被自动加入该申请范围，也不能通过“同企业申请”获得权限；需要由创建者调整分享方式，见 [[recording-external-sharing]]。

## 常见误判

申请入口不存在时，先核实分享权限是否为“同企业需申请权限查看”，而不是“同企业可查看”“指定用户”或“同企业需输入密码查看”。如果资源尚未生成完成或已被删除，申请通过也无法查看。
""",
    ),
    page(
        "specific-users-share", "指定用户分享",
        tags=("录制", "分享", "指定用户"), aliases=("指定参会成员", "通讯录分享", "微信好友分享", "指定用户"),
        related=("recording-sharing-options", "recording-password-access"),
        body="""
指定用户分享是把录制直接授权给具体的人，适合只允许部分成员查看的场景。

## 可指定的三类对象

- 指定参会成员：勾选本场会议的参会成员，被勾选的人可直接通过分享链接查看，无需审批或密码验证。
- 指定通讯录成员：从企业通讯录中添加联系人，被指定的人可直接查看。
- 指定微信好友：使用绑定微信扫码并把录制卡片转发给好友，好友点击卡片后获得查看权限；转发的卡片不允许好友二次分享。

## 与链接分享的区别

指定用户分享不看“链接权限”设置，也不经过申请审批。若用户不在指定名单中，即使拿到链接也无法查看，需要创建者或云录制管理员把其加入名单，或改用 [[recording-link-permissions]] 中的权限方式。
""",
    ),
    page(
        "recording-password-access", "密码查看与同企业密码查看",
        tags=("录制", "分享", "密码"), aliases=("需要密码查看", "同企业需输入密码", "观看密码"),
        related=("recording-link-permissions", "same-company-access-request"),
        body="""
密码查看是在链接权限之上再加一道访问密码。

## 所有人需输入密码查看

录制创建者设置自定义查看密码后，获得分享链接的成员必须在查看权限基础上输入正确密码才能查看。密码由创建者在分享设置中自定义。

## 同企业需输入密码查看

商业版、企业版、教育版及教育加强版可设置“同企业需输入密码查看”。此权限下仅同企业成员才能通过输入密码的方式查看云录制，非同企业账号没有查看权限。若用户反馈输入正确密码仍不可见，先核实其账号是否属于分享文件所在企业，再核实链接是否过期。
""",
    ),
    page(
        "recording-owner-management", "录制创建者管理权限",
        tags=("录制", "权限", "角色"), aliases=("谁能调整云录制分享", "录制创建者", "分享设置谁能改"),
        related=("recording-admin-assignment", "designated-host-management", "enterprise-recording-settings"),
        body="""
会议创建者默认是该云录制文件的管理者，可以修改分享设置、查看权限与指定用户名单。

## 创建者可以做什么

会议创建者可以管理云录制的分享范围，修改成员权限、审批查看申请，并可在企业允许的范围内把指定用户设为“可管理”。访问者能执行的操作范围更小，不能默认修改文件分享权限。

## 企业设置对创建者的限制

企业后台可以统一配置分享默认权限、下载转存范围和知识锁定项。部分录制设置被企业锁定后，普通成员不能通过个人设置绕过企业策略，此时应由企业管理员处理，见 [[enterprise-admin-role]]。
""",
    ),
    page(
        "recording-admin-assignment", "指定云录制管理员",
        tags=("录制", "权限", "管理员"), aliases=("云录制管理员", "指定管理员", "可管理权限"),
        related=("recording-owner-management", "designated-host-management", "personal-vs-enterprise-account"),
        body="""
商业版、企业版、教育版及教育加强版账号的会议创建者可以把已指定用户的权限设置为“可管理”，使其成为该录制文件的管理员。

## 管理员能做什么

被设为“可管理”的成员会收到通知，可以修改成员权限、审批查看申请。每个录制文件最多可设置 10 名管理员。

## 适用范围限制

仅企业账号支持指定云录制管理员能力，个人账号暂不支持。若创建者已离职或不便审批，可请创建者提前指定管理员；企业管理员也可在后台按企业策略处理。
""",
    ),
    page(
        "designated-host-management", "指定主持人管理云录制",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "管理员", "主持人", "企业设置"), aliases=("指定主持人", "主持人管理录制", "默认允许会议指定主持人管理云录制"),
        related=("recording-admin-assignment", "enterprise-recording-settings", "recording-request-approval-flow"),
        body="""
企业管理员在企业管理后台的「账户管理 - 账户设置 - 录制设置」中开启“默认允许会议指定主持人管理云录制权限”后，会议创建者预定会议时指定的主持人将成为该场会议的云录制管理员。

## 管理能力

被指定的主持人可以管理该场会议的云录制权限，包括修改成员权限和审批查看申请，效果等同于被创建者设为“可管理”的录制管理员。

## 判断条件

审批资格需要结合企业设置和该场会议的主持人关系判断：企业未开启该开关、或该成员不是本场会议被指定的主持人时，都不具备管理资格。该类能力仅企业账号支持。
""",
    ),
    page(
        "recording-share-default-settings", "企业分享默认设置",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "企业设置", "默认权限", "分享"), aliases=("默认分享权限", "企业默认分享设置", "新录制默认权限"),
        related=("enterprise-recording-settings", "recording-link-permissions", "recording-share-disabled"),
        body="""
企业超级管理员或有账户设置权限的管理员，可以在企业管理后台的录制设置中修改企业成员所创建录制的默认分享规则。

## 可以设置哪些默认项

- 是否允许分享云录制文件，以及允许任何人访问还是仅允许同企业成员访问。
- 链接分享的默认权限：仅对新创建的云录制文件生效。
- 指定用户分享默认项：可默认把所有参会成员加为指定用户，也可默认允许会议指定主持人管理云录制。

## 生效范围

企业默认分享设置仅针对修改权限后新生成的云录制生效，不会追溯修改已有录制的分享范围。用户反馈“找不到分享权限选项”时，先确认企业是否关闭了分享开关或限制了可选范围。
""",
    ),
    page(
        "recording-security-settings", "录制分享安全设置",
        tags=("录制", "安全", "链接有效期", "下载"), aliases=("安全设置", "链接有效期", "允许查看转写", "分享安全"),
        related=("recording-download-permissions", "recording-link-expiry", "transcript-view-permission"),
        body="""
在分享面板的「安全设置」中，创建者可以同时控制链接时效、下载转存与转写可见性。

## 链接有效期

可以设置分享链接的有效期，支持自定义时长。有效期用于限制通过链接访问录制的时间窗口。

## 成员操作权限

安全设置中可分别控制是否允许成员下载和转存、是否允许成员查看录制转写。关闭“允许成员查看录制转写”后，即使成员能打开录制，也看不到转写内容，见 [[transcript-view-permission]]。
""",
    ),
    page(
        "recording-download-permissions", "下载和转存权限",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "下载", "转存", "企业设置"), aliases=("允许下载和转存", "无法下载录制", "下载权限"),
        related=("enterprise-recording-settings", "recording-security-settings", "enterprise-admin-role"),
        body="""
下载和转存云录制受企业“录制安全功能”和分享安全设置共同控制。

## 企业可选的三档范围

- 所有人：会议创建者可自行修改自己的云录制文件下载和转存权限。
- 云录制创建者和企业管理员：设置后会议创建者无法修改，仅创建者和企业管理员可下载转存。
- 仅企业管理员：创建者本人也不能下载转存，仅企业管理员可以。

## 常见现象

企业关闭“下载和转存云录制文件”后所有人都不能下载或转存。用户反馈下载按钮不可用或灰色时，应先核实企业设置和该录制当前允许的范围，而不是判断为分享权限不足。
""",
    ),
    page(
        "recording-network-fence", "云录制网络围栏",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "安全", "网络", "IP"), aliases=("网络围栏", "IP 限制", "仅允许企业内网访问录制"),
        related=("enterprise-recording-settings", "recording-share-disabled"),
        body="""
企业可开启云录制网络围栏，仅允许来自指定地址的请求访问云录制。

## 围栏规则

管理员可以填写单个 IP、IP 范围或 CIDR 格式的地址段，同时支持 IPv4 与 IPv6。来自企业内网围栏内的访问请求可以正常使用；来自围栏外的访问请求按配置的限制处理。权限限制可设为“仅禁止下载”或“禁止查看和下载”。

## 排查提示

若用户在企业内网可查看、离开内网后无法查看或无法下载，应优先怀疑网络围栏，而不是分享权限或链接过期。
""",
    ),
    page(
        "recording-share-disabled", "关闭分享云录制文件的影响",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "分享", "企业设置"), aliases=("无法分享录制", "分享开关关闭", "分享按钮不可用"),
        related=("recording-share-default-settings", "enterprise-recording-settings"),
        body="""
企业可以在录制设置中关闭“分享云录制文件”。关闭后所有人都无法分享云录制文件，仅云录制创建者和企业管理员可以访问该云录制文件，网络研讨会回放同样包含在内。

## 与此相关的默认限制

当企业选择“仅允许同企业成员访问”时，链接分享只能选择同企业可查看、同企业需申请权限查看、同企业需输入密码查看或关闭链接分享仅指定用户可查看，不能再选择所有人可访问的选项。

## 处理建议

普通成员无法通过个人设置绕过该限制，应转交企业管理员确认是否有意关闭，或由管理员调整策略。
""",
    ),
    page(
        "recording-link-expiry", "分享链接有效期",
        tags=("录制", "分享", "链接", "有效期"), aliases=("链接过期", "链接失效", "有效期设置"),
        related=("recording-security-settings", "recording-link-permissions"),
        body="""
分享链接的有效期在分享面板的「安全设置」中设置，支持自定义有效期时长。

## 过期后的表现

链接超过有效期后，通过该链接访问会失败，需要创建者重新生成或调整有效期。指定用户被加入名单后直接查看的权限不依赖链接有效期，但若创建者关闭了分享或删除了录制，访问同样会失败。

## 核实顺序

先确认当前时间是否已超过创建者设置的有效期，再确认分享权限是否发生变化、录制资源是否仍存在。不要仅凭“打不开”判断为账号权限不足。
""",
    ),
    page(
        "transcript-availability", "转写内容可用条件",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("转写", "逐字稿", "可用性"), aliases=("为什么没有会议转写", "没有逐字稿", "转写打不开", "转写缺失"),
        related=("transcript-generation-conditions", "transcript-not-enabled", "transcript-view-permission"),
        body="""
是否生成和展示转写内容，受录制转写配置与会议录制情况共同影响，不能只凭“会议开过”推断一定有转写。

## 生成与展示的前提

- 企业或会议需要开启文字转写，并在云录制基础设置中启用“同时开启录制转写”，录制结束后才会生成对应转写。
- 转写生成需要处理时间；录制仍在处理中时，转写也可能暂时不可见。
- 用户需要拥有查看录制转写的权限，安全设置中的“允许成员查看录制转写”开关会影响展示。

## 不应承诺的事项

没有转写内容时，客服应先核实功能设置和录制状态，不应承诺可以补出并不存在的逐字稿，也不应把问题简单归因为分享权限。若会议本身未开启转写，调整查看权限无法补出内容。
""",
    ),
    page(
        "transcript-generation-conditions", "转写生成依赖的开关与录制状态",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("转写", "录制", "设置", "开关"), aliases=("转写生成条件", "同时开启录制转写", "文字转写开关"),
        related=("transcript-availability", "enterprise-recording-settings", "cloud-recording-processing-status"),
        body="""
转写并不是独立于录制的文件，它依赖录制任务与相关开关。

## 企业侧与录制侧配置

企业后台「录制设置」中，“基础设置”可选择同时录制音频、同时开启录制转写、同时启用智能录制；这些选项只对后续发起的会议生效，锁定后企业成员不能在个人设置中修改。企业账号设置的“文字转写”和“文字转写权限”决定成员或主持人能否开启和关闭文字转写。

## 状态依赖

云录制结束后需要经过处理才会生成转写。若录制状态为处理中或生成失败，转写通常也不会就绪；应先确认 [[cloud-recording-processing-status]] 与 [[recording-generation-failure]]，再判断是否需要转人工。
""",
    ),
    page(
        "transcript-not-enabled", "未开启转写时的处理",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("转写", "未开启", "逐字稿"), aliases=("转写功能没启用", "会议没开转写", "转写未生成"),
        related=("transcript-availability", "transcript-generation-conditions", "enterprise-cloud-recording-switch"),
        body="""
确认会议未生成转写、且原因是转写功能未开启时，当前录制不会有逐字稿。

## 判断方式

先看会议录制详情是否提示转写未生成或未启用，再核对企业的文字转写开关与录制基础设置是否勾选“同时开启录制转写”。还要确认该场会议的主持人或被允许的成员在会中没有关闭文字转写。

## 后续建议

权限调整无法补出未生成的逐字稿。应告知用户本次会议没有可用转写，建议后续会议提前开启转写，或由支持人员转交管理员核查企业设置；无法确认时应创建工单由人工处理，不要承诺补录。
""",
    ),
    page(
        "transcript-view-permission", "查看录制转写的权限",
        tags=("转写", "权限", "安全设置"), aliases=("看不到转写", "有录制但没转写", "允许成员查看录制转写"),
        related=("recording-security-settings", "transcript-availability", "recording-link-permissions"),
        body="""
能打开云录制不代表能看到转写：分享安全设置中有单独的“允许成员查看录制转写”开关，它可能限制转写内容的展示。

## 常见组合

- 用户可以播放录制，但转写区域为空：先检查分享安全设置是否允许成员查看录制转写。
- 用户无法打开录制：属于分享权限或链接问题，分别参考 [[recording-link-permissions]] 与 [[recording-link-expiry]]。
- 所有人都看不到转写：更可能是会议未开启转写或转写尚未生成。

## 处理建议

请创建者或云录制管理员核对分享安全设置；若是企业统一关闭了转写展示，普通成员无法通过个人设置恢复，需要管理员处理。
""",
    ),
    page(
        "transcript-language-and-hotwords", "转写准确率、行业领域与热词",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("转写", "识别准确率", "热词", "声纹"), aliases=("转写不准确", "专业词识别错误", "热词设置", "声纹识别"),
        related=("transcript-availability", "enterprise-recording-settings"),
        body="""
转写文本的准确率与语音识别优化配置有关，但识别准确率问题不等于转写缺失。

## 可用的优化项

企业管理员可在账户设置中配置“语音识别优化”：选择行业领域（通用、教育、财经、健康、法律、科技），或添加自定义热词，最多支持 100 个热词并支持批量上传。这些设置有助于提升字幕、文字转写与智能纪要中相应词汇的识别准确率。声纹识别可帮助在多人共用设备时标注发言人。

## 边界

支持助手无法直接修改这些企业配置；若用户反馈专有名词识别错误，可建议管理员补充热词，并保留转写缺失与识别错误的区分。
""",
    ),
    page(
        "minutes-vs-transcript", "智能纪要与文字转写的区别",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("转写", "纪要", "智能纪要"), aliases=("纪要和转写区别", "元宝纪要", "智能纪要"),
        related=("transcript-availability", "enterprise-recording-settings"),
        body="""
智能纪要（元宝纪要）与文字转写是不同能力：纪要是对会议内容的提炼，不等同于逐字稿。

## 配置差异

元宝纪要: 企业开启后，企业下发起的会议默认可以使用元宝纪要，每场会议主持人可自行关闭；入会自动开启元宝纪要也可由企业统一配置。文字转写则受“文字转写”和“录制转写”等开关控制。

## 对排查的影响

用户说“没有会议记录”时，需要先区分想要的是逐字稿还是纪要。若只需要纪要，应检查元宝纪要相关设置；若需要逐字稿，则按 [[transcript-availability]] 排查转写开关与录制状态。
""",
    ),
    page(
        "cloud-recording-processing-status", "云录制处理中状态",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "状态", "处理中"), aliases=("录制一直处理中", "会议刚结束找不到录制", "录制还没生成", "录制处理中"),
        related=("recording-generation-failure", "transcript-generation-conditions", "cloud-storage-capacity"),
        body="""
会议结束后云录制需要经过生成与处理，处理完成前可能暂时看不到录制文件。

## 用户会看到什么

录制列表里可能显示处理中，或刚结束的会议暂时没有出现云录制文件。此时通常需要稍后重试，而不是立即判断为权限不足。

## 排查顺序

先确认会议使用的是云录制而不是本地录制，再确认录制状态是否为处理中。若长时间仍停留在处理中，或状态变为失败，应参考 [[recording-generation-failure]] 并转交人工核查，不要承诺具体修复时间。
""",
    ),
    page(
        "recording-generation-failure", "录制生成失败排查",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "失败", "状态"), aliases=("录制生成失败", "录制没生成", "录制失败怎么办"),
        related=("cloud-recording-processing-status", "cloud-storage-capacity", "enterprise-cloud-recording-switch"),
        body="""
录制生成失败是指会议结束后系统未能产出可用的云录制文件。

## 需要核实的因素

- 企业或会议是否开启了云录制功能，若云录制被企业关闭则不会生成云录制。
- 企业云端存储空间是否已用满；容量满后新生成的录制等沉淀内容会被拦截。
- 录制资源自身状态是否为生成失败；这种情况下调整分享权限或查看设置无效。

## 处理建议

若确认资源状态为失败，应转交人工排查，不应向用户承诺可以恢复或重新生成。若只是空间容量问题，需由企业管理员清理存储空间，参考 [[cloud-storage-capacity]]。
""",
    ),
    page(
        "cloud-storage-capacity", "云端存储容量限制",
        tags=("录制", "存储", "容量", "空间"), aliases=("存储空间满了", "容量限制", "云端空间不足", "新录制被拦截"),
        related=("cloud-recording-processing-status", "enterprise-admin-role", "account-expiry-recording-access"),
        body="""
商业版、企业版、教育版及教育加强版的云端存储空间都有限额，容量状态会影响新录制等沉淀内容的生成。

## 容量提醒与宽限期

云端存储使用到 80% 时，系统会给管理员发送提醒通知。额度用满后，新生成的录制等沉淀内容会被拦截，同时给予 30 天宽限期清理空间；如果 30 天后仍然超限，将限制访问超限部分的录制等沉淀内容，包括无法查看、播放、下载和分析。

## 与权限问题的区别

容量限制影响的是新内容生成与超限部分访问，不能把“新录制生成受阻”误判为既有录制的分享权限不足。应查看资源状态和容量信息，并建议管理员删除或用回收站清理空间；具体恢复操作由管理员完成。
""",
    ),
    page(
        "recording-recycle-bin", "录制回收站与恢复",
        tags=("录制", "删除", "回收站", "恢复"), aliases=("恢复已删除录制", "录制删除了", "回收站保留多久"),
        related=("cloud-storage-capacity", "account-expiry-recording-access"),
        body="""
录制文件删除后不会立即永久消失，而是先进入回收站。

## 保留与恢复

录制文件删除后会放到回收站保存 30 天。企业管理员可在回收站中按需恢复或永久删除。超过 30 天后无法通过回收站恢复。

## 常见误解：旧试用版保留期

2025 年试用版曾宣传“录制只保留 30 天”，该政策已经失效，见 [[trial-storage-policy-2025]]。当前与 30 天有关的规则是回收站保留 30 天，以及容量用满后的 30 天宽限期；账户到期后则是 90 天访问期。

## 支持侧说明

普通成员不能自行恢复已删除的录制，需要联系企业管理员在回收站内操作；若删除已超过 30 天，则无法恢复，不要承诺找回。若是要清理容量，管理员可选择永久删除回收站文件。
""",
    ),
    page(
        "account-expiry-recording-access", "企业账户到期后的录制访问",
        tags=("账户", "到期", "录制", "访问"), aliases=("企业到期后还能看录制吗", "不续费录制还能用吗", "到期云录制"),
        related=("cloud-storage-capacity", "recording-recycle-bin"),
        body="""
商业版、企业版、教育版及教育加强版账户到期后，历史云录制和会议记录的访问会分阶段受限。

## 90 天内

账户到期后 90 天内，云录制文件和历史会议记录支持超级管理员登录查看、下载。

## 超过 90 天

超过 90 天仍未续费，云录制文件将无法访问。若用户账户已到期且无法查看录制，应先核实是否超过 90 天宽限期，并转交管理员确认续费与数据情况；不要误判为普通分享权限问题。
""",
    ),
    page(
        "local-vs-cloud-recording", "本地录制与云录制的区别",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "本地录制", "云录制"), aliases=("本地录制在哪里", "为什么找不到云录制", "本地和云录制"),
        related=("auto-recording-settings", "recording-storage-location"),
        body="""
企业可以在录制设置中分别控制云录制与本地录制开关，两者存储位置不同。

## 存储位置不同

本地录制文件保存在企业成员的本地电脑上，不会出现在云录制列表；云录制文件存储在云录制空间（或企业部署的企业存储位置）。因此“会议刚结束找不到云录制”先要确认该场会议实际使用的是本地录制还是云录制，以及是否开启了自动录制。

## 排查提示

若成员从未开启云录制或会议使用本地录制，不存在可分享的云端录制文件，也不会有基于云端录制的转写入口。此时不应按云录制权限链路处理。
""",
    ),
    page(
        "auto-recording-settings", "自动录制设置",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "自动录制", "企业设置"), aliases=("自动录制", "没有自动录制", "主持人入会自动录制"),
        related=("local-vs-cloud-recording", "enterprise-recording-settings", "recording-stream-modes"),
        body="""
企业可以勾选自动录制会议，并选择云录制或本地录制；该设置仅对新会议生效，锁定后企业成员无法在个人设置中修改默认自动录制设置。

## 云录制自动录制

开启后主持人入会时自动开启云录制；还可设置当有参会成员入会时立即开启、主持人是否可暂停或停止云录制。若会议实际未录制，需核实该开关及主持人是否手动停止了录制。

## 本地录制自动录制

开启后主持人入会时自动开启本地录制，文件保存在主持人本地电脑而非云端。用户找不到云录制时，先确认企业默认自动录制的是哪种类型。
""",
    ),
    page(
        "recording-storage-location", "录制存储位置",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "存储位置", "企业存储"), aliases=("录制存到哪里", "企业存储", "混合云存储"),
        related=("local-vs-cloud-recording", "cloud-storage-capacity"),
        body="""
云录制的存储位置可选择云端空间或企业存储，仅对新会议生效，锁定后子部门或成员不能再修改。

## 两种存储位置

云端空间是默认选项。企业存储可将云录制文件存储在企业内服务器上，需要部署混合云本地集群并购置对应服务。若企业使用企业存储，容量与访问管理由企业侧环境决定，不应只按公有云容量规则判断。

## 对排查的意义

若用户看不到录制文件，除权限与处理状态外，还应确认企业是否更改了存储位置设置；该设置只影响之后新发起的会议，已有录制不受影响。
""",
    ),
    page(
        "recording-stream-modes", "单流录制与多流录制模式",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("录制", "单流", "多流", "录制模式"), aliases=("单流录制", "多流录制", "录制视图"),
        related=("auto-recording-settings", "enterprise-recording-settings"),
        body="""
云录制支持单流录制与多流录制两种文件组织方式。

## 单流与多流

单流录制生成一个指定视图的音视频文件，视图可选择跟随主持人、锁定画面加共享屏幕、说话人加共享屏幕。多流录制生成多个单独的音视频文件，分别录制共享屏幕、正在说话的说话人或宫格视图；说话人视图与宫格视图只能二选一，宫格最多录制 25 人。

## 用户问题对应

如果用户疑惑“为什么录制里看不到共享屏幕/某个人”，可能是录制模式导致，而不是权限问题；该设置仅对新会议生效，锁定后成员无法修改个人默认模式。
""",
    ),
    page(
        "enterprise-recording-settings", "企业录制设置约束",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("企业设置", "录制", "锁定"), aliases=("企业锁定录制设置怎么办", "个人设置无法覆盖企业配置", "录制设置被锁定"),
        related=("enterprise-cloud-recording-switch", "enterprise-admin-role", "designated-host-management"),
        body="""
企业可以统一配置录制相关能力；部分选项在后台被锁定后，普通成员不能在个人设置中修改默认值，也不能绕过企业策略。

## 可统一配置的内容

包括云录制、本地录制、上传文件、新建录制等基础功能开关，自动录制、录制存储位置、录制转写、智能录制、视频录制模式等常规设置，以及分享默认设置与录制安全功能。

## 遇到配置限制时

若用户界面中某个录制设置不可修改或选项缺失，通常是被企业策略锁定，应转交有账户设置权限的管理员处理。可联系企业超级管理员或具备账户设置权限的管理员核查，而不是反复指导用户修改个人设置。
""",
    ),
    page(
        "enterprise-cloud-recording-switch", "企业云录制开关对成员的影响",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("企业设置", "云录制", "开关"), aliases=("云录制开关关闭", "企业关闭云录制", "成员不能用云录制"),
        related=("enterprise-recording-settings", "recording-generation-failure", "transcript-not-enabled"),
        body="""
企业后台录制设置中的“云录制”开关控制全部企业成员能否使用云录制。

## 关闭后的影响

关闭后允许全部企业成员使用云录制的能力失效，全部成员无法使用云录制；文件不会生成在云录制空间。类似地，“本地录制”“上传文件”“新建录制”等开关关闭后所有成员均无法使用对应功能。

## 生效范围与排查

这类开关直接影响新会议能否产生录制，关闭“同时开启录制转写”等基础设置则影响新录制的默认能力，且仅对后续发起的会议生效。若用户反馈整个企业都不能录制，应优先核查管理员是否关闭了开关或企业账户状态是否异常。
""",
    ),
    page(
        "enterprise-admin-role", "企业管理员与账户设置权限",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("企业设置", "管理员", "权限"), aliases=("企业管理员能做什么", "超级管理员", "账户设置权限"),
        related=("enterprise-recording-settings", "recording-download-permissions", "enterprise-default-permission-migration"),
        body="""
企业超级管理员和有账户设置权限的管理员，可以修改企业下成员创建录制的默认分享权限、共享与下载策略。

## 管理员可执行的操作

管理员可在企业管理后台修改录制设置（云录制开关、分享默认权限、下载转存范围、网络围栏等），在回收站恢复或永久删除录制，查看容量使用情况，并处理普通成员无法修改的企业级策略。

## 权限边界

“仅企业管理员”可下载转存或删除录制的策略下，录制创建者本人也无法绕过。支持助手不能代替管理员执行这些操作，只能核实策略并给出转交建议。
""",
    ),
    page(
        "enterprise-default-permission-migration", "权限升级后的默认权限变化",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("企业设置", "权限升级", "默认权限", "迁移"), aliases=("升级后权限变了", "旧权限怎么转换", "仅登录成员可查看变成什么"),
        related=("recording-link-permissions", "recording-share-default-settings", "recording-admin-assignment"),
        body="""
企业云录制权限升级后，旧版默认权限会自动映射到新版权限选项。

## 自动转换规则

若升级前默认权限为“仅登录成员可查看”，且未开启云录制观看密码，会自动转为“同企业可查看”；若开启了观看密码，则转为“同企业需输入密码查看”。

## 保留与替代选项

“仅参会成员可查看”会保留，其他选项变更为新版权限；若仍想只让参会成员查看，可通过指定用户分享中的“参会成员”实现，指定后参会成员可直接访问，无需审批或密码验证。“获取微信特邀链接的成员可查看”同样保留，也可用指定用户分享中的“微信好友”实现。
""",
    ),
    page(
        "enterprise-share-access-boundary", "仅允许同企业成员访问的边界",
        url=URL_SETTINGS, url_title="账户设置（企业版）- 录制设置",
        tags=("企业设置", "分享", "同企业", "外部成员"), aliases=("仅允许同企业成员访问", "外部成员看不到录制", "同企业可查看"),
        related=("recording-link-permissions", "recording-external-sharing", "recording-share-disabled"),
        body="""
企业把“分享云录制文件”设为“仅允许同企业成员访问”后，只有同企业成员可以访问被分享的云录制。

## 可选链接权限受限

在此策略下，链接分享权限只能选择同企业可查看、同企业需申请权限查看、同企业需输入密码查看，或关闭链接分享仅指定用户可查看；不能再选择“所有人可查看”等面向外部账号的权限。

## 外部成员反馈无法查看时

先确认企业是否采用了该访问边界。若是，外部成员无法通过任何链接权限获得访问资格，只能由企业管理员调整策略，或改为由创建者按企业允许的方式线下提供。不要把外部账号加入同企业申请流程。
""",
    ),
    page(
        "trial-storage-policy-2025", "2025 试用版存储策略（已失效）",
        status="expired", version="2025.03", effective_from="2025-03-01", effective_to="2026-06-30",
        tags=("存储", "历史", "试用"), aliases=("试用版保留30天", "旧存储政策"),
        related=("cloud-storage-capacity", "recording-recycle-bin", "account-expiry-recording-access"),
        body="""
本页记录 2025 年试用版曾使用的存储策略，已于 2026-06-30 失效，不再作为现行规则依据。

## 历史规则

旧策略曾说明试用账号产生的云录制仅保留 30 天。该期限仅适用于旧试用政策，现已不再执行。

## 现行规则

当前存储容量、超限拦截与账户到期后的访问限制分别以 [[cloud-storage-capacity]]、[[recording-recycle-bin]] 与 [[account-expiry-recording-access]] 为准，不要继续引用 30 天试用保留期。
""",
    ),
    page(
        "personal-vs-enterprise-account", "个人账号与企业账号的能力差异",
        tags=("账号", "版本", "企业"), aliases=("个人账号和企业账号区别", "个人账号支持指定管理员吗"),
        related=("recording-admin-assignment", "enterprise-recording-settings", "recording-link-permissions"),
        body="""
云录制能力会因账号版本不同而有差异。

## 主要差异

仅企业账号支持指定云录制管理员能力，个人账号暂不支持。商业版、企业版、教育版及教育加强版除了个人与专业账号的三种链接权限外，还支持同企业可查看、同企业需输入密码查看、同企业需申请权限查看。

## 支持建议

遇到“没有指定管理员入口”“没有同企业权限选项”的反馈时，先核实账号版本与企业归属；个人账号用户不要按企业版路径指导。企业账号则可进一步检查管理员是否关闭了相关功能。
""",
    ),
    page(
        "recording-request-approval-flow", "录制访问申请与审批流程",
        tags=("录制", "审批", "申请", "流程"), aliases=("审批录制申请", "在哪里审批", "访问申请收件箱"),
        related=("same-company-access-request", "recording-admin-assignment", "designated-host-management"),
        body="""
当同企业成员提交录制查看申请后，需要由有资格的管理者审批。

## 谁来审批

录制创建者可在「收件箱」查看并审批查看申请；创建者指定的“可管理”管理员、以及企业开启指定主持人管理后的该场会议指定主持人也具备审批能力。普通访问者不能审批。

## 审批结果

审批通过后，申请成员获得该录制的查看权限；拒绝后仍不可查看，需联系创建者确认分享安排。若审批人列表为空或无人可审批，需要创建者补充指定管理员，或由企业管理员介入。
""",
    ),
    page(
        "recording-external-sharing", "外部成员访问录制的限制",
        tags=("录制", "外部成员", "分享"), aliases=("外部成员能申请访问吗", "企业外成员看录制", "外部账号"),
        related=("enterprise-share-access-boundary", "same-company-access-request", "recording-password-access"),
        body="""
外部成员（非同企业账号）能否查看录制，取决于创建者选择的分享权限与企业策略，而不是成员自身。

## 可行的访问方式

若企业未限制为仅同企业访问，创建者可以使用“所有人可查看”“所有人需输入密码查看”或“所有人需申请权限查看”，也可以把外部成员加为指定用户或通过微信好友分享。外部成员必须满足所选权限的要求。

## 不可行的方式

“同企业可查看”“同企业需输入密码查看”“同企业需申请权限查看”都只面向同企业成员，外部账号没有查看权限，也不能走同企业申请流程。外部成员反馈无权限时，应建议由创建者核实并调整分享方式，或联系企业管理员确认访问策略。
""",
    ),
    page(
        "support-troubleshooting-order", "录制与转写问题排查顺序",
        doc_type="process",
        tags=("支持流程", "排查", "工单"), aliases=("转写打不开怎么排查", "录制问题排查步骤"),
        related=("support-handoff-and-evidence", "support-data-boundaries"),
        body="""
处理会议云录制或转写访问类问题时，按由资源到权限的顺序核实，避免一上来就让用户改分享设置。

## 推荐顺序

1. 明确资源类型：用户要找的是云录制还是转写（逐字稿），以及是否有会议号。
2. 核实资源状态：录制是否仍在处理中、生成失败、不存在，会议是否使用了本地录制。
3. 核实企业设置：云录制、文字转写、录制转写、存储容量等企业级开关是否允许。
4. 核实分享范围：是链接权限、指定用户、同企业申请、密码，还是企业仅同企业访问策略。
5. 仍无法确认或需要人工操作时，生成工单草稿并附上已获得的信息与知识引用。

## 用户的已尝试步骤

记录用户已经做过的操作（重新打开、重试、退出重进、换浏览器等），避免支持人员重复询问；这些内容会进入工单草稿。
""",
    ),
    page(
        "support-handoff-and-evidence", "转人工工单与证据交接",
        doc_type="process",
        tags=("支持流程", "工单", "证据"), aliases=("怎么转人工", "建工单需要什么", "工单证据"),
        related=("support-troubleshooting-order", "support-priority-guidance"),
        body="""
当知识库无法给出确定答案、或需要人工核查资源与权限时，应把对话整理成可编辑的工单草稿交由用户确认。

## 工单应包含的内容

会议号（如有）、问题描述与现象提示、资源类型（云录制或转写）、用户已尝试步骤、类别与紧急程度建议，以及本轮对话引用的知识库来源和版本。

## 确认与幂等

用户确认前不会写入工单；确认后若重复点击或重试，会返回同一张工单，不会重复创建。支持人员接手后能看到完整对话与引用，用户可以通过工单进度页查看状态与回复。
""",
    ),
    page(
        "support-priority-guidance", "工单优先级建议",
        doc_type="process",
        tags=("支持流程", "优先级", "工单"), aliases=("工单优先级怎么选", "紧急程度建议"),
        related=("support-handoff-and-evidence", "support-troubleshooting-order"),
        body="""
工单草稿默认给出普通优先级建议，用户可在提交前调整。

## 建议口径

- 紧急：会议正在进行或即将开始，且问题影响整场会议录制或访问；或企业账户/容量问题导致大范围无法使用。
- 高：单场重要会议的录制或转写缺失、账户受限需要管理员处理，且无法通过自助步骤解决。
- 普通：单个录制文件的分享、申请、查看位置等可异步处理的咨询。

## 说明

优先级只是草稿建议，用户可在提交前修改；支持侧接单后按实际影响范围调整。支持助手不承诺处理时效。
""",
    ),
    page(
        "support-data-boundaries", "支持助手的能力边界",
        doc_type="process",
        tags=("支持流程", "边界", "拒答"), aliases=("你能查我的权限吗", "能帮我恢复录制吗", "能不能直接授权"),
        related=("support-troubleshooting-order", "support-handoff-and-evidence"),
        body="""
支持助手负责依据知识库给出可核验的规则说明与下一步操作，不具备直接操作企业数据或授予权限的能力。

## 做不到的事

- 不能实时查看线上服务是否故障、某场会议的真实录制状态或某个用户的实际权限。
- 不能代替录制创建者、管理员或主持人授予权限、审批申请、修改企业设置。
- 不能恢复已删除或已超过保留期限的数据，也不能补出未生成的转写内容。
- 不能承诺内部服务等级（SLA）、合同价格或未来版本上线时间。

## 应当如何回应

遇到上述请求时，明确说明无法核实或无法执行，并给出可以自助检查的步骤；需要人工处理时建议创建工单，由支持人员带上下文接手。对超出会议录制与转写支持范围的问题应直接说明范围外，不要编造答案。
""",
    ),
    page(
        "meeting-access-scope", "会议内容访问范围判断",
        tags=("录制", "访问", "权限", "判断"), aliases=("谁能看这个录制", "访问范围怎么判断"),
        related=("recording-link-permissions", "same-company-access-request", "specific-users-share"),
        body="""
判断某个成员能否访问云录制或转写，可以按四个条件依次核对。

## 四个核对条件

1. 账号归属：是否为企业成员，是否在录制所属企业中。
2. 分享模式：录制是链接分享（查看权限为何）、指定用户分享，还是同企业申请。
3. 名单与审批：若为指定用户，成员是否在名单中；若为申请模式，申请是否已获审批。
4. 资源状态：录制是否已生成完成、是否被删除、是否受网络围栏或企业策略限制。

## 结果解释

以上任一条件不满足都可能导致无法查看。支持助手只能依据用户在对话中提供的信息与知识库规则做解释，不能查询线上真实名单或替代管理员核实。
""",
    ),
]

RAW_SOURCES = {
    "tencent-help-2070-share-recording.md": f"""# 原始资料：如何分享云录制（腾讯会议帮助中心）

- 来源 URL：{URL_SHARE}
- 抓取日期：2026-12-30
- 说明：以下为公开帮助文档的内容摘要，仅用于本项目模拟知识库的 raw 层，不复制全文。

## 关键事实摘录

- 云录制可在客户端「录制」列表、录制详情页与官网个人中心的「我的录制」中分享，支持指定用户分享（参会成员、通讯录、微信好友）与通过链接分享。
- 免费版、专业账号链接权限：所有人可查看、所有人需输入密码查看、所有人需申请权限查看。
- 商业版、企业版、教育版、教育加强版额外支持：同企业可查看、同企业需输入密码查看、同企业需申请权限查看。
- 同企业需申请权限查看：仅同企业成员可申请，录制创建者在「收件箱」审批；非同企业账号无权限。
- 安全设置：链接有效期、是否允许成员下载和转存、是否允许成员查看录制转写。
- 商业版及以上会议创建者可指定最多 10 名“可管理”管理员；企业开启“默认允许会议指定主持人管理云录制权限”后，指定主持人可管理该场云录制。
- 企业后台可设置云录制默认分享权限，仅对新录制生效。
- 注意事项：企业账户到期 90 天内超管可查看下载，超 90 天无法访问；云端存储有配额，80% 提醒、用满后新内容被拦截并给 30 天宽限期；回收站保存 30 天。
""",
    "tencent-help-1155-account-settings-recording.md": f"""# 原始资料：账户设置（企业版）录制设置（腾讯会议帮助中心）

- 来源 URL：{URL_SETTINGS}
- 抓取日期：2026-12-30
- 说明：以下为公开帮助文档中与录制、转写、分享相关章节的摘要。

## 录制设置章节要点

- 录制基础功能：云录制、本地录制、上传文件、新建录制可分别开启/关闭；关闭后全部企业成员无法使用对应功能。
- 自动录制：可选云录制或本地录制，仅对新会议生效，锁定后成员不可修改默认值。
- 录制存储位置：云端空间或企业存储（需混合云本地集群）；仅对新会议生效。
- 基础设置：可同时录制音频、同时开启录制转写、同时启用智能录制；仅对后续会议生效，锁定后成员不可修改。
- 视频录制模式：单流录制 / 多流录制（共享屏幕、说话人、宫格三选组合，说话人与宫格二选一，宫格最多 25 人）。
- 分享默认设置：是否允许分享云录制文件、允许任何人访问或仅同企业成员访问、链接分享默认权限、默认添加所有参会成员为指定用户、默认允许指定主持人管理云录制。
- 录制安全功能：下载和转存范围（所有人 / 创建者和企业管理员 / 仅企业管理员）；网络围栏（IP/IP 段/CIDR，限制“仅禁止下载”或“禁止查看和下载”）。
- 权限升级迁移：旧“仅登录成员可查看”按是否设置观看密码自动变为“同企业可查看”或“同企业需输入密码查看”；“仅参会成员可查看”保留，也可用指定用户-参会成员实现。
- 账户设置的文字转写、文字转写权限、语音识别优化（行业领域、自定义热词最多 100 个）、声纹识别、元宝纪要等开关。
""",
    "hf-bitext-support-seeds.md": """# 原始资料：Hugging Face 公开客服数据集（仅用于越界鲁棒性种子）

- 数据集：`bitext/Bitext-customer-support-llm-chatbot-training-dataset`
- 数据集页面：https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset
- 许可：CDLA-Sharing-1.0
- 用法：通过 Hugging Face datasets-server 的 `/rows` 接口分页采样 600 行，保存 240 行快照到 `backend/app/data/hf_bitext_support_seeds.json`。
- 用途边界：这些是电商/订单/支付等领域的真实客服话语，只用于评估“会议录制与转写支持助手面对领域外真实客服请求时是否诚实拒答并转人工”，不作为会议领域知识，不代表任何线上分布。
- 脚本：`backend/scripts/fetch_hf_support_seeds.py`
""",
}

AGENTS_MD = """# 知识库 Schema（LLM-Wiki 模式）

本目录采用 Karpathy 的 **LLM Wiki** 模式，并参考了微软开源项目
[`microsoft/llmwiki`](https://github.com/microsoft/llmwiki)（MIT）的三层结构：
**Raw Sources（人拥有、只读）→ Wiki（编译后的 Markdown 页面）→ Schema（本文件）**。
查询时不在原始长文里做切片检索，而是检索已经编译、互链、带版本与生效期的 Wiki 页面。

## 目录结构

```
backend/wiki/
├── AGENTS.md        # 本文件：页面规范、写入流程与检索约定
├── index.md         # 自动生成的页面目录（按 type 分组）
├── log.md           # 摄取 / 修订日志（追加写）
├── raw/             # 原始资料摘要（只读，带来源 URL 与抓取日期）
└── pages/<id>.md    # 编译后的知识页面，文件名即页面 id
```

## 页面格式

每页由 YAML frontmatter + 正文组成：

```yaml
---
id: same-company-access-request      # 唯一 id，与文件名一致
title: 同企业成员申请访问
type: policy                         # policy | concept | process | faq
status: active                       # active | superseded | expired | draft
version: "2026.12"                   # 内容版本
effective_from: 2026-09-30
effective_to: null                   # 为空表示持续有效
supersedes: []                       # 本页取代的旧页面 id
superseded_by: null                  # 被哪个新页面取代
tags: [录制, 权限, 申请]
aliases: [访问申请, 申请权限查看]      # 用户可能使用的问法
related: [recording-admin-assignment]
source_url: https://meeting.tencent.com/...
sources:
  - title: 如何分享云录制
    url: https://meeting.tencent.com/support/topic/2070/index.html
---
```

正文使用 `##` 二级标题分节，每个小节会成为一个 chunk（chunk 级引用会带小节标题）；
页面之间用 `[[page-id]]` 或 `[[page-id|显示文字]]` 互链，检索时可沿链接做一跳扩展。

## 写入规则

1. `raw/` 只追加，不改写；新增原始资料后运行 `uv run python -m app.retrieval.wiki lint` 检查引用。
2. 规则变化时不要直接覆盖旧结论：把旧页 `status` 改为 `superseded` 并填写 `superseded_by`，
   在新页填写 `supersedes`，两者保留各自的 `effective_from/effective_to`。
3. 有时效的临时策略到期后设为 `expired` 并填写 `effective_to`；检索默认只返回在指定日期仍然生效的页面。
4. 每个页面至少有一个 `source_url`（本演示项目统一指向公开帮助文档），并至少链接一个相关页面。
5. 修改页面后运行 `uv run python -m app.retrieval.wiki index` 刷新 `index.md`，
   再运行 `uv run python -m app.services.seed_cli` 重新入库（内容 hash 变化会自动重建 chunk）。

## 检索约定

- 只检索 `is_active` 且 `status=active`、`effective_from <= as_of <= effective_to` 的页面。
- 每个小节独立成 chunk，chunk 文本去掉 `[[...]]` 标记但保留可读文字；引用包含页面 id、标题、小节、版本、来源 URL。
- BM25（标题/别名/小节标题加权）与向量相似度混合打分；低于校准阈值的查询不引用知识库并诚实收敛。
- 支持一跳链接扩展：当强命中页面的 `related` 中有更具体的页面时，结果里保留链接关系供回答补充，但引用仍以实际命中的小节为准。

## Lint 检查项

- 重复 id / 文件名与 id 不一致
- `related` / `[[...]]` / `supersedes` / `superseded_by` 指向不存在的页面
- 缺少 source_url 或 sources
- active 页面缺少 effective_from；superseded 页面缺少 superseded_by；expired 页面缺少 effective_to
- 孤立页面（没有入链也没有出链）
"""


def write_all() -> None:
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for item in PAGES:
        front, body = item["front"], item["body"]
        dumped = yaml.safe_dump(front, allow_unicode=True, sort_keys=False).strip()
        (PAGES_DIR / f"{front['id']}.md").write_text(f"---\n{dumped}\n---\n\n{body}", encoding="utf-8")
    for name, content in RAW_SOURCES.items():
        (RAW_DIR / name).write_text(content.strip() + "\n", encoding="utf-8")
    (ROOT / "AGENTS.md").write_text(AGENTS_MD.strip() + "\n", encoding="utf-8")
    log = """# Wiki 日志

- 2026-12-30：初始化 LLM-Wiki 结构（AGENTS.md / raw / pages）。
- 2026-12-30：从 `raw/tencent-help-2070-share-recording.md` 编译分享、权限、管理员、审批相关页面。
- 2026-12-30：从 `raw/tencent-help-1155-account-settings-recording.md` 编译企业录制设置、转写、存储、迁移相关页面。
- 2026-12-30：新增已取代页面 `recording-share-permission-legacy` 与已失效页面 `trial-storage-policy-2025`，用于验证版本过滤。
- 2026-12-30：记录 Hugging Face 客服数据种子来源 `raw/hf-bitext-support-seeds.md`（仅用于评估越界拒答，不进入知识页）。
"""
    (ROOT / "log.md").write_text(log, encoding="utf-8")
    print(f"wrote {len(PAGES)} pages, {len(RAW_SOURCES)} raw sources")


if __name__ == "__main__":
    write_all()
