# Threads 每日發文草稿系統

小金投資筆記（@kimtalk888）的 Threads 內容自動化系統。

## 功能

- 📊 自動從 FinLab API 取得台股盤後數據
- ✍️ 產生 6-8 則 Threads 短文草稿（每則 < 120 字，適合串文形式）
- 🤖 可選用 Ollama LLM 潤稿
- 📄 輸出 JSON（程式讀取）+ Markdown（人類審閱）

## 🚀 一鍵發布流程

```
每天 15:00 自動產生草稿
       ↓
  GitHub Issue 自動建立（含完整草稿）
       ↓
  你手機收到 GitHub 通知 🔔
       ↓
  打開審閱，沒問題留言 /publish
       ↓
  🤖 自動發布到 @kimtalk888 Threads
       ↓
  Issue 自動關閉 ✅
```

### 設定 Threads API（一次性）

**1. 建立 Meta 應用程式**
- 到 https://developers.facebook.com/ → 建立應用程式
- 類型選「Consumer」或「None / 無」
- 在應用程式設定 → 新增「Threads」產品

**2. 取得 Threads User ID**
- 應用程式 → Threads → API 設定
- 點「Generate Token」→ 選擇你的 Instagram 專業帳號
- 複製 User ID（一串數字）

**3. 取得長期 Access Token**
- 用短期 token 換長期 token：
```bash
curl -X GET "https://graph.threads.net/v1.0/access_token?grant_type=th_exchange_token&client_secret={app-secret}&access_token={short-token}"
```
- 長期 token 有效期 60 天，到期需手動刷新

**4. 設定 GitHub Secrets**
```bash
gh secret set THREADS_USER_ID --body="你的User_ID"
gh secret set THREADS_ACCESS_TOKEN --body="你的長期Token"
```

---

## ☁️ 全自動雲端執行

**不需要開電腦。設定完 Secret 後一切自動。**

| Secret | 用途 | 必要 |
|--------|------|------|
| `FINLAB_API_TOKEN` | 台股數據 | ✅ |
| `THREADS_USER_ID` | Threads 發布 | ✅（自動發布） |
| `THREADS_ACCESS_TOKEN` | Threads 驗證 | ✅（自動發布） |

### 手動觸發
Actions → Threads 每日發文草稿 → Run workflow

### 審閱方式
- **手機**：GitHub 通知 → 打開 Issue → 留言 `/publish`
- **電腦**：同上，或直接看 `drafts/*.md`

---

## 快速開始（本機執行）

```powershell
# 1. 安裝依賴
pip install -r requirements.txt

# 2. 設定環境變數
cp .env.example .env
# 編輯 .env，填入 FINLAB_API_TOKEN

# 3. 執行
python threads_daily_drafts.py

# 4. 指定日期
python threads_daily_drafts.py --date 20260113
```

## 輸出範例

```
drafts/
├── threads_drafts_20260114.json   # 結構化草稿
└── threads_drafts_20260114.md     # 審閱用 Markdown
```

### 貼文類型

| # | 貼文 | 數據來源 |
|---|------|---------|
| 1 | 📊 大盤快報 | 加權指數、漲跌、成交量 |
| 2 | 🏦 法人動向 | 三大法人買賣超 |
| 3 | 🔍 外資重點進出 | 外資買超前 3 名 |
| 4 | 🔥 類股輪動 | 強勢/弱勢類股 |
| 5 | 📌 今日焦點個股 | 漲幅前 3 名 |
| 6 | 💳 籌碼面 | 融資券餘額變化 |
| 7 | 💰 營收亮點 | 月營收年增前 3（營收公布期自動出現）|
| 8 | 👀 明日關注 | 關注焦點 + 風險提醒 |

## 每日流程

```
盤後（約 14:00-15:00）：
  python threads_daily_drafts.py
  
審閱 drafts/threads_drafts_YYYYMMDD.md
  
複製到 Threads App 逐則發布
```

## 進階：排程自動化

### Windows 工作排程器

```powershell
# 建立每日 15:00 執行的排程
schtasks /create /tn "ThreadsDailyDrafts" /tr "python C:\Users\user\threads-daily-system\threads_daily_drafts.py" /sc daily /st 15:00
```

### 串接 Threads API 發布

1. 到 [Meta for Developers](https://developers.facebook.com/) 建立應用程式
2. 設定 Instagram Graph API + Threads API
3. 取得長期 access token
4. 使用 `threads_api_client.py`（待實作）自動發布

## 合規聲明

- 自動過濾 17 個禁用詞（必漲、目標價、保證獲利、明牌等）
- 每組貼文包含風險提醒
- 所有數據來自公開市場資訊，僅供參考，不構成投資建議

## 相關專案

- `C:/Users/user/finlab-ai-main/` — FinLab 數據分析腳本
- `C:/Users/user/OneDrive/桌面/Chatgpt文章及圖片生成Prompt(台股)/` — 全端台股研究工具（含 LLM 文章/圖卡生成）