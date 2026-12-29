from dataclasses import dataclass


SOURCE_VERSION = "public-rules-2026-12-30"


@dataclass(frozen=True)
class RuleDocument:
    id: str
    title: str
    source_url: str
    body: str


PUBLIC_RULE_SUMMARIES = (
    RuleDocument(
        id="recording-sharing-options",
        title="云录制分享范围",
        source_url="https://meeting.tencent.com/support/topic/2070/index.html",
        body=(
            "云录制可按指定用户或链接等方式分享。企业场景还可能配置为同企业成员申请权限查看。"
            "客服应先核实当前文件的分享范围，再说明申请人可以采取的步骤。"
        ),
    ),
    RuleDocument(
        id="same-company-access-request",
        title="同企业成员申请访问",
        source_url="https://meeting.tencent.com/support/topic/2070/index.html",
        body=(
            "只有当前分享设置支持同企业申请权限时，企业内成员才走访问申请流程。"
            "外部账号不应被系统自动加入该申请范围。"
        ),
    ),
    RuleDocument(
        id="recording-owner-management",
        title="录制文件管理角色",
        source_url="https://meeting.tencent.com/support/topic/1843/index.html",
        body=(
            "会议创建者可以管理云录制分享设置。访问者能执行的操作范围更小，不能默认修改文件分享权限。"
        ),
    ),
    RuleDocument(
        id="designated-host-management",
        title="指定主持人管理云录制",
        source_url="https://meeting.tencent.com/support/topic/1155/",
        body=(
            "企业设置允许指定主持人管理云录制时，该场会议被指定的主持人可拥有相应录制管理能力。"
            "审批资格应结合企业设置和该场会议的主持人关系判断。"
        ),
    ),
    RuleDocument(
        id="transcript-availability",
        title="转写内容可用条件",
        source_url="https://meeting.tencent.com/support/topic/1865/index.html",
        body=(
            "是否生成和展示转写内容受录制转写配置及会议录制情况影响。没有转写内容时，"
            "客服应先核实功能设置和录制状态，不应承诺可以补出不存在的逐字稿。"
        ),
    ),
    RuleDocument(
        id="enterprise-recording-settings",
        title="企业录制设置约束",
        source_url="https://meeting.tencent.com/support/topic/1155/",
        body=(
            "企业可以统一配置录制相关能力；部分设置锁定后，普通成员不能通过个人设置绕过企业策略。"
            "遇到配置限制时应转交有相应管理权限的角色。"
        ),
    ),
    RuleDocument(
        id="cloud-storage-capacity",
        title="云端存储空间状态",
        source_url="https://meeting.tencent.com/support/topic/1843/index.html",
        body=(
            "企业云端存储达到容量限制会影响新生成的录制等沉淀内容。排查时要查看资源状态和容量信息，"
            "不能将新内容生成受阻误判为既有录制分享权限不足。"
        ),
    ),
)

