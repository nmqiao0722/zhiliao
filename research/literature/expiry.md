> **历史档案 V1–V5 · ARCHIVED**　以下原文仅供追溯，旧选题和执行计划已废止。原 Paper 01 方向由负责人否决。以 [V6 决策说明](../phase6.md) 为准。

# Paper 01 A 专项反证检索 · 2026-12-14

结合[第二阶段矩阵](p01.md)，追加检索 stale/obsolete suggestions、incoming messages while typing、smart reply、changing intent、context updates、asynchronous editing、mixed initiative、suggestion timing 和 interruption cost。检索出版页面、作者稿、arXiv 和交互原型，剔除泛产品博客。以下为定向查重，前三项按预印本摘要，非系统综述或专利自由实施意见。未把新增线索冒算为上一轮全文精读。

|相近工作与入口|直接重合及对 A 的影响|
|---|---|
|Zhang、Cao、Chen、Sun，2026，[When Users Change Their Minds](https://arxiv.org/abs/2609.32520)|IntentFlux 已控制执行前的意图变化，StateForge 维护当前有效需求。即使提供正确最终状态，表现仍未完全恢复。不得把识别撤回、维护依赖或人工上界本身当贡献。|
|Guo 等，2026，[When Context Changes](https://arxiv.org/abs/2609.38866)|CICM 已处理旧值残留，内部可恢复新信息不等于最终使用。区分系统判断错、界面呈现错和人仍使用旧内容。|
|Tack、Laban、Neville，2026，[LLMs Get Lost in Evolving User Intent](https://arxiv.org/abs/2607.20734)|已有渐进披露、改写和目标重定向的动态任务转换。新题库只是工程材料。|
|Mozannar 等，[When to Show a Suggestion?](https://www.erichorvitz.com/copilot_display_AAAI.pdf)|编程辅助中 CDHF 已将检查成本纳入选择性展示，并做 535 人数据的回顾评估。单纯少显示建议不够。A 关注展示后已在编辑的消息。|
|[Need Help?](https://arxiv.org/abs/2410.04596) 与 [主动写作伙伴](https://arxiv.org/abs/2609.01588)|主动提示与触发配置已有先例，不能把用户可控提醒包装成创新。|
|[Upwelling](https://www.inkandswitch.com/upwelling/)，工程参照|草稿、并行修改与版本合并已存在。保留手写文本只是基本要求，A2 必须成为强对照。|
|[SpeakSoftly](https://arxiv.org/abs/2604.05382)|亲密关系中的即时拦截与重写引导已有。换到情侣聊天或桌宠没有独立贡献。|

**保留的可否证问题**　建议被看见之后，用户已投入的编辑工作量是否改变选择性收起相对版本提醒的收益？将尚未采用、已复制但未改与已经改写分开；区分仍在面板中的错误采用和已经进入草稿的残留。若后者占主导，仅撤面板可能无效。

下一轮先随机操纵已有编辑投入，避免按自然投入事后分组。四臂确认性对比优先 A3 对 A2，在真实变化题测旧对象残留率，同时检查维持题有效改稿保留、重读耗时和控制感。A1 揭示刷新代价，A0 估计无提醒风险。预设质量非劣界，控制更新时间与信息量。A3 目前还多给了理由，应加仅折叠与仅理由消融。再加入误报漏报。若 A2 等效且负担更小，放弃复杂机制。未发现完全同构的比较不代表无人做过。尚需全文数据库引文追踪、伦理批准与知情同意。
