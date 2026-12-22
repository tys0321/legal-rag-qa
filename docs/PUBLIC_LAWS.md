# P4 公开法条选编与检索评测

当前选编收录 17 份文件中的 530 条原文，含[《中华人民共和国社会保险法》](https://jiangsu.chinatax.gov.cn/art/2018/12/29/art_23636_1723.html)的 9 条增补条文。来源、范围和内容摘要见[选编清单](../configs/public_laws.json)。选编按七个场景取材，省略了范围以外的条款。默认服务未切换，原有索引和业务数据保留。

## 效力记录和复核

2026-12-19 在[国家法律法规数据库](https://flk.npc.gov.cn/)核对了上述 17 份文件的有效版本。按条号比对官方 DOCX 后，530 条选编与下载件一致。比对忽略排版空白、冒号和圆括号的全半角差异。运行时只匹配已固定摘要的选编文件及其中完整的条文，核验不会向外发送用户问题。现行版本是否适用于历史事项仍取决于案件时间及过渡规定。

1. 在官方库逐项查看同名不同版本的状态、公布日期、施行日期和修改决定，按有效版本下载 DOCX。将下载件按完整法名命名为 `法名.docx`，放在知识库和仓库之外的单独目录。
2. 运行 `python scripts/public_laws.py check --dir data/public_laws --official-dir <下载目录>`。这一步只核对文本。文字不符时先复查范围和版本，不能沿用原有核验记录。
3. 在[核验记录](../configs/law_validity.json)中逐项记录官方详情页标识、文件分类、公布日、本版本施行日、页面状态、实际核验日期与选编文件 SHA-256。只有确认有效的版本能采用。发现失效或版本变化应立即撤下原记录并更新语料和索引。重启服务以载入新记录。
4. 复核周期暂定为 30 天，以北京时间计算。超过周期、条文不完整、摘要变化或记录缺失时不沿用核验结果。到期不会自动续期。历史咨询打开时重新检查来源，保留原回答和原有引用编号。

下表为增补前的历史评测。原有 16 份文件、521 条原文的目录仍可复核，但不提供新增条文。升级时在空路径分别执行 `python scripts/public_laws.py fetch --dir data/public_laws_v2` 和 `python scripts/public_laws.py index --dir data/public_laws_v2 --index-dir data/vector_public_v2`。同时将 `KB_SOURCE_DIR` 和 `VECTOR_STORE_DIR` 设为这两个新目录后重启服务。只切换索引会导致引用校验无法核对新增条文。

## 效果与不足

[逐题排名](benchmarks/p4-articles.json)按[开发题目标](../configs/article_targets.json)和[口语题目标](../configs/article_paraphrases.json)计算。每道题只要命中任一组完整的法名和条号即计一次。覆盖表示索引里有目标条文。检索排名与答案引用位置各自从 1 开始，空值代表未命中。

| 题组与语料 | 覆盖 | 首条命中 | 前三命中 | 前六命中 | 回答带引用 | 回答引用目标条文 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 原 35 题，P3 演示库 | 21 | 15 | 18 | 21 | 16 | 6 |
| 原 35 题，P4 选编 | 35 | 31 | 35 | 35 | 15 | 12 |
| 新增口语改写 14 题，P4 选编 | 14 | 6 | 9 | 11 | 未采集 | 未采集 |

- 本轮同时改变语料与排序。原题参与开发，预设目标也未经独立法律专业评审。数据只能衡量指定依据的出现情况，不能据此估计法律意见正确率。
- 在原题上，`traffic-01`、`traffic-05`、`consumer-05`、`admin-01` 的目标都排第二。旧版仅看法名的评测首条 31/35（88.57%），低于 90% 门槛，前三和前八均 35/35。保留原门槛。
- 口语题在排序调试结束后编写，与原题存在主题重叠。调休、预付理发卡、格式条款三题的目标未进前六。两组新库检索的前六条中分别有 35/35、13/14 题出现向量匹配，均无词面兜底。
- 本机 Ollama `deepseek-r1:8b` 采集了 52 条回答。原 35 题中有 20 题未通过依据检查。另测的 14 道模拟场景题有 2 题带引用、11 题无法核实、1 题未命中，三道具名条文对照题都带引用。场景题和口语检索题是两套独立题目。逐字摘录已核对，适用条件和结论仍需[双人审核](ANSWER_REVIEW.md)。
- 下一步优先分析已召回目标却未能引用的原因。区分上下文缺失、生成内容偏离、摘录定位失败和合理拒答，另建一批未参与开发的口语题验证。保留引用校验。

## 本机复现

从仓库根目录运行，使用已安装依赖的项目 Python。建索引与查询需要[本地嵌入模型](DEPLOY.md)。已有选编和索引时直接执行 `check` 和 `query`。

```powershell
python scripts/public_laws.py check
python scripts/public_laws.py query --index-dir data/vector_public_v1 --question "离婚后，孩子归谁直接抚养？"
```

新环境需先下载选编并建立独立索引。仅 `fetch` 访问来源网站。选编与索引文件均在本地生成，命令不会覆盖已有目录。

```powershell
python scripts/public_laws.py fetch
python scripts/public_laws.py check
python scripts/public_laws.py index --index-dir data/vector_public_v1
```

在新开的 PowerShell 中同时指定两个目录，下面的环境变量只对该会话及其子进程生效。要用选编测试 API，可在同一会话按[部署说明](DEPLOY.md)启动。更换语料时同时更换两个路径，避免混用不同来源。

```powershell
$env:KB_SOURCE_DIR = (Resolve-Path data/public_laws).Path
$env:VECTOR_STORE_DIR = (Resolve-Path data/vector_public_v1).Path
$env:HF_HUB_OFFLINE = '1'
$env:RERANK_MODE = 'heuristic'
python scripts/eval_article_targets.py --out data/logs/my-items.json
python scripts/eval_article_targets.py --paraphrases --out data/logs/my-spoken.json
```

要复核生成结果，预先启动本机 Ollama 并准备对应模型。采集会重新建立临时索引。输出使用新文件名。

```powershell
python scripts/review_answers.py capture --public --ollama deepseek-r1:8b --common --out data/logs/my-public.json
python scripts/eval_article_targets.py --answers data/logs/my-public.json --out data/logs/my-citations.json
python scripts/review_answers.py prepare --input data/logs/my-public.json --out data/logs/my-public.html
```

## 维护规则

1. 抓取程序验证原文编号、选编内容的 SHA-256 和目录文件集合。来源变化时停下复核，核对发布机关、修订记录、条号与上下文后再更新清单并另建索引。查询前逐条比对索引与选编正文。
2. [主题词表](../configs/article_topics.json)覆盖 147 条。法名、条号和正文摘要全部匹配时才加入向量和关键词检索。候选中有经核对的标注时使用短语重排，整批均无标注时沿用原打分。主题词不写入引文。修改主题词后需要重建索引并重启服务。
3. 自定义知识库目录为空时，词面检索不再自动混入演示资料。效力识别已修正正文中“予以撤销”导致整份文件被排除的问题。旧索引中已写入的标签需重新入库后更新。
4. 26,371 个重复片段的[容量复测](benchmarks/p4-search.json)通过原有返回摘要校验。四并发 P95 为 16.12 毫秒，70/70 次查询在前四条含向量匹配。该负载只测原有演示语料的兼容性和检索性能。

## 选编来源

数字为纳入索引的条号，区间含首尾。各链接指向采集时引用的公开页面。

| 来源页面 | 分类 | 选用条号 |
| --- | --- | --- |
| [中华人民共和国民法典](https://www.court.gov.cn/zixun/xiangqing/233181.html) | 法律 | 143、148、153、157、179、186、188、235、240、271-287、311、464-469、490-498、506、509-511、525-528、533、557-567、577-594、604、610、615-623、633、703-734、937-950、1040-1092、1165-1187、1208-1217 |
| [住房租赁条例](https://www.mohurd.gov.cn/gongkai/fdzdgknr/zfhcxjsbwj/gkzhudongfalvfagui/gkzhudongfagui/art/2025/art_023ede16314441768380b60c7344be90.html) | 行政法规 | 2、7-16 |
| [中华人民共和国劳动合同法](https://guangdong.chinatax.gov.cn/gdsw/zjfg/2026-05/26/content_6adf2e221b2c4b8a85960ef626a66103.shtml) | 法律 | 2-50、77-90 |
| [中华人民共和国劳动法](https://dghrss.dg.gov.cn/zcfg/ldgx/content/post_229014.html) | 法律 | 36-45、48-51、77-79、91 |
| [中华人民共和国劳动争议调解仲裁法](https://rsj.lf.gov.cn/ecdomain/fileHandle.do?action=read&infoChecked=0&objectID=20211203101217221) | 法律 | 2-6、21、27-29、43、47-50 |
| [工伤保险条例](https://www.court.gov.cn/shenpan/xiangqing/2182.html) | 行政法规 | 14-20、30-39、62、64 |
| [中华人民共和国消费者权益保护法](https://nync.ln.gov.cn/nync/index/lnsnyfzfwzx/zcfg/E881B0F5E554459297B7D07DA96041B0/index.shtml) | 法律 | 7-11、16-30、39-46、48-55 |
| [中华人民共和国电子商务法](https://www.sm.gov.cn/zw/ztzl/scjgzf/scgzhbz/202504/t20250417_2116006.htm) | 法律 | 9-11、14-20、37-39、49-52、58-63 |
| [中华人民共和国广告法](https://scjgj.quanzhou.gov.cn/xxgk/flfg/202208/t20220818_2764014.htm) | 法律 | 4、28、53、55-56 |
| [中华人民共和国反家庭暴力法](https://www.spp.gov.cn/zdgz/201512/t20151228_109929.shtml) | 法律 | 2、13-16、20、23-32 |
| [中华人民共和国道路交通安全法](https://jtyst.jl.gov.cn/zw_133208/zcfg/flfg/202208/t20220824_8549963.html) | 法律 | 22、26、38、47、62、70-77、99、101 |
| [最高人民法院关于审理人身损害赔偿案件适用法律若干问题的解释](https://www.court.gov.cn/fabu/xiangqing/357071.html) | 司法解释 | 1-17 |
| [中华人民共和国行政诉讼法](https://www.spp.gov.cn/spp/gyssshmhsh/201802/t20180207_440078.shtml) | 法律 | 2、12-15、25-26、34、38、44-51、70 |
| [中华人民共和国行政复议法](https://www.mee.gov.cn/home/ztbd/2022/sthjpf/fgbzjd/202309/t20230914_1040873.shtml) | 法律 | 2、11-12、19-27、30、62 |
| [中华人民共和国政府信息公开条例](https://www.nrta.gov.cn/art/2020/10/10/art_2083_53265.html) | 行政法规 | 13-16、27、29-31、33、36、51 |
| [中华人民共和国行政强制法](https://www.court.gov.cn/shenpan/xiangqing/3109.html) | 法律 | 2、8-10、17-19、34-43 |
