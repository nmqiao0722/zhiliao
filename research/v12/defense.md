# 内部模拟评审与现场准备

## 首轮自评 17/30 · REVISE

依据[当届四项标准](https://chi2027.acm.org/authors/student-research-competition/)。官方至少三位评审。此处只有一份内部意见，无录取率含义。

|项|分|证据与扣分原因|
|---|---:|---|
|问题动机|4/5|同一句“不用啦”可对应三种需求，成年人约会中的边界具体。尚无真实需求频率与代价证据，扣 1。|
|相关工作|3/5|五篇近邻覆盖共写、练习和控制。缺少更多用户直接控制写作支架的全文比较，扣 1。对练习后迁移机制解释仍弱，扣 1。|
|方法和独特性|6/10|把授权与深度分开，可以执行和消融。静态菜单也能满足约束，扣 2。自评阈值无效度证据，扣 1。A/B/C 帮助类型不等量，扣 1。|
|结果和贡献|4/10|真实本地推理有可核对反例，控制逻辑有全流程复核。两种固定措辞与同族模型限制泛化，扣 2。未验证教练问题是否保留意图，扣 2。无自主表达或迁移成效证据，扣 2。|

**拒稿风险**　论文题名提问人的发展，结果集中在小模型选字母。要做的关键反证是去掉字母后仍能观察到目标被改变，并证明加深提示对本人意图有可检验价值。若困难仅来自标签编码，按交互原型报告，不推广到所有 AI。本人无法独立复核或承担主要研究贡献时不投稿。

## English practice talk · approximately 90 seconds

Imagine a first date. Someone offers you a ride. You type “No thanks.” Do you want a better sentence, a moment to think, or no help at all?

I started with a Chinese proverb about teaching someone to fish. My long-term question is whether AI helps people find their own words. For this prototype I narrowed it down to who gets to decide when a coach should provide those words.

Watch what happens when I mark two earlier scenes as difficult. If I ask for a hint, the coach can now add a distinction. If I choose to keep my draft, the same history produces no advice. Only I can request a complete example.

Why make that choice explicit? In a synthetic test, changing the labels used to encode the same options changed all 36 decisions of one small model. In another case a coaching question reversed the writer's wish to go home alone.

These are technical failures, not findings about people. My next test would keep the menu identical and ask whether adaptive questions help writers handle a new conversation later, without AI.

## Questions to rehearse

- **Is this just a menu?** A static menu protects choice too. The only additional claim here is that history can change the depth of a requested hint without escalating to authorship.
- **Did the larger model fail every request?** No. Every decoded action changed under relabeling. Four of the new decisions matched. All 36 matched under the alternative wording.
- **Why not use a stronger model?** We should. Test action names, rules and a different family on locked requests. This result concerns two configurations.
- **Is a prompt always safer?** No. A question about how to avoid going home alone reversed the goal. We need independent checks of what the prompt presupposes.
- **Did users improve?** We have no human data. A future delayed, unaided, new-scenario assessment would address a different question.
- **What did you personally do?** I defined the communication problem, chose the title and specified the conditions. AI tools assisted substantially with implementation, analysis and drafting. Only add contributions you completed and can demonstrate.

## 本人必须能脱稿完成

1. 画出同一首稿对应不同授权的路径，解释先写后看的假设、提示诱导和控制负担。
2. 用纸笔把 DCBA 解码为动作。解释 36 次翻转为何不等于 36 次错误，为什么不存在无请求金标签。
3. 从结果文件定位第 0、5 号案例，复算命中和翻转。说明重复题、探索性分析、标签偏差、选择性注意及小模型限制。
4. 区分主观困难、表达偏好、能力、反应质量与延迟迁移。说明为何固定菜单是强基线，为什么实际阅读量不等于提供量。
5. 不看脚本走通 C 的扩展和排除、自主保留、N 独立测试。说清哪些是预写、哪些是真模型、哪些是人尚未提供的证据。
6. 说明如何尊重不披露和拒绝，不以说服或恋爱成功率评分。说明作者责任、AI 披露和未来研究需独立审批。
