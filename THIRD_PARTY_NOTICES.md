# Third-party notices

The public source includes the following MIT-licensed components. Their original license files and copyright notices are retained in the paths below. Local adaptations are present; these projects do not endorse Zhiliao.

| Component | Source revision | License location |
| --- | --- | --- |
| [wechat-auto-reply](https://github.com/tommywutong/wechat-auto-reply) | `5ede58b9b8afc967dced867a9fae780d5c8da894` | `Backend/Runtime/src/vendor/wechat-auto-reply/LICENSE` |
| [WeClone-Skills](https://github.com/xming521/WeClone-Skills) | `2d56e08eb3f34db9bf5587f85fe5ab956d0e2c80` | `Backend/Runtime/src/vendor/WeClone-Skills/LICENSE` |
| InputReadback from [wechat-mac-rpa](https://github.com/wq19901103wq/wechat-mac-rpa) | `35a83ae9bcf5ea8f320040ded0f815c830843bd0` | `Backend/Runtime/src/InputReadback-LICENSE.txt` |

Copyright notices:

- Copyright (c) 2026 Northern Lights (tommywutong)
- Copyright (c) 2026 小铭
- Copyright (c) 2026 wechat-mac-rpa contributors

Python dependencies are declared in `Backend/Runtime/src/requirements.txt` and retain their own upstream licenses. They are installed by developers and are not vendored as compiled distributions here.

The experimental native database reader requires a separately configured SQLCipher library. No SQLCipher binary, Python framework, copied virtual environment, WeChat database or database key is distributed in this repository. The offline native demo does not require these dependencies.

SwiftUI, AppKit, Combine and Security are supplied by the macOS SDK. WeChat and Tencent are trademarks of their respective owners; Zhiliao is an independent project with no official affiliation.
