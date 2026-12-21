# V11 定向反证审查 · 2026-12-21

检索词组围绕 adaptive vs fixed fading、worked examples、equal amount / yoked scaffolding、communication training、AI social skills、independent delayed transfer、learner uncertainty 与 contextual bandit。本次定向检索，沿用 V10 已核对的近邻。核查到原文方法和结果段落的不等于通读全部引文。尚未证明原创性。

## 三个最难绕开的先例

1. Salden、Aleven、Renkl、Schwonke，[Worked Examples and Tutored Problem Solving: Redundant or Synergistic Forms of Support?](https://doi.org/10.1111/j.1756-8765.2008.01011.x)，Topics in Cognitive Science 2009。出版商原文 §2–4。几何 tutor 按自我解释表现调节解题示范，与固定渐减和普通解题比较。实验室 57 人，延迟迁移均值 .49 对 .38、.38，计划对比是动态对其余两组合并。课堂 51 人仅 20 人完成三次测量，延迟时总体检验 p=.11，文中另报对比，不能宣称稳健胜过固定组。两种渐减下示范步骤总量接近，题域虽不同，“等量附近、能适配、延迟迁移”已有先例。
2. Faber 等，[Effects of adaptive scaffolding on performance, cognitive load and engagement in game-based learning](https://doi.org/10.1186/s12909-024-05698-3)，BMC Medical Education 2024。出版商原文设计、迁移与讨论。62 名医学生配对随机重放，急救游戏训练，约 2 周和 6–12 周测不同现场病例。组间测试未显示优势；非自适应组 64.9% 场景恰好匹配。与本项目的同级动作频率口径不同。按实际匹配事后分组会破坏随机推断。
3. Zhang、Xu、Wei、Wang，[From scaffolding to transfer: The impact of AI-powered support on children's narrative skills](https://doi.org/10.1016/j.learninstruc.2026.102345)，Learning and Instruction 104，2026。出版页摘要和可见正文。中国北方 180 名儿童，复述、自主讲故事加反馈、迭代反馈三组。控制基线、年龄和互动时间后，迭代组在支架阶段有优势，撤去支持后的迁移未见显著组差。未据此推断成人或长期效果。训练与独立测量分开也已有先例。

## 与社交和技术工作的距离
- [IMBUE](https://aclanthology.org/2024.acl-long.47/)、[CARE](https://doi.org/10.1145/3772318.3791821) 已研究模拟练习与独立后测，[CPSCoach 2.0](https://doi.org/10.1007/s11257-023-09387-6) 已做交互行为薄弱环节训练。依据 [V10 近邻表](../v10/literature-review.md)，本轮未全部重新全文精读。沟通场景本身、增加中文题或换模型均不足以支持原创。
- [Lee、Siedahmed、Heffernan，LAK 2024](https://doi.org/10.1145/3636555.3636909) [作者论文](https://files.eric.ed.gov/fulltext/ED662900.pdf) 数据与方法部分显示支持推荐模拟有 330071 条记录、40711 名学生。我们没有真实随机反馈、每个动作的概率或可识别的长期奖赏。不以即时采纳率训练上下文老虎机，避免奖励照抄。BKT 的猜测、失误和学习转移参数无法从这批带显式解释的脚本稳定估计，IRT 的题难、区分度也缺独立受试作答矩阵。V11 只做可审计的衰减平均和阈值，不能称作贝叶斯后验。未来若有合规日志，应与此简单基准做跨人、跨题校准比较。

## 对选题的裁决
把“适配一定有用”换成可否定问题。在成年人的虚构多轮沟通训练中，按独立行为证据调序同配额支架，相对固定分段渐减，能否提高第 14 天新关系新事件下兼顾表达目标和双方边界的无辅助表现？

潜在机制是支架在主动保留时反而多余，误报会挤占后续必要练习。需要独立测量选择、实际错配和长期利益。现在唯一可声称的新结果是对本实现的反例和失效边界，不能据此宣称普遍理论。若无法区分选择与困难或仅靠题目难度已得到全部增益，就撤销个人诊断的贡献主张。
