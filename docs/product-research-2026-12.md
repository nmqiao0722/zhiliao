# 这轮从产品和评价里学了什么

核对日期：2026-12-06 至 2026-12-08。以下是针对智了需求的抽样，不是全网评价统计。旧评价说明当时用户遇到的事，不代表这些产品最新版仍有同样问题。没有复制其他项目的代码、角色或图片。

## 直接做进 v0.3 的部分

| 原始反馈或演示 | 对智了的取舍 | 本轮实现 |
| --- | --- | --- |
| [WeClone #100](https://github.com/xming521/WeClone/issues/100) 要求联系人差异；[#231 维护者回复](https://github.com/xming521/WeClone/issues/231) 说明只有认可项进入画像，并能回看来源。 | 个人风格来自明确认可的表达，保留来源和管理权。 | 表达库按适用联系人筛选、搜索、编辑、停用、重新启用和删除；仅问题评价不会变成表达范例。停用后保留文字，生成不再参考。 |
| [SillyTavern #5912](https://github.com/SillyTavern/SillyTavern/issues/5912) 的用户希望改写时保留原版本，避免外部复制。 | 对照和恢复应当保护自己的改稿，而非覆盖它。 | 编辑时查看原候选，恢复前保留当前改稿，支持撤销恢复；演示历史最多保留五次明确恢复操作。恢复动作不会生成或发送。 |
| [Enchanted App Store 评价](https://apps.apple.com/us/app/enchanted-developers-only/id6474268307?platform=iphone&see-all=reviews)：2024-10-09 认可简洁手机界面；2025-02-04 和 04-07 提到跨设备历史、iPad 操作和锁屏恢复。 | 原生手机界面以处理任务为主；iPad 使用分栏；恢复和连接状态比堆配置重要。 | 原生 iPhone 标签、iPad 侧栏与详情；与 Mac 共用候选、版本和反馈模型；演示退后台立即暂停；远程状态由服务端决定。没有把设备本地草稿说成已经跨设备同步。 |
| [Pal Chat App Store 评价](https://apps.apple.com/us/app/pal-chat-ai-chat-client/id6447545085?platform=iphone&see-all=reviews)：2024-12-01 提到跨设备记录及选字编辑不便；另一条只显示月日的评价抱怨导航侧滑与编辑选字冲突。 | 编辑与页面导航分开；新回复不能切走正在输入的内容。 | 独立接手编辑页、持久演示草稿、保存版本核对；关闭或切换编辑页后，迟到操作不能覆盖新页。 |
| [Pets Therapy App Store 评价与开发者回复](https://apps.apple.com/us/app/pets-therapy-desktop-pets/id1575542220?platform=mac&see-all=reviews)：2025-06-11 报告全屏和越界，开发者 09-16 回应；[desktopPet #156](https://github.com/Adrianotiger/desktopPet/issues/156) 报告不同屏幕缩放下裁切。 | 借鉴屏幕位置恢复和不挡操作的原则；后者复现是 Windows，不能当作智了已有同一故障。 | 安静/灵动模式、系统减少动态效果支持、状态标签、找回位置、显示器变化时回到可见区域；桌宠窗口不抢输入焦点。 |

## 保留为后续方向的部分

- [Hermes #38922](https://github.com/NousResearch/hermes-agent/issues/38922) 报告确认超时后备用发送导致重复，问题来自 Telegram。它支持“结果待核对不能当作明确失败盲目重发”这个设计判断。智了继续保留发送身份与回执校验；本轮没有新增一键盲重发。
- [Happy #637](https://github.com/slopus/happy/issues/637) 与 [#1123](https://github.com/slopus/happy/issues/1123) 的移动端状态问题，提醒手机端必须共用候选 ID 和版本。原生界面和共享协议已实现，真实多设备、断网和持续服务仍要在部署后验收。
- [Private LLM 英国区评价](https://apps.apple.com/gb/app/private-llm-local-ai-chat/id6448106860?platform=iphone&see-all=reviews) 在 2025-04-30 提到输出长度变化与内存问题，也存在稳定快速的正面评价。智了保留一至三条完整消息与长度校验，不据此承诺任意模型速度或人格效果。
- [Dockitty 评价](https://apps.apple.com/us/app/dockitty-a-cat-in-your-dock/id6743999434?mt=12&platform=mac&see-all=reviews) 认可直接选择宠物状态。轻量交互值得继续做，本轮先交付可控动态和明确工作状态。

## YouTube 与公开社交资料的范围

[1littlecoder 的 Enchanted iPhone/iPad 演示](https://www.youtube.com/watch?v=EGQSKMaN30o)（2024-01-30）以及 [Pets Therapy 官方频道](https://www.youtube.com/@PetsTherapy-DesktopPets)用作产品形态线索。本轮只核实公开视频标题、日期和说明；网页工具无法读取前者正文，没有取得字幕或评论，因此没有把它们写成已分析的用户口碑。没有消耗付费视频分析额度。

[Enchanted 的公开讨论](https://www.reddit.com/r/LocalLLaMA/comments/1aead1h/enchanted_ollama_ios_app_for_self_hosted_models/)与 [iOS Ollama 客户端讨论](https://www.reddit.com/r/ollama/comments/1igoppc/good_ios_app_for_ollama/)辅助区分手机原生客户端与持续运行的服务。这里是用户讨论，不是微信官方能力承诺。

## 取舍边界

- iPad 继续支持自适应窗口与旋转，没有用强制全屏掩盖布局问题；参考 [Apple TN3192](https://developer.apple.com/documentation/technotes/tn3192-Migrating-your-app-from-the-deprecated-UIRequiresFullScreen-key)。论坛中的系统或测试问题只作为排查线索，不据此断言智了的故障来自系统。
- 学习交互与状态设计，独立实现。WeClone、SillyTavern 为 AGPL 项目，本轮没有拷贝其实现进入智了的 MIT 代码。
- 手机客户端、服务器运行和微信登录收发分别验收。没有服务器时，不能声称 Mac 关机后仍可自动聊天。
- 本轮没有导入真实私聊训练，没有将模型原话自动当成本人风格；示例改稿只作为后续上下文参考，不是训练模型权重。
- 公开图片和测试只使用虚构联系人；原账号、密钥、微信数据库及现用应用保持隔离。
