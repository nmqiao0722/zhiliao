# 2026-12-23 决策记录

起点 12234902c5fa6b3afab530c493ff4c6382bb0f78。research 原分支，无 V13 旧目录。复核 V12 稿件、材料、代码和 V11 权重、历次题录及引文记录，不重做旧实验。V12 内部原评分 17/30；负责人转述独立评审 MAJOR REVISION 15/30。二者均保留，不合并。负责人创始表述见 charter.md。以下均为研究记录，无正式实验结论。

1. 先行系统与反证。检索 ASIDE、TwIPS、SpeakSoftly、IMBUE、CARE、DateBot、Zhadan、PeerPen 等原名、作者和 DOI。扩展词 communication flexibility、perspective getting、self explanation、alternative strategies、support strategy selection、intent diversity、interpersonal coaching。交叉 CHI、CSCW、TOCHI、IUI、DIS、CUI、ACL、EMNLP、AIED、教育与传播。通用搜索、arXiv、ACL Anthology、作者页、出版页及 OpenAlex，并非对各数据库的穷尽系统综述。
2. 依据已有多策略和对话行为工作，先用小规模共享分数，把目标兼容和重复分开。锁定私有材料及评分摘要。原始顺序失败，反序后增益消失。看过 Qwen 后增加一对一选项基线，复用旧题。引入另一模型家族并完成相同流程。
3. 直接竞争证据 SocialCoach v2、Smart Reply、SimSR 削弱独特性。三个模型在显式配对均未稳定超过简单规则，事后删掉通用立场分又反转。停止扩题、训练和加大调用。修订 SRC 稿，原型保留为对照工具。未开始下一轮。保留输入和失败运行在本机，不将各次运行视作受试者。
4. 16 篇种子 OpenAlex 单篇记录匹配，筛选引用元数据使用 cites / cited_by 各取首 50。公开 IP 免费共享配额耗尽返回 429，仅 T1 两方向列表完整返回。用种子间 ID 交叉与作者稿引用补查。T1 的前向 HomePeace 出现版本冲突，选 v3。ASIDE PDF 先报错，改用本机取得 arXiv 作者稿。T8 全文未取得。记录方法覆盖而非虚报全部精读。
5. 20 篇整稿按关键段阅读，PDF 索引见下。查重基于实际接触的文件与页面，不把 69 条候选当成 69 篇已读。对话中私人资料和另行的交友研究独立留本机。

### 公开检索批次

每项标示检索分组和首条入口，可能是无关命中。仅 nearest.md、catalog.md、edges.md 采用的条目支持文中判断。检索页相对日期不作发表日。未保留第三方全文及网页原文到仓库。

- w0 指定原稿 · 检索线索 <https://arxiv.org/pdf/2407.17760>
- w1 指定原稿 · 检索线索 <https://arxiv.org/pdf/2604.05382>
- w2 指定原稿 · 直连失败 <https://arxiv.org/pdf/2608.05690>
- w3 指定原稿 · 检索线索 <https://arxiv.org/pdf/2604.23942>
- w4 指定原稿 · 检索线索 <https://arxiv.org/pdf/2609.01588>
- w5 指定原稿 · 检索线索 <https://arxiv.org/pdf/2609.14886>
- w6 指定原稿 · 检索线索 <https://aclanthology.org/2024.acl-long.47.pdf>
- w7 指定原稿 · 检索线索 <https://aclanthology.org/2023.findings-emnlp.884.pdf>
- p0 出版及政策 · 检索线索 <https://arxiv.org/abs/2608.05690>
- p1 出版及政策 · 检索线索 <https://youralien.github.io/files/louie2026CanLlmUpskillCounselors.pdf>
- p2 出版及政策 · 直连失败 <https://research.tilburguniversity.edu/files/116336522/_I_get_u_._People_correctly_interpret_the_tone_of_text_messages_and_emails_-_Pollmann_and_Roos.pdf>
- p3 出版及政策 · 检索线索 <https://pubmed.ncbi.nlm.nih.gov/29620401/>
- p4 出版及政策 · 直连失败 <https://pmc.ncbi.nlm.nih.gov/articles/PMC2242675/>
- p5 出版及政策 · 检索线索 <https://chi2027.acm.org/authors/student-research-competition/>
- p6 出版及政策 · 检索线索 <https://api-docs.deepseek.com/quick_start/pricing/>
- q0 系统与实证 · 检索线索 <https://wccftech.com/this-russian-used-openais-gpt-4-to-find-the-perfect-date-on-tinder/>
- q1 系统与实证 · 检索线索 <https://hcirxiv.org/2026.chi.1507/>
- q2 系统与实证 · 检索线索 <https://dohyojin.github.io/assets/pdf/cscw22.pdf#page=2>
- q3 系统与实证 · 检索线索 <https://www.sciencedirect.com/science/article/pii/S2451958825001046>
- q5 系统与实证 · 检索线索 <https://api-docs.deepseek.com/quick_start/pricing/>
- s0 系统产品和策略 · 检索线索 <https://datebot.app/>
- s1 系统产品和策略 · 检索线索 <https://borowiecki.dev/pdf/2608.05690#page=2>
- s2 系统产品和策略 · 检索线索 <https://aclanthology.org/2026.findings-aacl.54.pdf#page=4>
- s3 系统产品和策略 · 检索线索 <https://www.pearson.com/en-au/media/2503556/9781488620782.pdf#page=25>
- s7 系统产品和策略 · 检索线索 <https://pubmed.ncbi.nlm.nih.gov/18199841/>
- s8 系统产品和策略 · 检索线索 <https://github.com/wildmlll/datingbot>
- l0 理论与反证 · 检索线索 <https://www.tandfonline.com/doi/abs/10.1080/10417949409372934>
- l1 理论与反证 · 检索线索 <https://aclanthology.org/2024.acl-long.813/>
- l2 理论与反证 · 检索线索 <https://scholars.uky.edu/en/publications/how-do-contrasting-cases-and-self-explanation-promote-learning-ev/>
- l3 理论与反证 · 检索线索 <https://nicholasepley.com/publications>
- l4 理论与反证 · 检索线索 <https://rukhshan23.github.io/twips.pdf#page=1>
- l5 理论与反证 · 检索线索 <https://faculty.washington.edu/alexisr/aimc.pdf#page=13>
- l6 理论与反证 · 检索线索 <https://stevenpinker.com/files/pinker/files/pnas_logic_of_indirect_speech.pdf#page=1>
- l7 理论与反证 · 无命中
- l8 理论与反证 · 检索线索 <https://aclanthology.org/2025.emnlp-main.232/>
- v0 后续版本 · 无命中
- v1 后续版本 · 检索线索 <https://pith.science/paper/2604.05382>
- v2 后续版本 · 检索线索 <https://deepmind.google/research/publications/265605/>
- v3 后续版本 · 检索线索 <https://rt.cindy.cat/index.php?q=aHR0cHM6Ly9hcnhpdi5vcmcvc2VhcmNoL2NzP3NlYXJjaHR5cGU9YXV0aG9yJnF1ZXJ5PUdvbmclMkMrUw>
- v4 后续版本 · 检索线索 <https://dl.eusset.eu/items/6f91f796-4c2d-4d48-9998-61204239bb70>
- v5 后续版本 · 检索线索 <https://rukhshan23.github.io/twips.pdf#page=1>
- v6 后续版本 · 检索线索 <https://www.sciencedirect.com/science/article/pii/S2451958825001046>
- v7 后续版本 · 检索线索 <https://aclanthology.org/2024.acl-long.47/>
- v8 后续版本 · 检索线索 <https://hcirxiv.org/2026.uist.38/>
- r0 全文入口 · 检索线索 <https://aclanthology.org/2024.acl-long.813.pdf>
- r1 全文入口 · 检索线索 <https://arxiv.org/pdf/2604.17972>
- r2 全文入口 · 检索线索 <https://aclanthology.org/2025.findings-emnlp.831.pdf>
- r3 全文入口 · 检索线索 <https://aclanthology.org/2025.emnlp-main.232.pdf>
- r4 全文入口 · 直连失败 <https://borowiecki.dev/pdf/2608.05690>
- r5 全文入口 · 直连失败 <https://faculty.washington.edu/alexisr/aimc.pdf>
- r6 全文入口 · 检索线索 <https://aclanthology.org/2021.acl-long.269.pdf>
- r7 全文入口 · 检索线索 <https://api-docs.deepseek.com/api/create-chat-completion>
- r8 全文入口 · 检索线索 <https://rukhshan23.github.io/twips.pdf>
- z4 系统核查 · 检索线索 <https://arxiv.org/abs/2612.02335>
- z5 系统核查 · 检索线索 <https://aclanthology.org/volumes/2024.naacl-long/>
- z6 系统核查 · 检索线索 <https://github.com/arg-tech/aif-arg-datasets>
- z7 系统核查 · 检索线索 <https://vc.ru/id1420365/816316-napisal-diplom-s-chatgpt-i-prodolzhaet-razvivatsya-s-neirosetyami>
- c0 原文核验 · 检索线索 <https://www.microsoft.com/en-us/research/publication/guidelines-for-human-ai-interaction/>
- c1 原文核验 · 检索线索 <https://hcirxiv.org/2026.chi.1238/>
- c2 原文核验 · 检索线索 <https://hcirxiv.org/2026.chi-ea.834/>
- c3 原文核验 · 检索线索 <https://link.springer.com/article/10.1186/s12909-024-05698-3>
- c4 原文核验 · 检索线索 <https://aclanthology.org/2024.acl-long.47/>
- c5 原文核验 · 检索线索 <https://aclanthology.org/2023.findings-emnlp.884/>
- c6 原文核验 · 检索线索 <https://aclanthology.org/2024.acl-long.813/>
- c7 原文核验 · 检索线索 <https://aclanthology.org/2025.emnlp-main.232/>
- c8 原文核验 · 检索线索 <https://aclanthology.org/2025.findings-emnlp.831/>
- c9 原文核验 · 检索线索 <https://arxiv.org/abs/2612.02335>
- c10 原文核验 · 检索线索 <https://arxiv.org/abs/2604.17972>
- c12 原文核验 · 检索线索 <https://datebot.app/faq>
- a0 策略与替代工作 · 检索线索 <https://www.sciencedirect.com/science/article/pii/S187705092503251X>
- a1 策略与替代工作 · 检索线索 <https://github.com/GeminiLight/SocialCoach/blob/main/README.en.md>
- a2 策略与替代工作 · 检索线索 <https://aclanthology.org/2021.acl-long.269.pdf#page=3>
- a3 策略与替代工作 · 检索线索 <https://aclanthology.org/2025.emnlp-main.232.pdf#page=4>
- a4 策略与替代工作 · 检索线索 <https://cscw.acm.org/2018/program/toc.html>
- a5 策略与替代工作 · 检索线索 <https://journals.rudn.ru/psychology-pedagogics/article/view/46372/en_US>
- a6 策略与替代工作 · 检索线索 <https://www.sigweb.hosting.acm.org/toc/websci15.html>
- h0 作者与系统 · 检索线索 <https://github.com/GeminiLight/SocialCoach/blob/main/README.en.md>
- h1 作者与系统 · 检索线索 <https://tianfu.wang/SocialCoach/en/>
- h2 作者与系统 · 检索线索 <https://arxiv.org/pdf/2404.04204>
- h3 作者与系统 · 检索线索 <https://aclanthology.org/2026.findings-aacl.76/>
- h4 作者与系统 · 检索线索 <https://emtseng.me/assets/Tseng-Liang-2026-CHI_AI-relationship-advice_author.pdf#page=14>
- h5 作者与系统 · 直连失败 <https://dl.eusset.eu/items/6f91f796-4c2d-4d48-9998-61204239bb70>
- b0 智能回复与教练 · 检索线索 <https://arxiv.org/abs/2606.04155>
- b1 智能回复与教练 · 检索线索 <https://www.cs.ubc.ca/~conati/522/532b-2019/papers/SmartReplyKDD2016.pdf#page=1>
- b2 智能回复与教练 · 检索线索 <https://blog.acolyer.org/2016/11/24/smart-reply-automated-response-suggestion-for-email/>
- b3 智能回复与教练 · 检索线索 <https://aclanthology.org/2023.acl-long.672/>
- b4 智能回复与教练 · 检索线索 <https://apps.apple.com/us/app/rizz-ai-dating-coach-texting/id6758147737>
- m0 原文版本 · 检索线索 <https://arxiv.org/pdf/2606.04155>
- m1 原文版本 · 检索线索 <https://arxiv.org/abs/2606.04155>
- m2 原文版本 · 检索线索 <https://aclanthology.org/2023.acl-long.672.pdf>
- m3 原文版本 · 检索线索 <https://arxiv.org/pdf/1606.04870>
- m4 原文版本 · 检索线索 <https://aclanthology.org/2023.acl-long.672/>
- m5 原文版本 · 检索线索 <https://arxiv.org/abs/2404.04204>
- t0 理论补查 · 检索线索 <https://plato.stanford.edu/entries/speech-acts/>
- t1 理论补查 · 检索线索 <https://www.sciencedirect.com/science/article/pii/0010028583900026>
- t2 理论补查 · 检索线索 <https://pubmed.ncbi.nlm.nih.gov/29620401/>
- t3 理论补查 · 检索线索 <https://nces.ed.gov/pubs2005/2005832.pdf#page=84>

### 原稿核验凭据（页数与文件 SHA256）

- T0 · 18 页 · b721d2eb3f324dde47ee33bc216b4b53578804864d0f776c7351672d7f6ba0ef
- T1 · 34 页 · 37afadf3db74cda09554d06f04125a161a70524738f3ce840e378571ff9442d0
- T2 · 17 页 · 037a840cf4b46aad601704ae429047b89995a6a21000c50c907c2f4338a30f65
- T3 · 12 页 · 833a3f479753715fecd3c78f00fe2add7bcbe396cdc277fc2ded9f81458e450e
- T4 · 30 页 · d55e6315b6830adf027d74ee398a0f3d18db9c8375da056b12531c72581fbc09
- T5 · 29 页 · b528599964af9c1da7e82945d11d162c4a5bb920197a3b3a6b23d8e58ee7928f
- T6 · 31 页 · 05d0e0254eceae30e21621025059d8b0bb81a875679c3c22b2d6791a8e3b935a
- T7 · 18 页 · a426143694feb12e342cc659854fd3ffc2433ce4238214afde583b4ac8f8f123
- T11 · 31 页 · 6b503d14624a3d6aeff3d1f64cf754c74f6b808f60e58eb7de3fd904973aa80d
- T20 · 22 页 · d1e9695c4ed5633d347689a454ecce4479e578e13908b96104efc632979983bc
- T17 · 30 页 · 99b1b939c0476c98f281b8f63a540f6fa45782ec91c5d3572bccc19e7fc8057c
- T18 · 21 页 · cf6f59780440c187a3fdc91b06b05e4f35cb0bc65dbfa035f12aa33b8d4d341b
- T19 · 17 页 · e90e679128bfe2ea7dbf4d7977523fc83eb0cdc939fb7142868f4cd2d130a841
- T16 · 15 页 · 673cdbeb992ecd535bbb5b7b598b5ab16e8c130d517a66b8e19cb479cb5cbbdc
- T15 · 19 页 · 32c032e88d5400019d309067735c1b11717ae80ad33b02bd594beb152037da1d
- T22 · 16 页 · e84b8a0e90e1b7f5d74d03c9ef4fca3c7a0d3f0684d19c2691d770ccd27dbbb2
- T24 · 14 页 · cf7ed065a904d62af1f62ff2ca8bc6f2a7476289709be56696b488f5312483a8
- T23 · 10 页 · 24e36f8bbfd63c7ccee2c7b0228c01825675bd6c30815f45cffeface9dd56442
- T25 · 19 页 · c49191ff4d47c5a4a9649c338db1cdfce82a852a96a59a732756799a92139cb0
- T26 · 16 页 · 4d8af9520a33416ad96451575fd1b66f7644705ca7ae300ee3aa6fc9eb7ec689
