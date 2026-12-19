# 全球高管背调 · Executive Due Diligence

用于商业合作、投资尽调和公开发言核查的中文 Agent Skill。输入姓名、公司、职务和待核问题，输出可复查的事件记录、原文出处、反证与检索缺口。

[技能入口](SKILL.md) · [涉华言论溯源](references/statements.md) · [交叉验证](references/verification.md) · [报告模板](assets/report.md)

## 快速使用

在支持 SKILL.md 的客户端中，按客户端的安装方式导入整个目录。保留 references、assets、agents 和 scripts 的相对位置。已安装时可直接使用以下提示。

**核验单条发言**

> 用 $executive-due-diligence 核查这篇报道中的涉华引语是否准确。找到原语言材料，给出短引、译文、完整问题的背景与时间码，指出哪些报道共用同一来源。若未找到原件，请说明证据缺口。

**商业合作初筛**

> 用 $executive-due-diligence 调查 [公司] 的 [姓名、职务]，用于 [项目及地区] 的商业合作。重点核查任职和签约权限、关联交易、公开监管记录、涉华公开发言与实际业务影响。先给一页摘要，再附证据表。

## 资料与核验

| 环节 | 参考文件 |
|---|---|
| 确认同名身份、用途和信息边界 | [范围与身份](references/scope.md) |
| 选取调查维度 | [十项调查](references/investigation.md) |
| 按市场找原始披露 | [中国及中文信源](references/china-sources.md)、[海外信源](references/global-sources.md) |
| 从译文、二剪追到原始载体 | [多语言检索](references/discovery.md)、[原文核对](references/statements.md) |
| 归并同源转载，记录相反证据 | [验证规则](references/verification.md)、[台账示例](references/ledger.md) |

## 离线检查证据台账

依照[虚构示例](references/ledger.md)准备 JSON，使用 Python 3.10 或更高版本即可运行，无需安装第三方包。

```bash
python3 scripts/audit.py /path/to/ledger.json
# 也可通过标准输入读取
python3 scripts/audit.py - < /path/to/ledger.json
```

返回码 0 表示结构检查通过，1 表示台账存在错误，2 表示文件或 JSON 读取失败。检查覆盖来源引用、上游分组、反证、身份匹配和引语定位。上游关系和事实真伪仍需人工复核。

公开资料检索依赖客户端的联网及媒体读取能力。登录、付费或访问受限的来源应在报告中列明。仅处理合法、必要且与用途相关的信息。请将真实人物材料和调查结果保存在有适当访问控制的位置，避免提交到本仓库。
