# Lamb wave final project

這一輪保留原始無缺口板模型，增加 10 筆 2D 和 1 筆 3D 求解。COMSOL 6.4 執行有限元素求解，本目錄的程式負責建立控制組、排程、讀回設定、計時、驗證、計算誤差與製圖。沒有改寫有限元素核心。

## 重現方式

在本目錄使用 PowerShell 7。已完成的資料可直接離線分析，只需要 Python、NumPy、Matplotlib。分析與繪圖會更新本目錄的 tables 和 figures。

~~~powershell
python -I evaluate.py
python -I figures.py
~~~

只有需要求解缺少的案例時才執行下列指令。使用本機已安裝的 COMSOL 6.4、有效授權和上層 src 內的兩份模型模板。

~~~powershell
./run.ps1
~~~

- run.ps1 僅接受內建的 11 個名稱，也可用 -Only 選擇其中一個。以固定 14 核串行執行，保存生成的 Java 原始碼與原始輸出，不覆蓋已存在的算例。執行鎖在程序離開時釋放，queue.lock 檔可保留。
- 以原有 MF 分支為基礎，新增 imp_cg，明確指定 sparse。MF 與 CG 均移除預設預條件器，在呼叫 study.run() 前讀回求解器、矩陣格式與啟用的子節點。設定紀錄位於每個 stdout.txt 的 CHECK 行。只能據此驗證設定，無法從記錄推斷每個內部矩陣操作。
- 新案例的 runner.json 記錄模板、生成 Java 的 SHA-256、執行時間和主程序記憶體。首次沙箱編譯未產生 class，保留於 runs/compile_attempt_1，未計入分析。求解與編譯各自計時。
- evaluate.py 從本目錄 runs 及上層 runs 讀取無缺口板正式測試，排除有缺口板、短測試、執行緒掃描、停止和延後項目。對照檢查通道、完整時間格、自由度、元素數、步數、求解器及非有限值。先前的 p_dg4_h500 允許原始名稱 dg4_h500_pristine。表中 source 區分 new 和 previous。
- 2D 為 100 µs 共 1601 點，3D 為 50 µs 共 801 點，均每 62.5 ns 輸出。只用 2D 做達標比較。3D 新案例採 h = 1 mm 的原網格，避開更細網格的厚度分層差異。

## 資料欄位

| 輸出 | 用途 |
|---|---|
| [new_runs.csv](tables/new_runs.csv) | 11 筆新增案例 |
| [pristine.csv](tables/pristine.csv) | 新舊無缺口板量測和四通道相對差異 |
| [accuracy_2d.csv](tables/accuracy_2d.csv) | 2D 三種誤差指標、三個目標、各方法最快達標與最低工作集的配置 |
| [matrix_free.csv](tables/matrix_free.csv) | 同網格、同時間步、無預條件 CG 的四組對照 |
| [time_order.csv](tables/time_order.csv) | 同一網格三個連續減半時間步的自收斂階數 |

study_s 是 study.run() 耗時。wall_s 包含 batch 啟動、建模、求解及輸出，不含編譯。peak_ws_MiB 是 COMSOL 主程序全程峰值工作集，包含執行環境，不能視為單獨的矩陣儲存量。study_ms_per_iteration 是整段時間除以線性迭代總數，含組裝與其他開銷。所有新案例均使用 CPU。既有 cuDSS 的工作集不含顯存。

global_pct 將四個速度通道合併，計算 100 × ‖u − r‖₂ / ‖r‖₂。mean_pct 與 worst_pct 分別是四通道各自百分比的平均和最大。rel_L2 後綴為比例值。2D 參考為 p_dg4_h250，3D 為 d3_dg4_h1000。參考解自身不列入達標競賽。空格代表未達或不適用。最小值只涵蓋實際測過的配置。

自收斂階數 p = log₂(‖u(Δt) − u(Δt/2)‖₂ / ‖u(Δt/2) − u(Δt/4)‖₂)。外插另假設二階，使用最細解加上最細與次細之差的 1/3。空間離散誤差會保留。
