# 证据台账

多项重大事实或存在争议时，为每位对象单独准备一份 JSON。在可执行环境用 Python 3 运行技能目录的 `python3 scripts/audit.py /绝对路径/ledger.json`，也可传 `-` 从标准输入读取，避免持久保存个人信息。技能包无法直接运行脚本时手动逐项核对相同规则。无需联网或安装依赖。修正错误后再生成摘要，检查警告是否已说明。不得为通过校验虚构材料。

以下为完整的虚构输入。A、B 都来自同一场主办方录音。C1 核对原句，C2 核对流传的错误解读。

```json
{
  "sources": [
    {"id":"A","publisher":"虚构论坛","artifact":"附件1","locator":"问答第4段","accessed":"2025-05-15","origin":"G1","kind":"original"},
    {"id":"B","publisher":"虚构报纸","artifact":"附件2","locator":"第3段，译自论坛","accessed":"2025-05-15","origin":"G1","kind":"report"}
  ],
  "claims": [
    {"id":"C1","text":"发言人明确反对全面禁令","status":"verified","identity":"confirmed","support":["A","B"],"countercheck":"仅查两份附件，未提供后续声明","quote":"I do not support a blanket ban.","quote_source":"A","language":"en","translation":"我不支持全面禁令。","context_note":"回应是否主张全面禁止供应的提问","mode":"transcript"},
    {"id":"C2","text":"这段话表达了对全面禁令的支持","status":"excluded","identity":"confirmed","against":["A"],"countercheck":"复核完整否定句","resolution":"原句有明确否定词"}
  ]
}
```

- 每条来源填 id、publisher、locator、accessed（YYYY-MM-DD）、origin、kind，另填 url 或离线 artifact 编号。可加 title、published、event_date、upstream、version 等。真实网页引用使用实际访问的永久链接，避免传入带凭证的 URL。original 仅指对本项事实的直接记录，report 是可归源的报道，lead 是未核线索。相同材料对不同主张的证明性质不同时拆片段另编号，保留上游分组。
- origin 由调查者追溯确定，转载使用同组，无法确认用 unknown。若一篇稿有不同独立采集片段，保守合并计数，注明需人工核查。脚本只检查已标注的组与简单 URL 重复，不自动认定独立性、链接真伪和证据真实性。
- 每项主张填 id、text、identity（confirmed、unresolved、mismatch）、status（verified 已核实、corroborated 多源支持、disputed 存在争议、insufficient 证据不足、excluded 已排除）、countercheck（实际反查及缺口）。用 support、against、context 数组分配证据，有反证仍下结论时填 resolution。仅线索或无来源的查询记覆盖表。个人直接引语另填示例所列字段，mode 选 audio、transcript、text 或 subtitles，audio 时加 time_range，字幕仅证明字幕内容。错误流传句只写在待核主张，不放入 quote。
- 返回码 0 为结构检查通过，1 为台账错误，2 为文件或 JSON 错误。eligible_groups 与 counter_groups 分别是按给定分组去重后的候选支持与反证组数，只有人工判断确属独立且足以支持同一主张时才可用“独立佐证”。结构通过不代替编辑复核。
