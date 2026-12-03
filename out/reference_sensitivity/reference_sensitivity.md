# 参考协议敏感性（不含 TIE 判据）

参考切分：whole；参考档位：P0 → P1 → P2 → P3 → P4 → P5

同一对模型在不同参考档位下是否为相邻对、以及对应标签：

| 名次对 | P0 | P1 | P2 | P3 | P4 | P5 |
|---|---|---|---|---|---|---|
| cnocr / ppocr-v6 | STABLE | STABLE | STABLE | STABLE | STABLE | STABLE |
| cnocr / easyocr | STABLE | STABLE | STABLE | STABLE | STABLE | 非相邻 |
| easyocr / windows_ocr | FRAGILE | FRAGILE | FRAGILE | FRAGILE | FRAGILE | FRAGILE |
| cnocr / windows_ocr | 非相邻 | 非相邻 | 非相邻 | 非相邻 | 非相邻 | UNDETERMINED |

标签随参考档位变化的相邻对：2 / 4

- cnocr / easyocr：P0=STABLE，P1=STABLE，P2=STABLE，P3=STABLE，P4=STABLE，P5=非相邻
- cnocr / windows_ocr：P0=非相邻，P1=非相邻，P2=非相邻，P3=非相邻，P4=非相邻，P5=UNDETERMINED
