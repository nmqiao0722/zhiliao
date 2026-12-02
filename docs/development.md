# 开发与本机演示

公开仓库提供 macOS 14+、Apple Silicon 的原生开发预览。界面与桌宠可离线运行，不需要微信、模型密钥、Python 或系统控制权限。

## 先看界面

安装 Apple 的 Xcode Command Line Tools 后，在仓库目录运行：

```sh
make demo
```

它会构建并打开 `dist/智了 Preview.app`。点“开始演示”，再模拟两人来信，可以体验候选、暂停倒计时、改稿及桌宠。演示使用固定的虚构消息，不会向微信发送内容。

`make build` 只构建应用，不启动它。公开预览使用单独的应用标识 `com.zhiliao.preview` 和单独的本地状态，保留现用版本。

本机构建使用临时签名；目前没有公证过的安装包。不要关闭 macOS 安全保护来安装来源不明的包。Intel Mac 可以检查源码和测试，公开预览二进制的目标平台为 Apple Silicon。

## 测试

Swift 共享核心只依赖系统框架；Python 合成流程测试需要 Python 3.11+ 和以下依赖。建议使用仓库内的新环境：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r Backend/Runtime/src/requirements.txt
make test PYTHON=.venv/bin/python
```

测试覆盖候选改稿、超时竞争、每联系人排队、反馈示例隔离、IPC 校验和发送前身份校验中的纯逻辑。它们使用虚构联系人和临时目录，不登录微信、不调用模型，也不等于普通联系人实发验收。

## 真实微信适配器的范围

`Backend/Runtime/src` 是实验性的本机读取与发送源码。公开预览构建故意不打入数据库、密钥、已授权 Python、SQLCipher 动态库或任何旧版机器配置。点击“连接本机微信”会尝试查找开发者自行配置的运行时；未配置时显示连接失败，不会自动下载或继承其他 App 的账号。

原型在开发机器上验证过读取、模型调用与文件传输助手发送回执。新用户的数据库配置、密钥入库、SQLCipher 来源/编译及正式签名尚未整合成通用安装流程。因此当前不是可直接登录任意微信账号的成品发行版，也不能让 Mac 关机后继续运行。

只有完成独立的本地配置后，开发者才应通过显式连接动作或 `--live` 参数进入适配器检查。不要把 `--live` 用于离线演示；该参数不会补齐缺失的运行时，也不会跳过账号、联系人与回执校验。

## 目录

| 目录 | 用途 |
| --- | --- |
| `Sources/Core` | 共享状态、候选与本机 IPC 客户端 |
| `Sources/Desktop` | SwiftUI 工作台、AppKit 桌宠与菜单栏 |
| `Backend/Runtime/src` | Python 处理链与实验性微信适配器源码 |
| `Tests`、`Backend/Tests` | 隔离测试 |
| `Resources` | 图标、桌宠素材与通用提示词 |

贡献时请只提交虚构对话与配置样例，绝不要提交微信数据库、账号信息、联系人、真实聊天、模型密钥或个人风格原始语料。
