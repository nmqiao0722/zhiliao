> **历史档案 V1–V5 · ARCHIVED**　以下原文仅供追溯，旧选题和执行计划已废止。原 Paper 01 方向由负责人否决。以 [V6 决策说明](../../phase6.md) 为准。

# V5 隔离复现

仅合成样例。代码位于 research/experiments/p01c，需同仓 p01a 的 WebKit 测试宿主和 p01b 的 ONNX 基线，不调用产品。参考环境 macOS arm64 M4，Node 24.24.0，Swift，Python 3.9.6（模型与统计）及 3.15（构建）。严禁 -O。权重与工具应放在仓库外。公共合成预测是复核统计的固定测试夹具，每行按题序，1=相符，第一行 A 相符、第二行 B 相符。临时运行日志不公开。

## 已发布结果的离线复核

在安装完 ../p01b/requirements.txt 的环境中，P 指向该环境的 python。无网络要求。score.py 输出依次为正确、漏报变化、误报变化，以及两种标签映射的判定冲突数。长句匹配采用不分词的字符子串。含目标槽的诊断明确使用额外已知信息，不能作公平模型。

```sh
python3 -B bank.py
python3 -B verify.py
python3 -B agreement.py
python3 -B sensitivity.py
sandbox-exec -p '(version 1)(allow default)(deny network*)' "$P" -B score.py
```

verify.py 从 page.in 和直接题重建 lab.html，调用非持久 WebKit，覆盖 48×3×6。检查阅读/编辑限制、预填和尾句外插入、来信不改草稿、旧建议处理、两个核对模式、确认与忽略、目标修改后锚点失效和撤销，以及三种宽度。WebKit 的资源计数不能替代操作系统抓包。不测试真实输入法、多次重排或人员行为。JavaScript 仅跟踪一次受控插入的精确范围。通过公共前后缀估计改动区，交叠或多段不确定情形退回整稿。保留字串不等于语义仍然错误，不能判断“不是七点”。D0 没有定位，D2 改写真实劳动未知。提醒只在核对后由人手改，确认仅记录页内状态。撤销最多保留一百步，页面刷新清空。

## 重新运行语言模型

联网准备模型，推理单独禁止网络。示例在 zsh 运行。小模型按 [V4 说明](../p01b/README.md) 取 model.onnx 和 tokenizer.json，目录设为 S。此次未读产品凭据。DeepSeek 指 DeepSeek-R1-Distill-Qwen-1.5B 的第三方 Q4_K_M 转换，与官方在线服务、原版 R1 及自由生成均不等价。权重版本分别见 [DeepSeek 蒸馏](https://huggingface.co/bartowski/DeepSeek-R1-Distill-Qwen-1.5B-GGUF/tree/9cc28b17e86fa2415fcb070f8ee5ec27c965aa61)、[Qwen 3B](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/tree/7dabda4d13d513e3e842b20f0d435c732f172cbe)。脚本验证 SHA-256。小模型权重沿用 V4，本轮三个模型统一用 V5 新提示。

```sh
Z=$(mktemp -d)
curl -fL https://huggingface.co/bartowski/DeepSeek-R1-Distill-Qwen-1.5B-GGUF/resolve/9cc28b17e86fa2415fcb070f8ee5ec27c965aa61/DeepSeek-R1-Distill-Qwen-1.5B-Q4_K_M.gguf -o "$Z/ds.gguf"
curl -fL https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/7dabda4d13d513e3e842b20f0d435c732f172cbe/qwen2.5-3b-instruct-q4_k_m.gguf -o "$Z/qw.gguf"
curl -fL https://registry.npmjs.org/@node-llama-cpp/mac-arm64-metal/-/mac-arm64-metal-3.22.4.tgz -o "$Z/binding.tgz"
test "$(openssl dgst -sha512 -binary "$Z/binding.tgz" | openssl base64 -A)" = 'Vfj/oLQ9nNdnm8iR0hQzl2MV5iPYroXH45XEQykF39nbKkCBcsuqBOAf3l6vUkt9LbuEWn6COYEyqx6ISBuwhQ==' || exit 1
tar xf "$Z/binding.tgz" -C "$Z"
mkdir "$Z/cpu"
cp "$Z"/package/bins/mac-arm64-metal/{*.dylib,*apple_m4.so,*blas.so,llama-addon.node} "$Z/cpu/"
policy='(version 1)(allow default)(deny network*)'
sandbox-exec -p "$policy" "$P" -B small.py "$S" > "$Z/small"
cat small-direct.txt small-indirect.txt | diff - "$Z/small"
for m in ds qw; do
  for setname in direct indirect; do
    sandbox-exec -p "$policy" node model.cjs "$Z" "$m" "$setname" > "$Z/out" || exit 1
    grep -Eo '[01]{32,48}$' "$Z/out" | diff - "$m-$setname.txt" || exit 1
  done
done
```

此安装片段面向本次 CPU 的原生绑定。库名或 CPU 改变需重新核对。网络禁用并非文件系统沙箱。预测脚本仅接收公开题正文，标签不拼入提示，题目独立解码，GGUF 上下文逐题清理。仅比较下一位置 A/B 分数，无思维链、无自由采样或置信度校准。两次映射为敏感性检查，不构成独立样本。模型、模板、分词器和量化均不同，不推断参数量的因果效应。当前题解规则、标签和回放公开，不能用作盲测。

## 论文版本

PDFKit 在临时目录按页提取 arXiv 原文，未提交全文。下载入口为 https://arxiv.org/pdf/ 加编号。SHA-256 如下，若论文更新需重新核对页码。

```
2102.09692 c0c6983901488b46ea3951fb29f96a9420f87952a46816824826d0320d175989
2112.06751 8353999cecdf7e056aee0c5869d13e8196e35373717b44aa55f330dcda739b50
2509.16128 9b8fc64481af16ee9aa7bf2f9e332baaecb93013ea726e64adccff8e1d2caaac
2604.11009 1fec75e741aadc3cb6515a7400e6b0dec5deda3569b74a68adc27974b35ddd37
```
