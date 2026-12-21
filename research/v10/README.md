# 智了 V10.0 科研深化与核心机制验证报告
2026-12-21 · Paper 01 待审 · 仅虚构任务与算法回放

**REVISE。** 人在训练中看到合适示范后可能写得更好。是否学会了，要看他在没有示范、新对象又补充了关键信息时，能否兼顾自己的立场和对方的边界。现有研究支持某些具体行为可以练习，尚不足以把这种收益推到智了、长期能力或真实恋爱关系上。

**唯一推荐问题**　在各级帮助次数相同的条件下，依据连续独立首稿表现调整帮助出现的顺序，相比固定分段渐减，能否提高成年人在训练结束 14 天后、面对新关系与新事件时无辅助回应的边界与目标协调得分？

最紧迫的反证来自 [Faber 等](https://doi.org/10.1186/s12909-024-05698-3) 的配对实验与本次独立回放。对照碰巧获得合适帮助会削弱对比。常规模拟中只改变了 13.9% 的决策，稀疏时只有 2.5%。这两项数字只反映调序频率。现有算法没有理由直接进入招募。

## 阅读顺序
1. [历史审查](research-review.md) · [理论框架](theoretical-framework.md) · [文献证据](literature-review.md) · [原创性矩阵](originality-matrix.md)
2. [机制与问题](research-questions.md) · [因果比较](causal-design.md) · [评分](measurement.md) · [流程](experiment-protocol.md)
3. [实测与失败](results/technical.md) · [回放表](results/summary.md) · [统计](statistical-plan.md) · [功效表](results/power.md)
4. [预算](budget.md) · [伦理](ethics.md) · [路线图](roadmap.md) · [反方审稿](reviewer-report.md) · [英文计划](paper.md) · [两页简介](advisor-brief.md)

## 本地复现
保留整个 v10 目录，直接用浏览器打开 [prototype/index.html](prototype/index.html)。不需要服务器、账号、网络或 API。只输入虚构内容。选 D，两道基线和第一道训练的首稿都标 0，续轮任意写虚构回应。首个训练机会将取 L1，固定 C 同一处为 L4。切换会清空。用“质疑”排除上一笔，查看面板中 dx 为 null 的暂缓记录。独立测试隐藏编码与示例。导出的 JSON 只含题号、条件、操作和模拟证据，不含正文。删除导出文件需在下载目录手动处理。

在本目录使用 Node 24、Python 3.10+ 标准库。仅最后一行需要 macOS 与 Swift。
```sh
node tests/check.js
python3 tests/verify.py
node simulation/run.js
python3 simulation/power.py
(cd prototype && swift ../tests/WebCheck.swift)
```
历史清单仅在含历史提交的仓库内运行 python3 tests/archive.py。需要在线更新引文时才用 python3 tests/trace.py --live > /tmp/links-new.tsv。不要覆盖历史快照。

遵守研究目录的数据排除规则，CSV、TSV 只在本地交付包中提供。线上保留汇总表和复现脚本，OpenAlex 在线记录会变化。版本历史见 [research 提交记录](https://github.com/nmqiao0722/zhiliao/commits/research/research/v10)。[导师简介打印版](brief.html) 可直接本地查看。
