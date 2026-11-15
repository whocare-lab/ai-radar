# 石頭哥的 AI 雷達（ai-radar）

每週自動掃描 GitHub，把**最實用、最新、最多星星**的 AI 專案分門別類，產生一個靜態知識庫網站＋一份可直接貼上方格子的週報草稿。

🌐 網站：<https://whocare-lab.github.io/ai-radar/>
✍️ 作者：[石頭哥](https://vocus.cc/user/@iiStone)

## 五個分類

| 分類 | 內容 |
|---|---|
| 🎬 影片和音樂 | AI 生成影片、配樂、配音與影音編輯工具 |
| 🤖 AI Agent 類 | Agent 框架、MCP 伺服器、自動化工作流程 |
| ✍️ 寫小說和故事 | AI 小說創作、故事生成、文字冒險與劇本工具 |
| 📚 AI 文獻探討 | 文獻回顧、論文閱讀助理、學術寫作與引用工具 |
| 🛠️ 實用 AI 最新技能 | Awesome 清單、實用技能包、開發者生產力工具 |

## 它是怎麼運作的

```
GitHub Actions（每週一 08:00 台北時間，可手動觸發）
  └─ scripts/update.py
       ├─ GitHub Search API 依 config/categories.json 的關鍵字抓取
       ├─ 與上週快照（data/history.json）比對星數變化
       ├─ 產生 index.html 靜態網站
       └─ 產生 drafts/ai-radar-年份-W週.md 方格子待刊登草稿
  └─ 自動 commit + push → GitHub Pages 自動更新
```

- **零費用**：GitHub Actions 對公開 repo 免費，Pages 免費，不用任何 API 金鑰（Actions 內建 `GITHUB_TOKEN` 自動帶上）。
- **零套件**：`update.py` 只用 Python 標準庫。

## 方格子刊登流程

1. 每週一早上，Actions 跑完後打開 `drafts/` 裡最新的 `ai-radar-*.md`。
2. 把「本週觀察」段落補上您的看法（哪個好用、哪個是噱頭）。
3. 複製貼上方格子發佈 → 把檔案從 Drive「未刊登」搬到「已刊登」對應分類資料夾。

## 常用操作

**改分類或關鍵字**：編輯 `config/categories.json`（新增分類、調整星星門檻都不用動程式）。

**手動更新一次**：repo 頁面 → Actions →「每週 AI 雷達更新」→ Run workflow。

**啟用網站（只需一次）**：Settings → Pages → Source 選「Deploy from a branch」→ Branch 選 `main` / `/ (root)` → Save。

## 本機手動跑

```bash
python3 scripts/update.py        # 不帶 token，速率較慢但可用
GITHUB_TOKEN=ghp_xxx python3 scripts/update.py   # 帶 token 更快
```

## 授權與致謝

本專案靈感來自 [AIHOT](https://github.com/KKKKhazix/AIHOT)（aihot.news）的開源精神——把「自動找熱點」的火種交給每個人。本站為針對 GitHub 專案雷達場景的輕量自建版，無任何程式碼取自 AIHOT。
