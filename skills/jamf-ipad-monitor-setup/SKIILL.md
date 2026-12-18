---
name: jamf-ipad-monitor-setup
description: 建立、上線與維護校園 Jamf Pro 平板車充電監控系統的實務工作流。當使用者想串接 Jamf Pro 抓取 iPad 電量、設定 GitHub Actions 定期同步與 GitHub Pages 發布、配置 Google Apps Script 15 分鐘定時觸發、處理 PAT 權限與排錯、或進行專案公開前的資安掃描與上線收尾時使用。
---

# Jamf iPad Monitor Setup

協助國小資訊組長與非工程背景的管理者，以免費且重視資安的方式，建立並維護「GitHub Actions 定期抓取 + GitHub Pages 發布網頁 + Google Apps Script 定時喚醒」架構的平板車充電監控系統。

## When to Use

- 規劃或新建校園 Jamf Pro 平板車電量監控網頁系統。
- 將本機離線測試版（mock）切換至實機唯讀同步版（live）。
- 設定 GitHub Secrets、GitHub Pages、Actions 手動觸發與 Google Apps Script（GAS）定時排程。
- 排除 GitHub PAT 權限被拒、認證失敗、Pages 找不到設定、網頁未更新等常見部署問題。
- 執行專案公開前的敏感資訊掃描、上線後金鑰縮權、來源致謝標註與結案收尾。

## Steps

### 1. 確認架構與資安邊界

採用免費且免自架伺服器的三段式架構：

- **資料抓取**：由 GitHub Actions 執行同步腳本，透過 Jamf Pro 唯讀權限抓取設備電量與群組狀態。
- **前端展示**：透過 GitHub Pages 發布靜態監控網頁，前端區分離線測試契約（mock）與正式同步契約（live）。
- **定時排程**：由 Google Apps Script（GAS）建立每 15 分鐘的時間驅動觸發條件，呼叫 GitHub API 觸發 `workflow_dispatch`。

所有敏感憑證與排除名單一律存放於 GitHub Secrets，不寫入程式碼、前端網頁或 Issue 留言。公開網頁僅呈現去識別化的編號與群組統計，避免揭露真實序號、UDID、MAC 或師生個資。

### 2. 專案公開前的敏感資料檢查

GitHub 免費帳號須將專案設為 Public 才能啟用 GitHub Pages。切換公開前，先執行兩項檢查：

- **檢查 GitHub Issues**：移除搜尋條件中的 `is:open`，同時掃描開啟與已關閉的紀錄，逐一搜尋 Jamf 網域關鍵字（如 `jamfcloud`）、帳號密碼、PAT 前綴（`github_pat_`、`ghp_`）、硬體識別碼關鍵字（`serial`、`udid`、`mac`）。若有命中，立即編輯移除。
- **檢查完整 Git 歷史紀錄**：離線掃描所有歷史 commit（不只看目前工作區），確認無誤留憑證或真實設備資訊。回報時僅列出命中數量、檔名與 commit hash，不印出敏感原文。

若舊歷史紀錄確實殘留敏感資料，不要直接將該專案轉為公開；應保留原專案為 Private，另建一個僅含最新乾淨程式碼的新 Public 專案專門發布 Pages。

### 3. 設定 GitHub Secrets 與 GitHub Pages

1. 前往專案 **Settings -> Secrets and variables -> Actions**，新增必填的 Repository secrets：Jamf 網址（結尾不加斜線）、帳號與密碼（或未來改用最小權限的 OAuth Client ID 與 Client Secret）。若有報廢或待排除設備，另外使用 Secret（例如 `JAMF_EXCLUDE_IDS`）管理。
2. 前往 **Settings -> General -> Danger Zone -> Change visibility** 將專案切換為 Public（確認完成第 2 步檢查後才執行）。
3. 前往 **Settings -> Pages**，將 **Build and deployment -> Source** 設為 **GitHub Actions**。
4. 前往 **Actions** 分頁，必須先點選左側清單中的**特定工作流程名稱**（不要停在 All workflows 總覽），右側才會出現 **Run workflow** 按鈕。選擇 `main` 分支執行一次，確認轉為綠色勾勾且 Pages 網址可開啟。

### 4. 設定 Google Apps Script 每 15 分鐘鬧鐘

1. **建立鬧鐘專用 Fine-grained PAT**（與推程式碼用 Token 分開，符合最小權限原則）：只限定目標專案，權限僅開啟 **Actions: Read and write**。
2. 建立新的 Apps Script 專案，貼上觸發腳本（如 `gas/Code.gs`）並存檔。
3. 至 **專案設定 -> 指令碼屬性** 新增 `GITHUB_REPO`（格式為 `擁有者/專案名稱`）與 `GITHUB_TOKEN`（剛建立的鬧鐘專用 PAT），務必按下 **儲存指令碼屬性**。
4. 回到編輯器執行建立排程的函式（如 `setup15MinTrigger`），依畫面完成 Google 帳號授權。
5. 至左側 **觸發條件（鬧鐘圖示）** 確認已建立每 15 分鐘執行的時間驅動項目。
6. 手動執行一次喚醒函式（如 `triggerMonitorWorkflow`），確認執行紀錄無紅字，並回 GitHub Actions 確認最上方新增一筆 `workflow_dispatch` 紀錄。

### 5. 正式版文案清理與來源致謝

- **清理測試標籤**：確認 `live` 模式會動態隱藏草稿標籤，並將測試期狀態提示、總數副標題、分頁標題與頁尾文字切換為正式用語，同時保持離線 `mock` 模式驗證腳本通過。
- **標註來源與著作權**：若參考其他教育夥伴或開源專案的教學與 Skill，在 `README.md` 與網頁頁尾加入低調且清晰的致謝與超連結（加上 `target="_blank" rel="noopener noreferrer"`）。若測試腳本會掃描外連網址，僅將核准的致謝連結加入白名單，繼續禁止其他外部 CDN 或字型。

### 6. 結案資安收尾與長期維護

- **縮回推碼 Token 權限**：工作流程設定檔穩定後，將推程式碼用的 Fine-grained PAT 中的 **Workflows** 權限改回 No access；未使用的舊 Token 直接刪除。切勿誤刪或更動正在使用的 GAS 鬧鐘專用 Token。
- **清理本機暫存憑證**：雲端排程穩定後，刪除本機暫存的高權限 Jamf 密碼檔（如 DPAPI `.xml` 檔），降低本機風險。
- **記錄金鑰到期日**：在日曆標記 GAS 專用 Token 到期日前一週提醒更換，屆時更新 Apps Script 的 `GITHUB_TOKEN` 屬性即可恢復。
- **長期權限升級**：建議後續向經銷商或上級單位申請僅能讀取行動裝置的專用唯讀 API Role 與 Client，並替換掉高權限管理員帳密。
- **源頭整理設備**：報廢機或未歸類設備優先於 Jamf Pro 後台由經銷商或管理者清理移除，避免長期依賴程式端手動排除。

## Gotchas

- **推送 `.github/workflows/` 遭拒**：GitHub 要求 PAT 除了 `Contents: Read and write` 之外，必須額外具備 `Workflows: Read and write`。只需直接編輯同一把 Token 補授權限（Token 字串不會改變），推送完再視需要縮回。
- **HTML `hidden` 屬性被 CSS 蓋掉**：若草稿標籤已透過 JS 設定 `hidden = true` 仍顯示在畫面上，通常是 CSS 設定了 `display: inline-flex` 或 `display: inline-block` 覆蓋預設隱藏行為。補上 `[hidden] { display: none !important; }` 即可徹底隱藏。
- **找不到 Run workflow 按鈕**：不要停在 Actions 頁面的 All workflows 總覽，必須點擊左側具體的工作流程名稱，手動觸發按鈕才會出現。
- **Green check 但網頁仍是舊畫面**：依序確認：(1) 最新一筆 Actions 紀錄對應的 commit hash 是否已包含本次修改，避免漏執行 `git push origin main`；(2) 用無痕視窗打開測試，排除瀏覽器 CSS/JS 快取；(3) 確認 Pages 部署時間與 GitHub CDN 同步（通常需等數分鐘）。
- **本機 `git push` 跳出 `127.0.0.1 ERR_CONNECTION_REFUSED`**：瀏覽器 OAuth 回傳時 PowerShell 監聽視窗已關閉或逾時。保持 PowerShell 開啟重跑 `git push origin main` 並儘速完成授權；若仍被網路或防毒擋住，可改用 Device Flow（設定環境變數 `GCM_GITHUB_AUTHMODES="device"` 後再推送）。
- **誤刪推碼 Token 導致認證失敗**：若只是單次收尾推送，直接在本機 PowerShell 執行 `git push origin main` 透過瀏覽器授權即可，不必為了單次推送急著重產新 Token；先確認沒誤刪 GAS 鬧鐘專用 Token。
- **回覆風格原則**：面對非資訊本科的學校現場管理者，說明時保持白話、提供一步步可驗證的操作步驟，並在涉及憑證、公開專案或權限變更時主動提醒資安風險。
