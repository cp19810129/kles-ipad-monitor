# 虛構測試資料結構說明（V1 TEST｜第 04-09 步）

本文件定義 `data/mock/devices.json`、`data/mock/edge-cases.json` 與離線唯讀驗證工具 `tests/validate_mock_data.py` 的資料契約、測試時間基準與未決事項。

## 一、虛構資料聲明與資安界線

1. 本階段所有設備資料皆為 **100% 固定可重現之虛構測試資料**（`isMock: true`），僅供離線開發與介面／資料驗證使用。
2. 學生編號 `001`–`202` 僅為已核准之邏輯編號配置，**不代表真實硬體對應**；學生測試識別碼統一採用 `MOCK-STU-001` 至 `MOCK-STU-202`。
3. 行政專用設備統一採用 `MOCK-ADMIN-001` 至 `MOCK-ADMIN-024`，**不得假造真實行政平板編號、人員姓名或 Jamf ID**。
4. 嚴禁於資料檔或驗證腳本中放入真實硬體序號、UDID、MAC、IP、真實帳號、人名、Jamf API 原始回傳資料或任何憑證。

## 二、固定測試時間基準與電量語意

- **`referenceTime`**：固定為 `"2026-12-04T02:00:00Z"`（ISO 8601 UTC 格式）。此時間**僅作為離線測試之固定基準時間**，不代表系統實際更新時間或即時狀態。
- **電量非即時值**：未來自 Jamf Pro 取得之電量亦僅為裝置最後一次回報之快照，非即時電量；本專案亦**不聲稱 Jamf 提供實際充電狀態**，因此本階段資料契約刻意**不包含** `chargingStatus` 欄位。
- **`null` 與 `0` 的區分**：
  - `batteryLevel: 0` 代表裝置有回報且電量數值為 `0%`。
  - `batteryLevel: null` 代表「未知電量／無電量資料」，**不等於 `0`**。
  - 當 `lastInventoryAt: null`（從未回報或無回報時間）時，`batteryLevel` 必須同時為 `null`。
  - 當 `lastInventoryAt` 具有有效 UTC 時間時，允許 `batteryLevel` 為 `null`（代表有回報時間但缺少電量值之樣本）。
- 任何有效設備之 `lastInventoryAt` 不得晚於 `referenceTime`。

## 三、固定 8 組群組對照表

全校共 **8 個獨立監控入口**（7 台實體學生平板車 202 部 ＋ 行政專用 24 部 ＝ **226 部預期有效設備**）：

| `groupId` | `label` | `kind` | `expectedCount` | 學生編號範圍 | 測試識別碼範圍 | `color` |
| --- | --- | --- | ---: | --- | --- | --- |
| `cart-1` | 平板車1（三年級） | `cart` | 29 | `001`–`029` | `MOCK-STU-001`–`MOCK-STU-029` | `#FFEBEB` |
| `cart-2` | 平板車2（四年級） | `cart` | 29 | `030`–`058` | `MOCK-STU-030`–`MOCK-STU-058` | `#FFFAEB` |
| `cart-3` | 平板車3（五年級） | `cart` | 29 | `059`–`087` | `MOCK-STU-059`–`MOCK-STU-087` | `#F0FFEB` |
| `cart-4` | 平板車4（六年級） | `cart` | 29 | `088`–`116` | `MOCK-STU-088`–`MOCK-STU-116` | `#A1F7CB` |
| `cart-5` | 平板車5（英語B） | `cart` | 29 | `117`–`145` | `MOCK-STU-117`–`MOCK-STU-145` | `#A1F7F3` |
| `cart-6` | 平板車6（英語A） | `cart` | 29 | `146`–`174` | `MOCK-STU-146`–`MOCK-STU-174` | `#BAE1FF` |
| `cart-7` | 平板車7（六年級2） | `cart` | 28 | `175`–`202` | `MOCK-STU-175`–`MOCK-STU-202` | `#C6BAFF` |
| `admin` | 行政專用 | `admin` | 24 | `null`（不套用） | `MOCK-ADMIN-001`–`MOCK-ADMIN-024` | `#E0DCE0` |

- **行政專用說明**：行政專用**不是第 8 台實體平板車**，亦**不參與平板車充電異常判斷**；角色配置為 `principal`（校長）2 部、`director`（主任）7 部、`staff`（組長及其他行政人員）15 部。
- **平板車 3 說明**：`devices.json` 中的 `cart-3` 為排除報廢設備後之 **29 部有效基準**；報廢排除候選另存放於 `edge-cases.json`，不混入 226 部基準資料。

## 四、`data/mock/devices.json` 欄位定義

### 根物件

| 欄位 | 型別 | 說明 |
| --- | --- | --- |
| `schemaVersion` | `string` | 資料契約版本（目前為 `"1.0.0-mock"`） |
| `isMock` | `boolean` | 固定為 `true`，標示為虛構資料 |
| `referenceTime` | `string` | 固定 ISO 8601 UTC 測試時間基準（`"2026-12-04T02:00:00Z"`） |
| `groups` | `array` | 固定 8 組群組定義（含 `groupId`、`label`、`color`、`expectedCount`、`kind`） |
| `devices` | `array` | 固定 226 筆虛構有效設備資料 |

### 單筆 `devices[]` 物件

| 欄位 | 型別 | 規則 |
| --- | --- | --- |
| `deviceId` | `string` | 全域唯一，具 `MOCK-` 前綴（`MOCK-STU-001`..`202` 或 `MOCK-ADMIN-001`..`024`） |
| `groupId` | `string` | 必須對應 `groups[].groupId` 之一 |
| `displayName` | `string` | 清楚標示「虛構測試」，不含真實姓名或硬體編號 |
| `studentNumber` | `string \| null` | `cart-*` 為連續三位數字串 `"001"`–`"202"`；`admin` 為 `null` |
| `adminRole` | `string \| null` | `cart-*` 為 `null`；`admin` 僅允許 `principal`、`director`、`staff` |
| `batteryLevel` | `integer \| null` | `0`–`100` 整數或 `null` |
| `lastInventoryAt` | `string \| null` | ISO 8601 UTC（`YYYY-MM-DDTHH:mm:ssZ`）且不晚於 `referenceTime`，或 `null` |

### 各群組固定樣本覆蓋（Deterministic Fixtures）

每一個群組（全部 8 組）均固定包含以下測試樣本（低電量與較舊時間僅為測試樣本設計，**非正式警示門檻**）：

1. 電量 `100` 且具近期回報時間。
2. 電量 `0` 且具近期回報時間（驗證 `0` 與 `null` 區分）。
3. 低電量範例（如 `15`、`35`）且具近期回報時間。
4. 已知回報時間但電量為 `null`（未知電量）。
5. 較舊回報時間樣本（`2026-11-29T02:00:00Z`，距基準 120 小時）。
6. 未回報時間 `null` 且電量同時為 `null`。
7. 正常電量區間（`55`–`96`）與近期回報時間。

## 五、`data/mock/edge-cases.json` 異常測試案例

所有異常或排除候選案例皆獨立保存於 `edge-cases.json`，不納入 226 部有效基準，其 `deviceId` 均採獨立 `MOCK-EDGE-*` 前綴：

| `caseId` | `category` | `expectedDecision` | 驗證目的 |
| --- | --- | --- | --- |
| `CASE-CART3-RETIRED-EXCLUDE` | `retired_exclusion_candidate` | `isolate_by_id` | 第 3 車虛構報廢排除候選，僅依獨立 ID 隔離，不含真實序號 |
| `CASE-CART3-SAME-NAME-VALID` | `same_display_name_different_id` | `allow_distinct_id` | 與上述報廢候選同 `displayName` 但不同 ID 之有效候選，確認不得依裝置名稱排除，且同名不同 ID 不視為重複 |
| `CASE-DUPLICATE-ID` | `duplicate_device_id` | `reject` | 驗證重複 `deviceId` 必須被拒絕 |
| `CASE-UNKNOWN-GROUP` | `unknown_group_id` | `reject` | 驗證未定義群組 `cart-99` 必須被拒絕 |
| `CASE-BATTERY-NEGATIVE` | `battery_out_of_range_negative` | `reject` | 驗證負數電量 `-1` 必須被拒絕 |
| `CASE-BATTERY-OVER-100` | `battery_out_of_range_over_100` | `reject` | 驗證超過上限電量 `101` 必須被拒絕 |
| `CASE-INVALID-TIMESTAMP` | `invalid_timestamp` | `reject` | 驗證非法時間字串必須被拒絕 |
| `CASE-FUTURE-TIMESTAMP` | `future_timestamp` | `reject` | 驗證晚於 `referenceTime` 之未來時間必須被拒絕 |

## 六、離線驗證工具使用方式與測試說明

- **驗證工具位置**：`tests/validate_mock_data.py`（僅使用 Python 標準函式庫，無外部套件依賴、無網路連線、唯讀以 UTF-8 讀取 JSON，且程式內啟用 `sys.dont_write_bytecode = True` 避免產生 `__pycache__`）。
- **建議離線執行方式**（於專案根目錄執行，不修改 PowerShell 執行原則）：
  - 基準與異常案例驗證：`python -B tests/validate_mock_data.py`
  - 基準、異常案例＋記憶體內負向突變自我測試：`python -B tests/validate_mock_data.py --self-test`
- **驗證範圍與結果判定**：
  - 逐項輸出 `[PASS]`／`[FAIL]` 及統計摘要；全數通過時結束碼為 `0`，任一失敗時回傳非零結束碼 `1`。
  - 同時驗證兩份 JSON 根欄位（`schemaVersion`、`isMock`、`referenceTime`）跨檔一致、固定 8 組配置與 226 部唯一 `MOCK-` ID、學生編號連續 `001`–`202`、行政角色 `2/7/15`、嚴格電量型別（排除 `bool` 與非整數）與範圍、ISO 8601 UTC 時間與各組 7 類樣本覆蓋。
  - 對 `edge-cases.json` 精確驗證 8 類唯一案例與 `MOCK-EDGE-*` 隔離，且負向案例須命中對應之精確錯誤碼（非任意錯誤即通過）；`--self-test` 另於記憶體內執行負向突變檢測（不寫入暫存檔），確認異常輸入確實觸發失敗。

## 七、尚未決定與暫緩事項

以下項目刻意**不於第 04-09 步決定或實作**，留待後續階段審查核准：

1. 正式低電量、資料過期與連續低電量警示門檻數值。
2. 充電異常推估邏輯（及確認行政專用不納入該邏輯之後端實作）。
3. 正式 Jamf Pro API 欄位映射、專用唯讀帳號與存取範圍驗證。
4. 正式後端報廢排除清單儲存機制（不進公開前端、不洩漏真實序號）。
5. 正式網站部署架構與校內存取控制方式。
