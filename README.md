<p align="center">
  <img src="docs/assets/cicada-icon.png" width="120" alt="智了黑金知了图标">
</p>

<h1 align="center">智了 Zhiliao</h1>

<p align="center"><strong>你的语气，你来做主。</strong><br>微信回复工作台，与陪在桌面的春秋蝉。</p>

<p align="center">原生 SwiftUI · macOS 14+ · iOS / iPadOS 17+ · Developer Preview</p>

<p align="center">
  <a href="https://github.com/nmqiao0722/zhiliao">GitHub 仓库</a> ·
  <a href="#先体验">运行演示</a> ·
  <a href="docs/getting-started.md">一步一步使用教程</a> ·
  <a href="docs/showcase.md">界面与验证</a> ·
  <a href="#当前边界">当前边界</a>
</p>

<p align="center">
  <img src="docs/assets/mobile-iphone-home-v041.png" width="230" alt="智了 v0.4.1 精简首页">
  <img src="docs/assets/mobile-iphone-guide-v041.png" width="230" alt="智了 v0.4.1 四步新手指引">
</p>
<p align="center"><sub>v0.4.1 iPhone 模拟器实拍。离线演示使用虚构来信。</sub></p>

智了把回复候选、手动改稿、个人语气和桌宠放进同一个 Mac App。你可以在主窗口处理对话，也可以点开春秋蝉，在桌面上改一句、选一句，或让这一条先不发。

**先体验界面，再决定如何接入。** 公开版本默认运行隔离演示，不读取微信、不调用模型，也不会给任何人发送消息。真实微信连接仍属于开发预览，需要本机账号、依赖和系统权限适配。

Zhiliao is a native macOS reply workspace with a floating cicada companion. The public demo uses synthetic conversations and does not access WeChat or send messages. Real WeChat integration remains experimental and requires a running Mac, local configuration, and explicit permissions.

## v0.7 · Mac 本机测试版与发送确认

- Mac 本机测试版和公开离线预览使用同一份界面与回复逻辑，可分别构建和打开。[本机测试版构建方法](docs/development.md#构建-mac-本机测试版)
- 「检测收发」显示等待、已核对或待核对。收到同一账号的文件传输助手回执，才显示通过。
- 候选更新时，手动发送会先核对你看到的版本。手机和平板首页按紧急程度显示待处理回复。

## v0.6 · 先看清再发，改稿可以找回

- 快到时的候选排在「待处理」前面，已接手的草稿可以在暂停时继续编辑。
- 候选正文可选取，用旁边的发送按钮主动采用。普通来信仍可在倒计时结束后自动提交。
- 在「历史」找回取消或发送待核对的改稿。可以搜索和复制保留的文字。

## v0.5 · 回复整理与联系人专属表达

- 待回复可切换「待处理」「历史」「失败」，支持按联系人、来信和实际回复搜索。
- 从联系人直接查看此人的回复和表达。已认可且启用的专属表达优先作为他个人的语气参考。
- 离线模式可只给一位联系人练习。练习没有倒计时，可在保存专属改稿后再练一次核对候选。

## v0.4.3 · Mac 来信提醒

春秋蝉可以只显示待回复数量。右键取消勾选「来信时弹出气泡」，需要时从桌宠或菜单栏打开「查看待回复」。智了在前台时按 `⌘2` 也能打开。

## v0.4.1：先练习，再投入使用

- **四步指引讲清完整流程**：从演示、选人、处理候选，到真实连接需要的准备。
- **练习不赶倒计时**：最后点“开始练习”，新练习卡保持接手状态，等你改好后明确确认；已有普通候选保持原有规则。
- **首页操作更直接**：暂停时从一个主要入口体验来信或继续演示；运行时直接暂停，不重复堆放相同按钮。
- **有逐步教程可对照**：从打开 Mac、预览 iPhone/iPad，到接手、分条、取消与排错，见[一步一步使用教程](docs/getting-started.md)。

本版本使用独立预览标识。[本轮验证记录](docs/verification.md)

## v0.4：更简洁，第一次打开有人带路

- **首页只留主要操作**：开始或暂停、待处理数量和简短动态；提示词、表达库和连接详情各归其位。
- **三步新手指引**：第一次打开介绍基本操作，可随时跳过；完成或跳过后不再自动出现。
- **随时重新查看**：Mac 左下角“使用指引”，手机和 iPad 的“设置 → 新手指引”都能重看。查看指引或前往设置不会启动回复或连接。
- **原生移动端同步精简**：保留 iPhone 底部标签和 iPad 分栏，操作习惯不变。详情见[移动端说明](docs/mobile.md)。

v0.4 使用独立预览标识，保留现用版本及 v0.3 的数据。历史截图保留各自版本标注，验证范围见[验证记录](docs/verification.md)。

## v0.3：手机、表达库与小蝉

- **原生 iPhone / iPad 预览**：手机底部标签、iPad 侧栏与详情，候选、接手、反馈和提示词共用同一套核心；[移动端构建与体验](docs/mobile.md)。
- **我的表达库**：按适用联系人筛选、搜索、查看来源、修改、停用或删除认可的表达；停用保留内容，但不再作为参考。
- **改稿可对照、可撤销**：恢复原候选前保留自己的文字，一键找回恢复前的版本；异步结果不能切走另一个编辑页。
- **小蝉可安静陪伴**：安静/灵动、工作状态提示、找回位置和屏幕变化归位；[本轮参考与取舍](docs/product-research-2026-12.md)。

手机端目前是原生开发预览。真实持续收发需要兼容的服务，真机安装需要自己的签名；Mac 关闭后的独立收发仍待部署验证。

<p align="center">
  <img src="docs/assets/mobile-iphone-home-v03.png" width="230" alt="智了 v0.3 原生 iPhone 首页">
  <img src="docs/assets/mobile-ipad-home-v03.png" width="330" alt="智了 v0.3 原生 iPad 分栏首页">
</p>
<p align="center"><sub>v0.3 模拟器实拍，使用虚构联系人。更多编辑画面与运行方法见<a href="docs/mobile.md">移动端说明</a>。</sub></p>

## v0.2 更新

- **多人候选继续刷新**：一位联系人的请求变慢时，其他人的新候选和操作继续进行；旧响应无法覆盖新状态。
- **暂停改稿不丢**：演示改稿会在本机保存，退出重开后可继续编辑，恢复后保持暂停；真实连接的改稿仅保留在当前会话中。
- **未处理候选一直可见**：新的已完成记录不会挤掉较早暂停编辑的候选。
- **启动入口常驻**：每个页面都能开始或暂停；“体验两人来信”可以一步进入演示。
- **连接准备有说明**：连接前先检查本机组件，缺组件时保留演示；失败或取消后可找回原来的演示提示词与草稿。

详见[更新记录](CHANGELOG.md)和[验证记录](docs/verification.md)。

## 可以体验什么

| 功能 | 交互方式 |
| --- | --- |
| 一个 App，两种入口 | 主窗口、菜单栏与春秋蝉共享候选、草稿和状态 |
| 回复前留一点余地 | 候选倒计时期间可选择、暂停、改稿或取消；默认窗口为三秒 |
| 多人分别处理 | 同一联系人按顺序处理，不让一个人的编辑稿挡住其他人 |
| 长句按意思分条 | 一次回复可分为一至三条，手动改稿时每行一条 |
| 语气自己校准 | 编辑提示词，参考本人明确认可的表达示例 |
| 桌宠也是工作入口 | 展开候选、回到主界面、查看待处理状态，无需另开一个应用 |

语气校准使用提示词与示例上下文，不涉及模型权重训练。实际生成效果取决于模型和提供的上下文。

## 先体验

第一次使用建议按 **[一步一步使用教程](docs/getting-started.md)** 操作；其中分别说明 Mac 打开方式、四步指引、无倒计时练习和原生 iPhone/iPad 模拟器预览。

需要 **Apple Silicon Mac、macOS 14 或更高版本、Xcode 命令行工具**。目前不支持 Intel Mac。

```sh
git clone https://github.com/nmqiao0722/zhiliao.git
cd zhiliao
make demo
```

第一次打开会显示四步指引，最后点“开始练习”进入待回复；新练习卡不倒计时，点“继续编辑”后手动确认。也可以跳过后在首页点“体验两人来信”，体验普通候选约三秒默认提交的节奏。两种演示都不需要微信登录或 API 密钥，也不会向微信发消息。

运行核心与 Python 合成流程测试需要 Python 3.11+。先创建独立环境，再执行：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r Backend/Runtime/src/requirements.txt
make test PYTHON=.venv/bin/python
```

只检查 Swift 共享核心可执行 `make test-swift`。构建、运行和测试细节见[开发说明](docs/development.md)。这里的演示与测试入口不等于完整真实微信安装器；更多画面和验证说明见[界面与验证](docs/showcase.md)及[公开预览验证记录](docs/verification.md)。

## 当前边界

| 部分 | 当前状态 |
| --- | --- |
| 原生主窗口、桌宠、共享草稿和回复状态 | 提供本机隔离演示与核心测试 |
| 真实微信目录与模型调用 | 研发原型已有本机验证，不在默认演示中启用 |
| 文件传输助手实发与同账号回执 | 已有一次本机验证记录；[查看证据与范围](docs/showcase.md#真实连接验证) |
| 普通联系人持续自动回复 | 仍需真实环境持续验证，不承诺生产稳定性 |
| 独立云端运行、电脑关机后收发 | 尚未实现 |
| iPhone / iPad 原生客户端 | 提供原生开发预览工程；真机签名与持续服务待完成 |

真实模式连接的是 **Mac 上已登录的微信**。Mac、微信和智了需要保持运行并唤醒。勾选的个人联系人属于自动回复范围；已读与免打扰状态不作为排除条件。发送前仍需核对账号、联系人和输入内容，发送结果需核对回执。

## 如何组成

```mermaid
flowchart LR
    Main[SwiftUI 主窗口与菜单栏] <--> Shared[共享候选、草稿与状态]
    Pet[AppKit 春秋蝉桌宠] <--> Shared
    Shared <--> Core[回复队列与状态流转]
    Core --> Demo[隔离演示适配器]
    Core -. 真实模式 .-> RPC[本机 stdio RPC]
    RPC <--> Python[Python 连接组件]
    Python <--> WeChat[本机微信]
    Python <--> Model[用户配置的模型服务]
```

主界面与桌宠使用同一份状态，避免两个入口各自维护候选。演示与真实连接分开；本机连接通过进程间通信工作，而非把微信数据直接暴露成公开接口。

## 数据与使用

- 展示图片中的对话均为模拟内容，真实校验截图仅包含文件助手连接状态。
- 不要将私人聊天、微信数据库、账号配置或 API 密钥提交到仓库或 Issue。
- 真实模式的模型上下文可能发送给你配置的模型服务；本机界面不代表模型计算全部留在本机。
- 智了是独立实验项目，与微信或腾讯没有官方关联。

欢迎围绕界面、可测试性、状态流转和连接可靠性提交反馈。描述问题时请使用模拟对话或经过处理的诊断信息。

## 参与与许可

在 [GitHub](https://github.com/nmqiao0722/zhiliao) 提交 Issue 或 Pull Request，修改前请阅读[贡献说明](CONTRIBUTING.md)及[隐私与安全反馈](SECURITY.md)。

项目使用 [MIT 许可证](LICENSE)。所参考和修改的第三方组件保留各自许可证与署名，见[第三方说明](THIRD_PARTY_NOTICES.md)。
