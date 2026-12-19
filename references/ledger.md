# 证据清单（JSON 格式）

当背调涉及多项重大事实或存在争议时，按对象准备一份 JSON 证据清单，用于与报告中的编号对齐并供离线检查。在可执行环境用 Python 3 运行 `python3 scripts/audit.py /绝对路径/evidence.json`，也可传 `-` 从标准输入读取，避免在本地持久保存个人信息。无法运行脚本时按相同规则逐项手动复核。修正所有错误后再生成最终摘要，检查警告是否已在报告中说明，严禁为通过校验虚构材料。

以下为完整虚构示例，统一使用 `P`（人物）、`E`（事件）、`C`（主张）、`S`（来源）、`G`（上游来源组）编号。`S1` 与 `S2` 同源于同一场论坛实录，`C1` 核对原话，`C2` 证伪流传的错误解读。

```json
{
  "cutoff_date": "2025-05-15",
  "subject": {
    "id": "P1",
    "name": "Alex Chen",
    "anchors": [
      "Example Holdings Ltd. CEO (2021-2025)",
      "虚构交易所 2024 年报董事名录"
    ]
  },
  "coverage": [
    {
      "dimension": "4 涉华公开言论与事件",
      "scope": "2021-2025 中英文公开访谈、主办方实录与主流报道",
      "status": "已查有记录"
    },
    {
      "dimension": "3 司法、监管、制裁与商业诚信",
      "scope": "裁判文书网（遇验证码受限，已改查交易所诉讼披露）",
      "status": "受限",
      "note": "官网验证码拦截，已改查公告附件"
    }
  ],
  "sources": [
    {
      "id": "S1",
      "publisher": "虚构论坛主办方",
      "artifact": "附件1",
      "locator": "问答第4段",
      "event_date": "2025-05-10",
      "published": "2025-05-11",
      "accessed": "2025-05-15",
      "origin": "G1",
      "kind": "original"
    },
    {
      "id": "S2",
      "publisher": "虚构报纸",
      "artifact": "附件2",
      "locator": "第3段，译自论坛实录",
      "published": "2025-05-12",
      "accessed": "2025-05-15",
      "upstream": "S1",
      "origin": "G1",
      "kind": "report"
    }
  ],
  "claims": [
    {
      "id": "C1",
      "event_id": "E1",
      "subject_id": "P1",
      "text": "发言人明确反对全面禁令",
      "status": "verified",
      "identity": "confirmed",
      "support": ["S1", "S2"],
      "countercheck": "仅查两份附件，未提供后续声明",
      "quote": "I do not support a blanket ban.",
      "quote_source": "S1",
      "language": "en",
      "translation": "我不支持全面禁令。",
      "context_note": "回应是否主张全面禁止供应的提问",
      "mode": "transcript"
    },
    {
      "id": "C2",
      "event_id": "E1",
      "subject_id": "P1",
      "text": "这段话表达了对全面禁令的支持",
      "status": "excluded",
      "identity": "confirmed",
      "against": ["S1"],
      "countercheck": "复核完整否定句",
      "resolution": "原句有明确否定词",
      "quote": "I do not support a blanket ban.",
      "quote_source": "S1",
      "language": "en",
      "translation": "我不支持全面禁令。",
      "context_note": "原件直接证伪流传解读",
      "mode": "transcript"
    }
  ]
}
```

## 字段与校验规则

- **顶层与主体（建议填写，向后兼容）**：`cutoff_date` 为核查截止日期（`YYYY-MM-DD`）。单人用 `subject` 对象，多人用 `subjects` 数组，必填 `id`（推荐 `P1`）、`name`、`anchors`（职业锚点列表）。只要清单中存在已归属本人的有效主张（`confirmed` 且状态为 `verified`/`corroborated`/`disputed`），对应人物必须至少有 **2 条** 锚点。
- **覆盖范围（建议填写，向后兼容）**：`coverage` 数组记录每个维度的 `dimension`、`scope` 与 `status`（支持中英文：`已查有记录`/`found`、`范围内未检出`/`not_found`、`部分可查`/`partial`、`受限`/`restricted`、`未查`/`not_checked`、`不适用`/`not_applicable`）。标记为受限或未查时，在 `note` 中写明原因。
- **来源（`sources`）**：每条必填 `id`（推荐 `S1`）、`publisher`、`locator`、`accessed`（`YYYY-MM-DD`）、`origin`（推荐 `G1`；不明填 `unknown`）、`kind`（`original` 直接原件 / `report` 可归源报道 / `lead` 未核线索），另填 `url` 或离线 `artifact` 编号。可选 `title`、`published`、`event_date`、`upstream`、`version`。
  - `published` 和 `event_date` 不得晚于 `accessed`。
  - 若 `upstream` 指向清单内另一条来源 ID（如 `S1`），两者必须共享相同的 `origin` 分组，且禁止自引用或循环引用。
  - 同一 URL（剥离常见追踪参数后）不得被拆到不同的 `origin` 分组。
- **主张（`claims`）**：必填 `id`（推荐 `C1`）、`text`、`identity`（`confirmed` / `unresolved` / `mismatch`）、`status`（`verified` / `corroborated` / `disputed` / `insufficient` / `excluded`）、`countercheck`，可选 `event_id`（`E1`）与 `subject_id`（`P1`）。
  - 用 `support`、`against`、`context` 分配来源 ID，同一来源不得在同一主张中重复或冲突出现。
  - `excluded` 通常需要可归源的直接原件反证；当 `identity == "mismatch"`（排除同名人士）且拿不到非目标人物的一手原件时，允许由至少两组独立可靠报道（`counter_groups >= 2`）交叉证伪，脚本会提示有条件时补充官方记录。
  - 涉及直接引语时填写 `quote`、`quote_source`、`language`、`context_note`、`mode`（`audio` / `video` / `transcript` / `text` / `subtitles`）。原文为非中文时必填 `translation`，原文为中文时可省略；`audio` 与 `video` 必填 `time_range`；`quote_source` 必须指向已确认身份的直接原件（支持原件，或在 `excluded` 证伪时指向反证原件）。错误流传句只写在 `text`，不得放进 `quote`。
- **返回码**：`0` 表示结构检查通过，`1` 表示存在结构错误，`2` 表示文件或 JSON 读取失败。`eligible_groups` 与 `counter_groups` 仅按标注的 `origin` 去重统计，来源独立性与事实真伪仍需人工复核。
