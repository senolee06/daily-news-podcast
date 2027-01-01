# 早辰日報（daily-news-podcast）

每日自動產生一集繁體中文晨間新聞 Podcast，透過 GitHub Pages 發布 RSS feed 並由 Spotify 自動同步。

- RSS feed：`https://senolee06.github.io/daily-news-podcast/feed.xml`

## 如何調整報導內容

- **日常完整版（主要內容）**：請到 **Gemini App 排程**修改提示詞。
  - 每天台灣時間 03:00 由 Gemini App 排程產生當日口播稿並寫入 Google 文件。
  - 本 repo 的 `main.py` 會直接將文件正文送交語音合成，**不會改寫內容**。
- **備援簡要版**：僅在當天 Google 文件未更新或內容不符格式時才會觸發。
  - 若要調整備援版的新聞來源或口播風格，請修改 `main.py` 中的 `RSS` 與 `FALLBACK_PROMPT`（備援模式僅依 Google News 標題整理，不得補充標題以外的資訊）。

## 每日運作流程（台灣時間）

1. **03:00**：Gemini App 排程將當日口播稿寫入 Google 文件。
2. **04:23**：外部排程透過 GitHub API 觸發 `.github/workflows/daily_podcast.yml`（`workflow_dispatch`）。
3. **產製與發布**：`main.py` 下載並驗證稿件 → 使用 `edge-tts`（女聲 `zh-TW-HsiaoChenNeural`）轉成 MP3 → 刪除超過 7 天的過期集數 → 重建 `docs/feed.xml` → commit 至 `main` 並透過 GitHub Pages 發布。
4. **05:23–11:23（備援排程）**：GitHub Actions `schedule` 每小時檢查一次，若當天已有集數即自動跳過。

## 口播稿格式規範

- 第一行必須為 `日期：YYYY-MM-DD`（須為台灣當天日期）。
- 正文至少 600 字（不計空白）。
- 可用 `===來源===` 分隔正文與來源清單；來源清單會存為 `docs/episodes/YYYY-MM-DD.txt` 並顯示在單集說明。若無分隔線，全文視為正文並自動移除網址。
- 稿件無效時每 10 分鐘重抓一次，最多重試 3 次；仍無效則改用 Gemini API 產出「（簡要版）」備援集數。

## 固定設定與維運機制

- **固定語音**：`zh-TW-HsiaoChenNeural`。
- **集數保留**：架上保留最近 **7 天**。
- **半年壓縮 Git 歷史**：`.github/workflows/squash_history.yml` 每年 1/1、7/1 台灣時間 11:00 將歷史壓縮成單一 commit，清除已下架舊 MP3 殘留在 `.git` 中的空間，避免超出 GitHub 免費容量上限。此動作**不會影響**架上現有的 7 集與封面。
- **必要設定**（於 GitHub repo Settings 設定）：
  - Repository variable：`GDOC_ID`（Google 文件 ID）
  - Repository secret：`GEMINI_API_KEY`（僅備援模式使用）

## 常用指令

```bash
# 手動補做今天的集數（手動觸發一律重做，不會跳過）
gh workflow run daily_podcast.yml --repo senolee06/daily-news-podcast

# 查看最近的執行紀錄
gh run list --repo senolee06/daily-news-podcast -L 10

# 查看失敗紀錄
gh run view <run-id> --repo senolee06/daily-news-podcast --log-failed

# 修改程式前先同步（每日 bot 都會自動 commit）
git pull --ff-only

# 半年壓縮後歷史會重寫，同步改用以下指令（注意會捨棄本機未推送的修改）
git fetch && git reset --hard origin/main
```
