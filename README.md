# RankStab 文档解析评分协议敏感性评测

2026-11-27 输入审计修订版采用 OmniDocBench 筛选的 200 页、四套本地配置和 18 组协议。参考组显式固定为 whole/P0，bootstrap 2000 次，按 167 个已知文档或页面单元重采样。参考组三个相邻模型对中，2 对 STABLE、1 对 FRAGILE、0 对 TIE：前两对在 18 组协议内未翻转且 margin 均大于 1（2.490 / 1.385），第三对 margin 0.906 且有 2 组实测逆序。唯一逆序来自 EasyOCR / Windows OCR 的 P5 换位，共 1 对、2 条记录（whole/P5 −0.0059、para_merge/P5 −0.0342）。

四套本地输出为 PP-OCR v6、CnOCR、EasyOCR、Windows OCR。CnOCR 使用 PP-OCR v6 检测器与 DenseNet-GRU 识别器。Docling、Tensorlake 两份公开保存输出经输入审计后降级为案例，不进入主判定：Docling 在 142 页简中上 0 页可用（6 页空、136 页非空但零汉字）；Tensorlake 总输出约为真值的 2.66 倍。200 页包含原回归集 38 页和新增 162 页，88 页的原始文档归属仍无法完全确认。完整 50 页历史回归集另行保存。

参考组（whole/P0）的固定分母 CER 依次为 0.4032、0.4649、0.5669、0.8976，对应 PP-OCR v6、CnOCR、EasyOCR、Windows OCR。

只保留整页切分的 6 组对照给出 margin 14.2275 / 6.5702 / 0.9826，标签 STABLE / STABLE / FRAGILE；同一批数据的「跨度之和」旧口径 0.9574 / 1.2429 / 0.7652 只作参考量保留。旧六配置结果（含 Docling、Tensorlake）保留为历史对照，不再作为主结论。

判定口径：margin = gap ÷ **配对跨度**（各参与组上分差偏离参考组 gap 的最大绝对值），严格大于 1 才是已测协议内不翻转的充分条件；TIE 按**配对分差区间是否含 0**判定；可区分但 margin ≤ 1 的对归入 FRAGILE（未观测到逆序时原因记 `insufficient_margin`，不称稳）。原「gap ÷ (span_a+span_b)」保留为 `margin_worst`，是最坏情况界，不参与判定。

## 与同类工作的关系

排行榜排名不稳定不是本项目首创。2026 年已有工作系统审计此事，最接近的是 **RankShift**（arXiv 2611.10679，预印本）：它以 OmniDocBench 为案例，用 Kendall's τ 量化 16 个模型在「数据构成 / 匹配策略 / 评分指标」变化下的排名不稳，报告区域级匹配下 τ 均值约 0.33、最低 0.23。

差异在于：RankShift 回答「这个榜整体稳不稳」（群体相关系数），本项目回答「这一对相邻名次能不能引用」（`margin` 充分条件 + `STABLE` / `FRAGILE` / `TIE` 三态标签 + 可复算 CLI），自变量是归一化档位 × 切分粒度。两条独立路径的主要风险源都指向**块边界与配对方式**，可互相印证。完整对照与禁止声称见 `SPEC.md` 4.7。

## 运行

评分核心使用 Python 标准库，支持 Python 3.10 及以上。以下命令从 02_code 目录执行。

```powershell
python tools/audit_inputs.py --gt data/validation200/gt --models data/validation200/models_out --out ./out/input_audit
python run.py --gt data/validation200/gt --models data/validation200/models_out --select-models ppocr-v6,cnocr,easyocr,windows_ocr --ref-seg whole --boot 2000 --seed 20260921 --cluster-field bootstrap_cluster --max-edit-cells 16000000 --out ./out/validation200_local4
python run.py --gt data/validation200/gt --models data/validation200/models_out --select-models ppocr-v6,cnocr,easyocr,windows_ocr --seg-modes whole --ref-seg whole --boot 2000 --seed 20260921 --cluster-field bootstrap_cluster --max-edit-cells 16000000 --out ./out/validation200_local4_whole6
python -m pip install -r requirements-test.txt
python tests/run_suite.py
python verify.py
python tools/metamorphic_checks.py --noise-trials 200
python tools/threshold_sweep.py
python tools/reference_sensitivity.py
```

输入真值目录包含 index.json 和每个样本的 Markdown，模型目录按模型名和样本编号组织。缺失预测按空文本计分，并登记 meta.json。默认拒绝覆盖非空结果目录，--force 在新结果全部生成成功后执行替换。

## 网页工作台与演示页

- `workbench.html`：单文件离线工作台（原生 JavaScript，无外部依赖，断网可用，数据不上传）。内置 200 页数据可直接查看 18 组热力图与逐对判定（与 `out/validation200_local4/verdicts.csv` 一致）；导入真值与模型输出后可在浏览器内得到同样的矩阵、波动定位与导出报告（单次最多 60 页）。在线同版：https://37o339zb4rewmt97372.traesite.cn （2026-12-19 已更新三态版，与本地文件 MD5 一致）。现场导入用测试数据：`05_提交材料/巡展测试数据/`（OmniDocBench 公开页 60 页 × 4 套 OCR）。
- `index.html`：七站巡展演示页（纯静态单文件，离线可打开）。

## 输出

- scores.csv 保存语料级 CER、S/D/I 和重采样区间。
- sample_scores.csv 保存每个样本在每个模型和协议下的误差统计。
- rank_matrix.csv 保存各协议的模型顺序。
- verdicts.csv 保存参考组相邻对的 gap、配对跨度、margin、最坏界、标签、判定原因、配对区间与最小配对分差。
- pair_protocol_details.csv 保存逐协议 B−A 分差和相对参考组的方向。
- stability.csv、protocol_curve.csv、meta.json 和离线 report.html 保存摘要、参考切分曲线、运行参数及复算命令。

STABLE 的充分条件限于已测且包含参考组的有限协议集合，margin 必须严格大于 1（等号只能推出不更差，允许追平）。margin ≤ 1 时判 FRAGILE：观测到逆序记 `observed_reversal`，未观测到逆序但余量不足记 `insufficient_margin`（余量不足，也不称翻）。TIE 按参考组配对分差区间是否含 0 给出，不是等效性检验。最小配对分差独立显示是否实际逆序。每种切分内固定 P0 参考长度，上游匈牙利指派与本项目单调配对的差异已另行受控测试。

## 验证和材料

147 条回归断言、86 项自动化测试全部通过。四个评分核心文件（metrics / segmatch / runner / protocol）加权行覆盖率 96.66%，分支覆盖率 94.48%（268/284）。10 项指定故障注入均被断言发现。外部 50 页执行 226 项官方文本事实与顺序检查，结果按选中检查微平均。

判定层另有独立验证：60 对已知标签合成样本（STABLE / FRAGILE / TIE 各 20 对）的混淆矩阵 3×3 全中对角线，准确率 1.0；9 条变形测试全部通过（3 条流程级：交换对称 A/B 互换后标签与翻转组数一致、幂等性同输入同参数字节一致、档位顺序无关；6 条分数级：平移 / 尺度 / 删末位 / 加噪 / 复制拼接 / 乱序）。该验证直接跑在四配置主判定产物上，阈值与参考档位敏感性分别见 `out/metamorphic/threshold_sweep_local4.csv` 与 `out/reference_sensitivity/`。阈值扫描与新口径的单调性见 `out/metamorphic/threshold_sweep_local4.csv`（1.0 是唯一既不含已翻对、也不多判稳的门槛；调大只会把可判稳的对推向 FRAGILE）。参考协议敏感性见 `out/reference_sensitivity/`。证据在 `evidence/20261123_判定层验证/`。

主结果位于 `out/validation200_local4/`，整页六组对照位于 `out/validation200_local4_whole6/`，输入审计位于 `out/input_audit/`；旧六配置结果保留在 `out/validation200/`，只作历史对照。测试与判定层验证证据位于 `evidence/`，输入文本位于 `data/validation200/`（200 页真值 + 六套输出，仅文本，原图不入库，来源与许可见 03_data 的来源核对记录）。答辩 PPT、应用方案与展板等参赛材料在项目目录 09_国赛 与 05_提交材料，操作记录与回退快照在 06_日志。当前边界包括筛选子集、未知文档归属、公开输出版本、行优先排序、多栏完整解析、真实用户试用与第三方独立复核。
