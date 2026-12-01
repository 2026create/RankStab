# 判据有效性：蜕变关系检查

基线判定（应与 verdicts.csv 一致）：

- ppocr-v6 / cnocr：gap 0.0616，margin 0.0439，逆序 0，区间重叠 True → **TIE**
- cnocr / easyocr：gap 0.1020，margin 0.0763，逆序 0，区间重叠 True → **TIE**
- easyocr / windows_ocr：gap 0.3307，margin 0.1891，逆序 2，区间重叠 False → **FRAGILE**

## 关系

- M1 全体分数 +0.5：通过
- M2 全体分数 ×0.5：通过
- M2 全体分数 ×2.0：通过
- M3 删掉末位 windows_ocr：通过
- M4 加噪稳定性（统计）：通过
- M5 复制拼接（语料 CER 不变）：通过
- M6 模型输入顺序打乱：通过

## 加噪

- ε=0.005，200 次，标签变化 0 次；分对：{'ppocr-v6/cnocr': 0, 'cnocr/easyocr': 0, 'easyocr/windows_ocr': 0}
- ε=0.01，200 次，标签变化 0 次；分对：{'ppocr-v6/cnocr': 0, 'cnocr/easyocr': 0, 'easyocr/windows_ocr': 0}
- ε=0.02，200 次，标签变化 0 次；分对：{'ppocr-v6/cnocr': 0, 'cnocr/easyocr': 0, 'easyocr/windows_ocr': 0}
