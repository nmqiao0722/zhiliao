# 智了 v0.10 原生移动端

`Mobile/ZhiliaoMobile.xcodeproj` 是 iOS 17+ 的原生 SwiftUI 应用，支持 iPhone 与 iPad。它与 Mac 共用仓库里的 `Sources/Core`，Xcode 使用相对路径直接引用，不维护第二份 AppModel、CicadaModel 或候选状态。

初次使用可以跟着[一步一步使用教程](getting-started.md)，从打开模拟器到确认第一条练习。

<p align="center">
  <img src="assets/mobile-iphone-home-v041.png" width="240" alt="v0.4.1 iPhone 精简首页">
  <img src="assets/mobile-iphone-guide-v041.png" width="240" alt="v0.4.1 iPhone 新手指引">
</p>

<details>
<summary>查看 v0.4 iPad 历史截图</summary>

<p align="center">
  <img src="assets/mobile-ipad-home-v04.png" width="330" alt="v0.4 iPad 精简分栏首页">
  <img src="assets/mobile-ipad-guide-v04.png" width="330" alt="v0.4 iPad 新手指引">
</p>

</details>

<details>
<summary>查看 v0.3 历史截图</summary>

<p align="center">
  <img src="assets/mobile-iphone-home-v03.png" width="230" alt="原生 iPhone 标签首页">
  <img src="assets/mobile-iphone-editor-v03.png" width="230" alt="手机接手编辑和顶部确认">
</p>
<p align="center">
  <img src="assets/mobile-ipad-home-v03.png" width="340" alt="原生 iPad 分栏首页">
  <img src="assets/mobile-ipad-editor-v03.png" width="340" alt="iPad 接手回复并保留草稿">
</p>

以上保留的是 v0.3 专属模拟器中的实际界面，联系人和聊天均为虚构测试内容；不代表 v0.4 的界面或验证结果。真机安装仍需自己的签名，未上架 App Store。

![iPad 横屏保持侧栏与会话详情](assets/mobile-ipad-landscape-v03.png)

</details>

## 体验范围

- 待回复页按待处理、历史和失败查看。候选正文可选取，主动采用时点发送按钮。历史可搜索和复制保留的改稿。
- 在联系人详情可查看该人的回复与表达。离线模式可用示例或自定义模拟来信练习，改稿时可展开预览分条。
- 已提交的模拟回复可以从历史再练一次。编辑时可展开对照上次回复，也可选用它继续改。
- 可以把模拟回复加入「练习清单」。清单支持搜索和联系人筛选，也可以按轮次练下一条。
- 首页保留运行状态、一个主要开始/体验或暂停入口、待回复入口和联系人数量，分主题的操作说明放在“设置 → 使用帮助”。
- 首次打开显示四步新手指引；可以上一步、继续或跳过。完成或跳过后不再自动出现，在首页“帮助”或“设置 → 新手指引”可重看。
- 点“开始练习”可为最多两位当前没有待处理卡片的已选虚构联系人新增练习卡。练习卡等你手动操作，已有普通候选仍按运行状态处理。“打开设置”只切换页面。已有接手编辑或反馈会优先展示，草稿会保留。
- iPhone 使用底部标签；iPad 宽屏使用原生侧栏和详情页。
- 黑金智了在应用内陪伴，联系人、候选、接手编辑和语气记录属于同一套状态。
- 虚构来信的默认候选在 3 秒后提交；接手会暂停本条计时，其他联系人的计时独立进行。
- 可取消本条、保留接手草稿、保存明确认可的改写、查看原始上下文、启停或删除语气参考。
- 提示词编辑稿能跨导航和离线重启保留；远程提示词冲突时保留草稿并要求先核对版本。
- 应用变为非活跃时同步暂停离线演示，返回后不自动恢复；远程服务运行状态不随手机进入后台而改变，回前台重新读取状态。

默认没有账号、控制令牌和远程地址，启动不联网、不读钥匙串，也不连接微信。真实收发只通过用户主动填写并连接的 HTTPS 服务；本仓库没有提供托管服务。手机无法运行 Mac 的微信子进程。**Mac 关闭后长期自动回复仍需要独立运行的服务，当前离线演示不具备该能力。**

## 隔离与资源

移动预览包标识为 `com.zhiliao.mobile.preview.v010`，控制令牌服务为 `com.zhiliao.mobile.preview.v010.control`。旧版应用、其数据与凭据保持独立。手机不包含 Mac Runtime、Python、个人提示词、聊天数据库或原始账号资料。

Mac 的 `LocalWeChatClient` 只在 macOS 编译。共享 AppModel 通过可选 `LocalRuntimeServing` 接口访问维护能力；iOS 工厂明确返回不可用。Mac v0.10 预览也使用独立的应用标识和令牌服务。

`Mobile/Resources/Assets.xcassets` 使用本仓库现有智了图片，保留根目录 MIT 许可证与第三方说明。公开移动资源不包含 `system-v31.md`。

## 本地构建与检查

需要 Xcode、iOS Simulator runtime 和 Python 3。脚本从自身位置解析仓库路径，不包含个人绝对路径，不需要签名或付费账号。

```sh
tools/mobile-build.sh
tools/mobile-test.sh phone
tools/mobile-test.sh pad
```

测试脚本每轮新建一个带随机后缀的临时“智了 v0.10”模拟器，结束后只关闭并删除本轮创建的设备，保留测试报告；不使用真机、旧版模拟器或交互预览的数据。它也会打开 Simulator 宿主界面。v0.3 验证期间，本机 iPadOS 26.5 的旧测试设备曾出现合成触摸不触发操作、激活点无效；新建隔离设备后完整流程通过，尚不能据此认定系统故障。两个设备依次运行；构建和测试使用单任务设置，减少内存占用。报告与截图附件位于 `build/TestResults/`，可用 Xcode 打开 `.xcresult` 查看。

```sh
tools/mobile-run.sh phone
tools/mobile-run.sh pad
```

运行脚本会打开对应持久化预览模拟器并安装当前移动预览。预览设备与每轮测试的临时设备分开，它不会启动微信或申请微信相关系统权限。

共享模型检查仍可运行：

```sh
swift test --scratch-path build/CoreVerification
```

界面测试通过 `--ui-testing` 固定虚构候选时钟，避免模拟器和 XCTest 等待空闲时消耗用户的三秒窗口；真实三秒截止、默认提交与接手互斥由共享 Core 的独立时钟测试验证。普通启动使用真实时钟。候选发送测试使用独立的 Debug 离线练习入口，直接进入待回复页；指引测试走正常的首次打开流程。

原生测试引用同一份 AppModel、CicadaModel、协议与草稿测试，并额外覆盖移动生命周期、提示词草稿、手机与 iPad 原生导航、接手编辑与退后台暂停。远程接口通过现有模型的离线替身验证，不声称已验证真实账号、持续后台收发或托管服务。
