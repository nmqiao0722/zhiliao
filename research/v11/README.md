# 智了 V11 · 独立沟通训练实验室

**REVISE，暂不进入真人预实验。** 本地合成研究工具。无账号、无微信、无外部模型调用，不输入真实聊天。禁止用于画像或自动决策。

[技术验证报告](report.md) · [反证审查](originality.md) · [中文题库](stories.txt) · [材料检查](results/audit.md) · [0.5B](results/benchmark.md) · [1.5B](results/benchmark-15.md) · [等量回放](results/stress.md)

## 三分钟现场演示
在已配置的 Mac 上双击 Demo.command。保持终端开启，浏览器打开本机 18761 端口。仅开一页，服务器单会话。关闭用终端 Control-C。页面刷新会继续当前进度。
1. 选固定组，点清空并开始。前两题是独立基线，先填虚构首答，再看补充，然后续答。可用“填入虚构示例”检查流程，该按钮不提供情境答案。
2. 第三题起观察证据与推荐卡。对误判点更正记录，选择保留或不看时不展示支架。可在页面自行重写，不回传重写文本。控制台查看提议与实际展示的区别。
3. 选动态组重新开始，用相同回应检查两组是否真的不同。控制台切到 flat 和 difficulty，观察固定配额下难度变化带来的差别。第 15 题起不再调用模型，2 题即时、8 题模拟延迟，未实现真实计时回访。固定与动态完整演练均可用下方 WebKit 命令自动走通。
4. 导出仅含合成标记、题号、代码、意愿、等级及线索所在轮次，默认不保存正文。重置后清空内存记录，已下载文件需自行删除。不要把真实身份、隐私或密码填入任何输入框。

## 离线复现
本机模型与依赖放在用户缓存，不进 Git。换机需 macOS arm64、Python 3.12、编译工具、Node 及 Swift，先执行 sh setup.sh（联网下载公开依赖和模型，无付费接口，首次安装需时间）。本机已经安装，无需重下。两模型来自 Qwen2.5 Instruct GGUF Q4_K_M，向量模型来自 Xenova/bge-small-zh-v1.5。修订号与校验值见安装脚本。仅在本目录执行。
```sh
. "$HOME/.cache/zhiliao-v11/env/bin/activate"
python app.py --open
# Control-C 停止，LARGE=1 python app.py --open 可选较大模型
python bank.py > /tmp/zhiliao-synthetic-bank.json
python audit.py
python model.py && python evaluate.py && python reliability.py
LARGE=1 python model.py && LARGE=1 python evaluate.py && LARGE=1 python reliability.py
python stress.py && python check.py
sh smoke.sh
# 仅完整 Git 仓库中，依赖只读的 V10 源码
node trace.cjs
```
模型运行可能数分钟。不同推理后端在临界值附近可能有浮点差异。首次安装脚本基于当前环境整理，未在另一台干净 Mac 上复装。无依赖时可用系统 Python 3.10+ 复算回放和从现有预测计算指标。
