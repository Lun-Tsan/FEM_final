# FEM_final

在 Lamb 波平板上比較有限元素求解器：用 COMSOL 6.4 比較顯式、隱式與 matrix-free 幾種配置的計算時間、記憶體與準確度。

## 從哪裡開始看

- `result_tmp.md`：白話版的目前結果、問題與下一步，先看這份。
- `lamb_solver_compare/REVIEW_RESPONSE.md`：對外部審查的逐項回覆、目前結論、下一步實驗與預估時間。
- `lamb_solver_compare/results_v2/ANALYSIS.md`：分析全文，英文。
- `lamb_solver_compare/results_v2/`：所有表格與圖；`METRICS.md` 說明每個欄位。

## 資料夾

| 路徑 | 內容 |
| --- | --- |
| `src/` | COMSOL Java 模型模板，2D 與 3D |
| `run_case.ps1`、`sweep_*.ps1`、`overnight.ps1` | 執行單一案例與批次掃描 |
| `runs/` | 每個案例的原始紀錄：stdout.txt、batch.log、runner.json、產生的 Java 原始檔 |
| `collect.py`、`analyze.py`、`dispersion.py` | 收集、驗證與分析 |
| `results_v2/` | 目前的分析輸出 |
| `results/` | 舊版輸出，已被 results_v2 取代，只為對照外部審查保留 |
| `legacy_v1/` | 外部審查時的舊版分析程式 |
| `review/` | 外部審查報告與它的檢查腳本 |
| `phase2_drafts/` | 下一階段的程式草稿，尚未審查，不可直接使用 |

案例名稱：沒有前綴是 2D 有缺口板，`p_` 是 2D 無缺口板，`d3_` 是 3D 半模型，`thr_` 是平行擴展測試。例如 `p_direct_h250_dt31p25` 是無缺口板、MUMPS 直接解、元素大小 250 µm、時間步 31.25 ns。

## 重現分析

需要 Python 3、numpy、matplotlib。在 `lamb_solver_compare/` 裡執行：

```
python collect.py
python analyze.py
python dispersion.py
```

輸出寫到 `results_v2/`。重新執行模擬需要 COMSOL 6.4，並依安裝位置修改 `run_case.ps1` 裡的路徑。

## 說明

- 上傳的日誌與 Java 原始檔裡，本機帳號名稱換成 `<user>`，電腦名稱換成 `<pc>`。分析結果不受影響，已用這份副本重新收集比對過。
- 編譯產生的 `.class` 檔沒有上傳，可用 COMSOL 的 comsolcompile 重新產生。
