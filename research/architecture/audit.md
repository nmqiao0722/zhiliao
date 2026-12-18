> **历史档案 V1–V5 · ARCHIVED**　以下原文仅供追溯，旧选题和执行计划已废止。原 Paper 01 方向由负责人否决。以 [V6 决策说明](../phase6.md) 为准。

# v0.10 产品与实验可行性审计

2026-12-14 · [固定提交](https://github.com/nmqiao0722/zhiliao/tree/fe303033a12234b532df9f3c8b82728994173d4f) · [249 个文件及摘要](inventory.md) · [验证方法](../results/README.md)

## 审计边界

本地 v0.10 的 HEAD 为 `8b394cf476466b369c9a1adbb9ec49522c742fc0`。GitHub main 为 `fe303033a12234b532df9f3c8b82728994173d4f`。两者提交历史不同，拉取后比较零文件差异，树都是 `79c1616f497b371cb78457dd45d60f14df01cf91`。以远端提交为研究基线。逐对象读取与静态索引覆盖 106 个 Python、51 个 Swift、38 个 Markdown、29 个其他文本、25 个资源。人工复核重点是调用关系、权限边界、状态转移和断言，未逐行审计所有第三方实现。仅看最新同步源码，不读取旧安装包里的个人文件、运行库或用户数据。

README、CHANGELOG 和 docs/getting-started、development、mobile、verification 交叉定位版本与测试范围。docs/product-research-2026-12 是产品反馈，不能当学术效果证据。docs/showcase 和截图只作演示记录。docs/expression-library 对“撤回”的解释必须结合数据库语义。SECURITY、第三方声明、CI 与构建脚本分别检查。历史手测不计入本轮结果。

## 三条路径不能互相代证

1. **演示**　Mac 的 Desktop/Main、MainWorkspaceView、DesktopViews 和移动端 MobileRootView、MobileReviewViews 复用 AppModel、CicadaModel、ReplyWorkspace。演示调用 `demoCandidates`，按关键词生成两套固定候选，允许同主题认可表达替换首选。点模拟提交写进演示状态，不能测试线上模型。
2. **本机**　LocalWeChatClient 启动 stdio 子进程 → zhiliao_local.LocalService.request → 工作进程 run_worker → start_draft → V31Engine。ReviewedPoller 截住应答决策，CardStore 生成卡，动作被领取后回到原轮询器，再经新鲜度检查、分段与回执。UI 决策、工作进程领取、已尝试、已核对是不同事件。
3. **远程**　CloudClient 实现 HTTPS 客户端，检查服务模式、令牌格式、HTTP 状态、跳转和响应。仓库未见可部署的配套常驻服务端。移动端退后台暂停演示，前台刷新远程快照。无法据此宣称手机独立后台收发或 Mac 关机后仍可工作。

## 模块判定

“实现”限表中列出的行为，“部分”有可执行路径但关键条件缺失，“缺失”未找到完整实现。“未实测”指真机、账号、模型或实际效果未经本轮验证。可复核证据路径相对于仓库根，Python 文件省略 Backend/Runtime/src/。独测列中的构建、静态和合成测试强度不同。指标列为当前可取得的状态或摘要，均未形成参与者实验数据。

| 模块与定位 | 成熟度及独测证据 | 对照用途与现有观测 | 风险、重构与复现 |
|---|---|---|---|
| Mac SwiftUI、AppKit 和春秋蝉，Desktop/Main.swift:136、PetWindowController.swift:17、PetPresence | 实现菜单、伴随面板、共享草稿。构建通过，PetPlacementTests 测几何，未实测操作 | 可固定单一入口。窗口位置和提醒状态可查 | 桌宠提醒改变注意和反应时间，主试验固定关闭，另做消融 |
| 首次引导，FirstRunGuide、FirstRunGuideView、MobileGuideView | 实现，FirstRunGuideTests。移动点击未实测 | 统一教学任务，可查步骤 | 教学例子泄题，单独题池，记录完成而非点击推断理解 |
| iOS/iPadOS，Mobile/App/ZhiliaoMobileApp.swift:55、Mobile/Views | 原生导航、背景切换与草稿版本已实现。模拟器通用构建，未实测 UI | 平台复现后可做外部验证，现有生命周期状态 | 键盘、分栏及屏宽混杂。先锁定一种设备，不混池 |
| 云与密钥，CloudClient.swift:148–239、TokenStore.swift:19 | 部分，StubURLProtocol 和伪服务可独测，真实服务器未验 | 可替换服务，观察错误类型和版本 | 真实传输外发，研究目标不链接云端和钥匙串 |
| 本机 RPC，LocalWeChatClient.swift:136–283、zhiliao_local.py:269–338 | 实现请求关联、超时、关闭与帧限制。LocalWeChatClientTests 用子进程，CicadaContractTests 核对字段 | 可复现顺序、超时、陈旧版本。不可当行为日志 | 快照容量按行、传输按字节，需分片或分页，试验不用 RPC |
| 登录与自测，LocalReadiness.swift:53、AppModel.swift:605、zhiliao_local.py:85–152、bot_account | 部分。LocalAppModelTests、test_startup_read_recovery 检查模拟回执，真实权限与微信未验 | 可复核同账户凭据事件，不能证明任意目标可达 | 自测有现实副作用。研究构建排除整条路径 |
| 原生读取，native_bridge、zhiliao_reader/native_source.py:171–447、snapshot、cipher_driver、keyvault | 部分，代码含身份核对和限时读取，模拟恢复可测，真实数据库未验 | 仅用于产品旁路验证 | 涉及第三方内容、密钥、模式漂移。研究禁导入。存在兼容模块不等于当前流程调用旧服务 |
| 联系人，desktop_contacts.py:57–118、contact_selector.py:11、selected_contacts.py:66、zhiliao_local.py:195–238 | 实现身份筛选、选择时间与版本校验，合成测试。真实名单未验 | 可按虚构联系人分层，检查勾选冲突 | catalog 的 selected_only 在此跳过静音等旧状态判断，不是仅返回已选。列表截取 3000 行、保存上限 2000，不能推断全量可见。用虚构 ID |
| 上下文与生成，start_draft.py:480–510、v31_engine.py:17–44、v31_prompt.py:63–160、vendor/wechat-auto-reply/core/llm_openai.py:312 | 部分。配置可审，未作真模型质量、延迟、版本验证 | 系统词、最近至多 20 轮、本人事实、策略指纹可查。原型可做固定完整代写 | deepseek-flash 是别名，温度 0.8、450 token 和条件关闭思考不锁权重。改为版本化刺激，不让外部端收到对话 |
| 个性化来源，bot_adapter.py:282、conversation_learning.py:275、zhiliao_local_worker.py:188–209 | 部分，认可样例可测试，未证明长期人格形成 | 可按来源开关消融，现有渲染计数不覆盖后追加示例 | V31 未按旧路径构造 ContactCardStore，_observe_contact 为空。本人事实、旧认可样例、卡片改稿须分别开关且记录来源 |
| 表达库，ExpressionLibrary.swift:23、ReplyWorkspace、zhiliao_local_store.py:181–211 | 实现明确认可、范围、启停、改写、撤回。test_expression_library 和专项探针 | 能比较无记忆、通用和专属。具备标签、启用及版本 | 本机按专属优先和时间最多取两条，无演示主题条件。旧记录可脱离管理窗口。拒绝标签非负样本模型 |
| 队列与提交，ReplyQueue.swift:21、CicadaModel.swift:284、zhiliao_local_worker.py:45–125、r4_poller.py:139–226 | 实现候选保留、同人阻塞与分条处理。test_reviewed_native_pipeline 用两个虚构对象，真发送未验 | 可检验取消、选用、版本。候选数量不代表策略数量 | 本机 add 只建一个 generated 候选，内含 1–3 条消息。超时会进入 submitting。不得借用已选择状态作人类授权 |
| 真实投递，detached_delivery、parallel_delivery、native、vendor/.../wechat_sender、receipt_store.py:45 | 部分，合成发送和回执、窗口预算测试，未实测微信 | 识别 attempted、unknown、confirmed，限工程可靠性 | 焦点、权限和客户端变化。哈希账本仍可关联，禁止导出 |
| 编辑与历史，ReplyWorkspace.swift:1–60、198–225，CicadaModel.swift:460–518、576 起 | 实现 1–3 条规范、恢复、演示草稿留存和快照排序。ReplyWorkspaceTests、test_snapshot_ordering | 有最终文本、候选及部分版本。没有完整曝光修改轨迹 | 不能从相同文本反推人主动选择。状态覆盖与历史裁剪使事后重建有偏 |
| 练习与轮练，AppModel.swift:177–254、CicadaModel.swift:227–272 | 实现单人模拟、收藏、复练及按开始时间排序。AppModelTests、CicadaModelTests | 可复用编辑组件。已有 addedAt 和 lastStartedAt | 同题、可看旧答、可用记忆、用户自选、跳过忙碌者，且开始不等于完成。须独立题库与盲测 |
| 存储与撤回，zhiliao_local_paths.py:12–23、zhiliao_local_store.py:31–107、204，Core/TokenStore | 部分。SQLite 事务、目录权限、来源关联和迁移测试 | 可验证读取和删除范围，无研究授权链 | 本机卡库为普通 SQLite，含来信、账号、联系人、候选和选用内容。源库加密不保护派生卡库。产品路径跨版本可能共用，须另建存储 |
| 性能，performance_metrics.py:9–46、start_draft.py:524 | 实现工程白名单和窗口聚合，未实测线上性能 | 每阶段最近最多 512 个样本，p50、p95、最大值及计数 | 无试次分母、分组或量表，不能推断能力提升。另建最小事件表 |
| 构建与公开审查，Package.swift、Makefile、tools、scripts/check_public_tree.py、.github/workflows/verify.yml | 实现预览构建和隔离回归。未重打带私有依赖的本机包 | 可固定代码树、工具链和合成输入 | 包含第三方适配器及许可。扫描器不识别任意个人内容和图片，公开前人工复核 |
| 实验编排与伦理流程 | 缺失统一策略路由、随机分配、留出集、防泄题、同意撤回、可审计研究导出 | 仅有工程测试和本轮合成探针 | 需独立目标与数据治理。在此之前不准进入真人阶段 |

## 优先处理的证据缺口

- **P0 研究隔离**　普通演示与本机路径均有倒计时，研究构建不能靠 UI 暂停保底。仅纳入无副作用组件，保证进程没有收发权限和服务实例。
- **P0 记忆可问责性**　管理快照只返回最近 200 条反馈，生成查询不限这 200 条。旧专属改写仍能生效。应分别检查有效记录全集、用户能撤回的全集、最终进入上下文的集合。通用查询未在 SQL 显式按账号过滤，是否出现跨账号数据取决于数据库复用，不能声称已发生泄漏。
- **P1 测量一致性**　演示与本机的来源、选项数量、主题筛选及超时机制不同。在相同界面、相同题面、预生成内容上比较，保留版本清单。不能把两条路径当实验两臂。
- **P1 服务边界**　超长合成快照超过 IPC 上限。只证明允许的输入能构成超限响应，未复现任何用户过去报告的故障。产品修复另开任务。
