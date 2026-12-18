# 後端目錄說明（server）

本目錄存放受控後端資料處理與 Jamf Pro API 串接骨架程式（目前為第 06 階段離線骨架）。

## 目錄結構

- `server/__init__.py`：套件識別（停用 bytecode `__pycache__`）。
- `server/config.py`：固定 8 組群組定義、`FieldMapping` 與 `LiveConfig`（不含任何明文憑證）。
- `server/contract.py`：`schemaVersion: "1.0.0-live"`、`isMock: false` 契約驗證與強隔離檢查（禁止輸出硬體識別碼與 `chargingStatus`）。
- `server/jamf_adapter.py`：唯讀資料來源抽象介面、`OfflineFixtureAdapter` 及受控停損 `JamfProClientStub`（未配置實機環境前禁止網路請求）。
- `server/pipeline.py`：報廢設備依 ID 排除、設備去重、電量與 UTC 時間正規化、學生編號解析（容許大小寫與空白差異）及快照輸出管線。

## 設計與資安原則

1. 未來若串接 Jamf Pro API，所有 API 驗證、批次讀取、設備去重與報廢設備排除邏輯僅於後端執行，絕不於前端瀏覽器直接呼叫或暴露 API 憑證。
2. 目前僅為純 Python 標準函式庫之**離線骨架**（無外部依賴、無實機連線），待取得校方 Jamf Pro 環境確認資訊後再行實作 HTTP GET 傳輸層。
3. 禁止於本目錄或任何 Git 追蹤檔案中存放帳號、密碼、API Token、私鑰或真實設備清冊。

## 離線驗證

```powershell
python -B tests/test_server_skeleton.py
```
