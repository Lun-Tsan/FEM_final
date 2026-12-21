# FEM_final

在 Lamb 波平板上比較有限元素求解器：用 COMSOL 6.4 比較顯式、隱式與 matrix-free 幾種配置的計算時間、記憶體與準確度。

## 從哪裡開始看

- `result_tmp.md`：白話版的目前結果、問題與下一步，先看這份。
- `lamb_solver_compare/session_1222/SESSION_1222.md`：12/22 補跑 21 筆的同日比較。1% 那格的三個主角和兩組新設定，在同一個早上交錯各跑三次。
- `lamb_solver_compare/results_v4/ANALYSIS.md`：分析全文，英文，含 Codex 的 11 筆和 12/22 的 21 筆。
- `lamb_solver_compare/results_v4/`：目前的所有表格與圖；`METRICS.md` 說明每個欄位。
- `lamb_solver_compare/final_project/EXPERIMENT_SUMMARY.md`：Codex 在 12/21 補跑 11 筆實驗後寫的總整理。寫在 12/22 補跑之前。
- `lamb_solver_compare/results_v3/CROSSCHECK.md`：Claude 用自己的分析程式重算 Codex 的數字，逐項對照，另外檢查誤差抵銷與新舊兩天的計時落差。
- `lamb_solver_compare/final_project/visuals/`：Codex 做的 2D 與 3D 波傳動畫，可直接放進投影片，用法寫在同資料夾的 `README.md`。
- `lamb_solver_compare/REVIEW_RESPONSE.md`：對外部審查的逐項回覆、目前結論、下一步實驗與預估時間。

## 資料夾

| 路徑 | 內容 |
| --- | --- |
| `src/` | COMSOL Java 模型模板，2D 與 3D |
| `run_case.ps1`、`sweep_*.ps1`、`overnight.ps1` | 執行單一案例與批次掃描 |
| `runs/` | 每個案例的原始紀錄：stdout.txt、batch.log、runner.json、產生的 Java 原始檔 |
| `collect.py`、`analyze.py`、`dispersion.py` | 收集、驗證與分析 |
| `crosscheck_codex.py` | 用 results_v3 重算 Codex 表格裡的數字並逐項對照 |
| `session_1222/` | 12/22 的 21 筆補跑：`run.ps1` 排程、`runs/` 原始紀錄、`summarize.py` 同日比較、`SESSION_1222.md` 結果 |
| `results_v4/` | 目前的分析輸出，含 Codex 的 11 筆和 12/22 的 21 筆 |
| `results_v3/` | 前一版分析輸出，不含 12/22 的 21 筆；`CROSSCHECK.md` 在這裡 |
| `results_v2/` | 前一版分析輸出，不含 Codex 的 11 筆；波速驗證 `fig_exp0_dispersion.png` 只在這裡 |
| `results/` | 舊版輸出，已被 results_v2 取代，只為對照外部審查保留 |
| `legacy_v1/` | 外部審查時的舊版分析程式 |
| `review/` | 外部審查報告與它的檢查腳本 |
| `phase2_drafts/` | 下一階段的程式草稿，尚未審查，不可直接使用 |
| `final_project/` | Codex 新增的 11 筆實驗：`run.ps1` 排程、`runs/` 原始紀錄、`evaluate.py` 與 `figures.py` 分析、`tables/` 與 `figures/` 輸出 |
| `final_project/visuals/` | 波傳動畫 MP4、靜態圖、波場資料與重製程式 |

案例名稱：沒有前綴是 2D 有缺口板，`p_` 是 2D 無缺口板，`d3_` 是 3D 半模型，`thr_` 是平行擴展測試。例如 `p_direct_h250_dt31p25` 是無缺口板、MUMPS 直接解、元素大小 250 µm、時間步 31.25 ns。Codex 新增的 `p_cg_h250_dt31p25` 這類名稱，`cg` 指有存矩陣、沒有預條件器的隱式共軛梯度法；舊的 `cg1` 是顯式一次元素，兩者不同。

## 重現分析

需要 Python 3、numpy、matplotlib。在 `lamb_solver_compare/` 裡執行：

```
python -I collect.py --out results_v4 --runs final_project/runs --runs session_1222/runs
python -I analyze.py --out results_v4
python -I session_1222/summarize.py --out results_v4
python -I collect.py --out results_v3 --runs final_project/runs
python -I analyze.py --out results_v3
python -I crosscheck_codex.py
python -I dispersion.py
```

前兩行寫到 `results_v4/`。第三行讀 `results_v4/`，寫出 `session_1222/` 裡的同日比較。接下來三行重做 `results_v3/` 和 Codex 數字的對照。`dispersion.py` 寫到 `results_v2/`。不加 `--out` 與 `--runs` 時，`collect.py` 和 `analyze.py` 照舊只讀 `runs/`、寫到 `results_v2/`。重新執行模擬需要 COMSOL 6.4，並依安裝位置修改 `run_case.ps1` 裡的路徑。

Codex 的新實驗分析在 `lamb_solver_compare/final_project/` 裡執行 `python -I evaluate.py` 與 `python -I figures.py`，說明見該資料夾的 `README.md`。

## 說明

- 上傳的日誌與 Java 原始檔裡，本機帳號名稱換成 `<user>`，電腦名稱換成 `<pc>`。分析結果不受影響，已用這份副本重新收集比對過。
- 編譯產生的 `.class` 檔沒有上傳，可用 COMSOL 的 comsolcompile 重新產生。`collect.py` 用 `.class` 檔的時間估算 Java 編譯時間，所以從這份副本重新收集時，`summary.csv` 的 `java_compile_s_est` 欄會是空的。`results_v4/` 的其他輸出檔，從副本重算的結果和上傳的完全相同。
- `final_project/visuals/` 的三個 COMSOL 模型檔 `.mph` 各約 175 到 245 MB，超過 GitHub 單檔 100 MB 的上限，所以沒有上傳，該資料夾 README 裡指向 `.mph` 的連結會打不開。動畫、靜態圖、波場資料 `velocity.npz` 和 COMSOL 原始輸出 `out.txt` 都有上傳，用 `render.py` 就能重做動畫。
