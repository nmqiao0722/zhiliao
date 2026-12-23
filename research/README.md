[V13 当前研究与原型](v13/README.md) · PIVOT 受限排序，保留独立表达研究。

以下为此前记录。

[V12 研究入口](v12/README.md) · 当前仅准备 CHI 2027 SRC 本科组。REVISE，未投稿。

以下为历史记录，原有停止点和旧路线不再作为当前指令。

[V10 科研审查与离线演示](v10/README.md) · REVISE，尚无真人证据。

以下保留历史记录。

当前入口为 [V9.0 测量与实验准备](v9/README.md)，仅完成合成工程核查，尚未批准真人研究。

# 智了研究导航 · 2026-12-18

**M1 优先验证 · 等待负责人审查** · [V8.0 报告](phase8.md) · [打开方式](experiments/m1/README.md) · [V7.0 理论与三项机制评审](phase7.md) · [文献计划](literature/README.md) · [路线图](ROADMAP.md) · [决策记录](RESEARCH_LOG.md)

长期使命是帮助成年人理解彼此、表达意愿并尊重界限。负责人原则批准方向 A，允许探索方向 B 的训练机制，方向 C 单独储备。[V6 选题比较](phase6.md) 仅供追溯，未批准其中的实验。本轮仅完成合成原型。M2 备选，M3 只作评价。未立项，未批准真人研究。

## 终止决定

负责人否决旧 Paper 01。决定为 `REJECTED_BY_PROJECT_OWNER`，状态为 `ARCHIVED`。范围包括 AI Suggestion Expiration、Outdated AI Suggestions、Beyond Withdrawal、Post-adoption Intervention、Suggestion Retraction、Draft-aware Expiry Correction，以及同义的建议时效、失效检测、撤回与草稿错误残留。终止后续模型、题库与客户端开发。原有研究结果照录，所有旧计划停止执行。否决是研究取舍，不改变证据。

历史索引 · [原始 V1–V5 快照](https://github.com/nmqiao0722/zhiliao/tree/ff81d3608ebc764dffcbe11e934d6f782a29709d/research) · V1 见下文 · [V2](phase2.md) · [V3 材料](experiments/p01a/README.md) · [V4](experiments/p01b/README.md) · [V5](phase5.md)。

---

> **历史档案 V1–V5 · ARCHIVED**　以下原文仅供追溯，旧选题和执行计划已废止。原 Paper 01 方向由负责人否决。以 [V6 决策说明](phase6.md) 为准。

# 智了 Zhiliao ｜ 第一阶段研究报告

2026-12-14 · 研究策略 V1.0 · [产品基线 v0.10](https://github.com/nmqiao0722/zhiliao/tree/fe303033a12234b532df9f3c8b82728994173d4f) · 本目录只含研究文档、静态索引和隔离检查

**推荐先检验一个行为问题**　练习时逐步撤掉完整代写，能否让人在两周后不借助 AI，也能根据对方改变了的需求调整回应？最有区分力的反例是，学会不说教的人，在对方明确求助时是否反而回避了问题。

本轮形成的是可被否定的候选方向。只有工程证据，没有人群结果或原创性证明。研究仍面向成年人在初识、约会和亲密关系中的自愿交流。目标是帮助用户清楚表达、理解对方和保留边界。双方自主与隐私优先，不以促成关系、性行为或操纵意愿为指标。

## 1　技术结论

对照本地与 GitHub 的 Git 树，读取全部 249 个跟踪文件，沿 SwiftUI/AppKit、移动端、Swift 状态模型、RPC、Python 生成与发送、存储和测试做重点人工走查。已执行 109 项 Swift、50 项 Python 回归、Mac 离线构建与签名校验、移动模拟器通用构建。未访问私人数据、启动微信收发、调用真实模型或招募人员。

**当前水平是有较完整交互和测试基础的开发预览。** 可复用稿件编辑、状态版本、练习入口、反馈范围和模拟依赖。没有验证稳定线上连接或独立移动托管。缺少分组、固定刺激、无辅助测验、研究同意、行为事件和可审计删除，尚不能用产品日志支持因果结论。

|必须处理的发现|解释及后果|
|---|---|
|演示用关键词和两套预设候选，本机卡只有一个生成方案，可以分条|不能把两种运行模式直接当对照组，分条不等于多种辅助策略|
|复练会带入原消息和旧答，轮练按上次启动排序|无法区分记答案、选择偏差和真正迁移。测验时切断旧稿、记忆和提示|
|3 秒到时可自动领取，主动接手的卡仍在编辑|自动领取不能代表认可。研究目标必须排除真实发送实现，主动确认仅提交研究答卷|
|第 201 条边界下，界面外的旧反馈仍可能用于生成。删除反馈保留来源|记忆需逐源核对，管理可见性、检索许可和删除是三个检查|
|超长合成快照达 2180980 字节，超过 Swift 的 2000000 字节限制|需要产品端分页验证。这里仅有载荷边界证据，不能据此归因历史线上故障|

详见 [逐模块成熟度和科研可行性表](architecture/audit.md)、[逐文件索引](architecture/inventory.md) 与 [测试结果和命令](results/README.md)。

## 2　研究竞争与取舍

19 篇记录包括 18 篇正式出版工作和 1 篇预印本。每篇记录作者、年、载体、标识、来源、方法、设计、发现、局限和对项目的意义。部分为摘要级证据。首轮未完成系统综述。

- [Fan 等，CHI 2026](https://doi.org/10.1145/3772318.3790762) 已直接比较恋爱消息的重度代写与轻度润色、披露及读者归因。[Draxler 等，TOCHI](https://doi.org/10.1145/3637875) 已区分署名与心理所有感。**仅让消息更像本人不足以证明主导权提高。**
- [IMBUE，ACL 2024](https://aclanthology.org/2024.acl-long.47/) 已将模拟、即时反馈与困难情境结合。[Kumar 等，预印本](https://arxiv.org/abs/2603.15245) 涉及个性化共情训练。单次练习进步和使用意愿不足以支撑新主张。
- [CIMemories，ICLR 2026](https://proceedings.iclr.cc/paper_files/paper/2026/hash/9a2bcfaf383638e166162a25b6dff125-Abstract-Conference.html) 和 [OP-Bench，EMNLP 2026](https://aclanthology.org/2026.emnlp-main.1168/) 已覆盖语境泄漏与过度个性化。可优先核验用户可见的许可与实际调用是否一致。

优先级依次为 **独立能力迁移**、作为实验操作的**辅助时机与剂量**、作为结果与安全约束的**自主性和真实性**。**可撤回的个性化记忆**先做独立合成评测，避免四个方向同时变化。接收者长期信任需要独立的关系研究，不能用评分者对一条消息的偏好代替。

[检索范围和证据等级](literature/README.md) · [逐篇阅读卡](literature/reading_notes/README.md) · [BibTeX](literature/bibliography.bib) · [竞争矩阵与否决条件](literature/related_work_matrix.md)

## 3　怎样检验

以先后次序互为反向、帮助总量相同的两套训练作为主比较。另设纯练习与全程整稿基线，用于分离练习收益和工具依赖。按人分组。基线、即时新题、延迟新题均不展示 AI。题族和角色跨阶段隔离。主要终点是 14 天后在需求发生变化的新题上，独立回应能否匹配最新意图。分开统计过度建议和忽视明确求助，盲评者看不到条件。固定撤除不能直接证明自适应策略有效，因此另列后续配对试验。

若只在练过的题上改善，不能声称迁移。若差异仅相对全程代写存在，不能归因于撤除顺序。若评分缺乏可靠性、最新研究完全覆盖问题或参与者授权条件无法满足，应停下修改设计。

[四项假设](hypotheses/README.md) · [基线与消融](baselines/README.md) · [评分与分析](evaluation/README.md) · [研究隔离设计](experiments/README.md) · [伦理与撤回](ethics/README.md)

## 4　下一步与项目管理

先精读最接近的四篇工作，补查意图匹配和延迟迁移，再做反例题、评分手册与严格离线原型。首月只做合成任务。90 天节点以能否开展获批先导工作为判断，一年节点以能否支撑正式稿为判断。CHI 2028 暂定，未确认官方截止日期，不以 Workshop 或 Demo 替代正式目标。

研究从原仓库 main 的已核对提交分出 research。本轮没有修改稳定产品，也没有为尚无产品改动的 develop 建空分支。产品后续可从稳定基线单独开发。研究变更只提交 research/，不会自动进入产品。研究分支公开，数据须在仓库外按审批要求存放。

[阶段计划与投稿核查](ROADMAP.md) · [决策记录](RESEARCH_LOG.md) · [论文证据目录](paper/README.md) · [合成卡库检查](experiments/probe.py) · [实验设计检查](experiments/check_design.py) · [逐文件核对工具](architecture/inventory.py)

## 第二轮更新

[四篇核心研究的方法复核与证据限制](literature/deep-read.md) · [优先候选方案 2](hypotheses/update-v2.md)。暂缓原 F/R 主比较，先检验反馈能否训练需求更新。

[第二阶段 V2.0 总报告与最新优先级](phase2.md)

[第三阶段 · Paper 01 A 离线实验室及隔离验收](experiments/p01a/README.md) · [专项查重](literature/expiry.md)

[Paper 01 第五阶段 · 旧建议进入草稿后的纠错](phase5.md) · [离线原型与复现](experiments/p01c/README.md)
