> **历史档案 V1–V5 · ARCHIVED**　以下原文仅供追溯，旧选题和执行计划已废止。原 Paper 01 方向由负责人否决。以 [V6 决策说明](../phase6.md) 为准。

# 工程验证记录 · 2026-12-14

仅工程结果。没有参与者、对话样本、模型质量分数、效果量或显著性结果。日期按项目工作日，机器时钟不用于推算研究时间。基线及现有验证见 [技术审计](../architecture/audit.md)。环境为 Apple Silicon，Swift 6.3.3、Xcode 26.6、Python 3.15.0。后端使用已有独立虚拟环境。本轮没有在新机器上重建全部依赖。

|执行项|本轮观察|不能推出|
|---|---|---|
|Swift Package|109 项通过，0 失败。覆盖共享状态、持久、RPC、快照、表达、练习、位置和假服务契约|桌面交互、移动 UI 或真实服务已验收|
|Python unittest|50 项通过，0 失败。窗口预算 1、表达 9、本机后端 23、公开隐私 4、模拟链路 1、快照排序 4、启动恢复 8|真实账号读取、焦点、权限、模型、发出及回执已验收|
|Mac Preview|离线预览构建、严格本地签名校验通过|带真实依赖的连接包已重测或应用已公证|
|iOS 模拟器|通用目标构建成功，覆盖 iPhone/iPad 项目配置|未运行 Mobile/Tests 和 Mobile/UITests，未做真机安装或界面操作|
|临时卡库|3 秒时默认项被领取一次，接手项仍在编辑。没有 sender|自动领取不等于人主动采用，也不等于送达|
|记忆边界|201 条虚构反馈中最老一条不在最近 200 条快照，原联系人仍能命中，其他虚构联系人未命中。撤回后不再命中，来源来信仍存在|没有实测跨账号泄漏、完整删除或真实模型使用|
|压力边界|60 个临时活跃卡，各含 12000 个合成汉字。紧凑 JSON 快照在本次运行占 2180980 字节，超过 Swift 单帧 2000000 字节|尚未打通超限响应的端到端重现，不是典型消息大小或线上故障归因|
|设计检查|四个计划各 28 个题位，3 类负对照全部被拒。默认种子输出摘要见下|仅验证编号和供给顺序，不能证明语义隔离、随机化质量或干预有效|

合成设计 SHA-256 为 `4193de51bcf9ada9f63e1804bee4c4ff6d1b425df16da5cb15ed538977e9471e`。研究脚本另计，不加进 159 项产品测试。探针锁定本次观察到的旧行为，若产品修正应更新基线与断言，而非永久要求保留缺陷。

## 从仓库根复查

需完整 Git 历史、macOS 和 Xcode。以 Backend/Runtime/src/requirements.txt 安装到独立环境并激活。勿使用真实配置或运行连接指令。下列操作只构建预览、运行隔离测试及检查，不打开预览或微信。

```sh
swift test --jobs 1
python3 -m unittest discover -s Backend/Tests -p 'test_*.py' -v
make build
codesign --verify --deep --strict 'dist/智了 Preview.app'
make mobile-build
python3 -IB research/architecture/inventory.py --check
python3 -IB research/experiments/probe.py
python3 -IB research/experiments/check_design.py
python3 scripts/check_public_tree.py
```

公开树扫描只检查已知文件、路径、格式和令牌模式。无法保证任意敏感内容都能识别。测试缓存、二进制、下载的注册元数据和原始运行输出均不入库。
