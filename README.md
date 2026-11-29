# Threads 每日發文草稿系統

小金投資筆記（@kimtalk888）的 Threads 內容自動化系統。

## 功能

- 📊 自動從 FinLab API 取得台股盤後數據
- ✍️ 產生 6-8 則 Threads 短文草稿（每則 < 120 字，適合串文形式）
- 🤖 可選用 Ollama LLM 潤稿
- 📄 輸出 JSON（程式讀取）+ Markdown（人類審閱）

## ☁️ 全自動雲端執行（GitHub Actions）

**不需要開電腦，每天自動產生草稿並推回 Repo。**

### 設定步驟

1. **把這個 Repo 推到 GitHub**
```bash
gh repo create threads-daily-system --public --source=. --push
```

2. **設定 API Token 為 GitHub Secret**
```bash
gh secret set FINLAB_API_TOKEN --body="你的FinLab_API_Token"
```
> 或到 GitHub Repo → Settings → Secrets and variables → Actions → New repository secret

3. **完成！** 系統會在台灣時間週一至週五 **15:00** 自動執行，產生的草稿會自動 commit 回 `drafts/` 目錄。

### 手動觸發
到 GitHub Repo → Actions → Threads 每日發文草稿 → Run workflow

### 在手機上看草稿
打開 `https://github.com/goingtang/threads-daily-system/tree/main/drafts`，點每天的 `.md` 檔即可審閱。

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