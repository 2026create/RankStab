# 输入审计摘要

这一步发生在评分之前，只回答「这个输出能不能被当作该模型的中文解析结果来比较」。
它不评价模型能力，也不产出排名。

## 判据

- `zero_cjk_on_cjk_page`：中文或中英混排页上，输出非空但汉字符数为 0。
- `over_2x`：输出字符数超过真值 2 倍，且真值不少于 50 字。
- `narration_like`：中文页输出出现英文图片描述、翻译或英文占比过半。
- `cjk_usable`：中文页中，非空、未缺文件、且含至少一个汉字的页数。

## 汇总

| 模型 | 中文/混排页 | 中文页可用 | 空输出 | 零汉字 | 超长2倍 | 叙述式 | 总输出/真值 | 结论 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| cnocr | 168 | 168 | 0 | 0 | 4 | 0 | 1.07× | usable_for_comparison |
| docling_public | 168 | 0 | 8 | 161 | 6 | 0 | 0.54× | unusable_on_cjk |
| easyocr | 168 | 168 | 0 | 0 | 4 | 0 | 1.02× | usable_for_comparison |
| ppocr-v6 | 168 | 168 | 0 | 0 | 4 | 0 | 1.08× | usable_for_comparison |
| tensorlake_public | 168 | 168 | 0 | 0 | 70 | 24 | 2.66× | overlong_contaminated |
| windows_ocr | 168 | 153 | 0 | 15 | 28 | 0 | 1.37× | usable_for_comparison |

### 简中页单独看

| 模型 | 简中页 | 可用 | 空输出 | 非空但零汉字 |
|---|---:|---:|---:|---:|
| cnocr | 142 | 142 | 0 | 0 |
| docling_public | 142 | 0 | 6 | 136 |
| easyocr | 142 | 142 | 0 | 0 |
| ppocr-v6 | 142 | 142 | 0 | 0 |
| tensorlake_public | 142 | 142 | 0 | 0 |
| windows_ocr | 142 | 138 | 0 | 4 |

## 读法

`unusable_on_cjk` 表示该输出在中文页上无法作为中文解析结果使用：不是「识别得差」，而是没有进入可比较的状态。`overlong_contaminated` 表示输出混入了页面之外的生成内容，字符错误率会被插入项主导。这两类输出可以保留为「输入审计案例」，但不应进入「引擎中文能力排名」的主判定。

复跑命令：

```bash
python tools/audit_inputs.py --gt D:/20260920/2026-09-20-21-18-38/2026-09-20-21-18-38/02_code/data/validation200/gt --models D:/20260920/2026-09-20-21-18-38/2026-09-20-21-18-38/02_code/data/validation200/models_out --out D:/20260920/2026-09-20-21-18-38/2026-09-20-21-18-38/02_code/out/input_audit
```
