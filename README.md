<p align="center">
  <img src="docs/assets/cicada-icon.png" width="120" alt="智了黑金知了图标">
</p>

<h1 align="center">智了 Zhiliao</h1>

<p align="center"><strong>你的语气，你来做主。</strong><br>微信回复工作台，与陪在桌面的春秋蝉。</p>

<p align="center">原生 SwiftUI · macOS 14+ · Apple Silicon · Developer Preview</p>

<p align="center">
  <a href="https://github.com/nmqiao0722/zhiliao">GitHub 仓库</a> ·
  <a href="#先体验">运行演示</a> ·
  <a href="docs/showcase.md">界面与验证</a> ·
  <a href="#当前边界">当前边界</a>
</p>

![智了黑金原生工作台，展示本机演示总览](docs/assets/workspace-demo.png)

<p align="center"><sub>隔离演示界面，使用模拟联系人与对话。截图来自 R14 原型，不是普通联系人实发记录。</sub></p>

智了把回复候选、手动改稿、个人语气和桌宠放进同一个 Mac App。你可以在主窗口处理对话，也可以点开春秋蝉，在桌面上改一句、选一句，或让这一条先不发。

**先体验界面，再决定如何接入。** 公开版本默认运行隔离演示，不读取微信、不调用模型，也不会给任何人发送消息。真实微信连接仍属于开发预览，需要本机账号、依赖和系统权限适配。

Zhiliao is a native macOS reply workspace with a floating cicada companion. The public demo uses synthetic conversations and does not access WeChat or send messages. Real WeChat integration remains experimental and requires a running Mac, local configuration, and explicit permissions.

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

需要 **Apple Silicon Mac、macOS 14 或更高版本、Xcode 命令行工具**。目前不支持 Intel Mac。

```sh
git clone https://github.com/nmqiao0722/zhiliao.git
cd zhiliao
make demo
```

在演示界面开始运行，点击“模拟两人来信”，再试试打开春秋蝉、暂停一条候选，以及在主窗口继续编辑同一份草稿。演示不需要微信登录或 API 密钥。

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
| iPhone / iPad 原生客户端 | 尚未提供 |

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
