#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
石頭哥的 AI 雷達 — 每週 GitHub 專案雷達
流程：GitHub Search API 抓取 → 與上週快照比對星數變化 → 產生靜態網站 index.html → 產生方格子待刊登週報草稿。

只使用 Python 標準庫，無需安裝任何套件。
在 GitHub Actions 中執行時會自動帶上 GITHUB_TOKEN（每小時 1000 次搜尋配額）；
本機執行不帶 token 也可以，只是速率限制較嚴（每分鐘 10 次），腳本會自動放慢。
"""
import datetime
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "config", "categories.json")
DATA_DIR = os.path.join(ROOT, "data")
DRAFTS_DIR = os.path.join(ROOT, "drafts")
INDEX_PATH = os.path.join(ROOT, "index.html")
HISTORY_PATH = os.path.join(DATA_DIR, "history.json")
REPOS_PATH = os.path.join(DATA_DIR, "repos.json")

API = "https://api.github.com/search/repositories"
TOKEN = os.environ.get("GITHUB_TOKEN", "")
PAUSE = 2 if TOKEN else 7  # 無 token 時放慢以符合未登入速率限制


def gh_search(query, per_page=6):
    """呼叫 GitHub Search API，速率限制時自動等待重試。"""
    params = {"q": query, "sort": "stars", "order": "desc", "per_page": per_page}
    url = API + "?" + urllib.parse.urlencode(params)
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ai-radar-bot"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    for attempt in range(3):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp).get("items", [])
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                wait = 65 * (attempt + 1)
                print(f"[rate-limit] {query[:50]}... 等待 {wait} 秒後重試", flush=True)
                time.sleep(wait)
                continue
            print(f"[error] HTTP {e.code}: {query}", flush=True)
            return []
        except Exception as e:  # noqa: BLE001
            print(f"[error] {e}: {query}", flush=True)
            return []
    return []


BLOCKED_WORDS = ("nsfw", "porn", "hentai", "nude", "18+", "adult-ai", "adult video")


def is_spam(item):
    """過濾關鍵字填充的污染 repo 與成人內容（站長為職涯作家，公開頁面不收錄）。"""
    text = f"{item.get('name','')} {item.get('description') or ''}".lower()
    if len(item.get("description") or "") > 500:
        return True
    return any(w in text for w in BLOCKED_WORDS)


def slim(item):
    return {
        "full_name": item["full_name"],
        "html_url": item["html_url"],
        "description": (item.get("description") or "").strip()[:280],
        "stars": item["stargazers_count"],
        "language": item.get("language") or "",
        "topics": item.get("topics") or [],
        "created_at": item["created_at"][:10],
        "updated_at": item["updated_at"][:10],
    }


def fetch_category(cat, new_since):
    """依類別設定的關鍵字，各抓「長青熱門」與「近 30 天新星」兩組。"""
    seen = set()
    top, new = [], []
    for q in cat["queries"]:
        for item in gh_search(f"{q} stars:>={cat['min_stars_top']}"):
            if is_spam(item):
                continue
            s = slim(item)
            if s["full_name"] not in seen:
                seen.add(s["full_name"])
                top.append(s)
        time.sleep(PAUSE)
        for item in gh_search(f"{q} created:>{new_since} stars:>={cat['min_stars_new']}"):
            if is_spam(item):
                continue
            s = slim(item)
            if s["full_name"] not in seen:
                new.append(s)
        time.sleep(PAUSE)
    top.sort(key=lambda x: -x["stars"])
    new.sort(key=lambda x: -x["stars"])
    return {"top": top[:10], "new": new[:8]}


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def fmt_stars(n):
    return f"{n:,}" if n < 10000 else f"{n/1000:.1f}k".replace(".0k", "k")


def repo_card(r):
    delta = r.get("delta", 0)
    delta_html = ""
    if delta > 0:
        delta_html = f'<span class="delta up">▲ {delta}</span>'
    elif delta < 0:
        delta_html = f'<span class="delta down">▼ {-delta}</span>'
    lang = f'<span class="chip lang">{esc(r["language"])}</span>' if r["language"] else ""
    topics = "".join(f'<span class="chip">{esc(t)}</span>' for t in r["topics"][:4])
    desc = esc(r["description"]) or "<em>（無描述）</em>"
    return f"""<a class="card" href="{esc(r['html_url'])}" target="_blank" rel="noopener">
  <div class="card-head">
    <span class="repo-name">{esc(r['full_name'])}</span>
    <span class="stars">⭐ {fmt_stars(r['stars'])}</span>
  </div>
  {delta_html}
  <p class="desc">{desc}</p>
  <div class="chips">{lang}{topics}</div>
</a>"""


def build_site(cfg, data):
    gen = data["generated_at"]
    total = sum(len(c["top"]) + len(c["new"]) for c in data["categories"])
    nav = "".join(
        f'<a class="pill" href="#{c["id"]}">{c["icon"]} {esc(c["name"])}</a>' for c in data["categories"]
    )
    sections = []
    for c in data["categories"]:
        top_cards = "".join(repo_card(r) for r in c["top"]) or '<p class="empty">本週無符合門檻的熱門專案</p>'
        new_cards = "".join(repo_card(r) for r in c["new"]) or '<p class="empty">近 30 天暫無符合門檻的新星</p>'
        sections.append(f"""<section id="{c['id']}" class="cat">
  <h2><span class="cat-icon">{c['icon']}</span>{esc(c['name'])}</h2>
  <p class="cat-desc">{esc(c['desc'])}</p>
  <h3>🔥 長青熱門</h3>
  <div class="grid">{top_cards}</div>
  <h3>🆕 近 30 天新星</h3>
  <div class="grid">{new_cards}</div>
</section>""")
    draft = data.get("draft_file", "")
    draft_html = f'<a class="draft-link" href="{esc(draft)}" target="_blank" rel="noopener">📄 本週方格子待刊登草稿（點我複製貼上）</a>' if draft else ""
    html = SITE_TEMPLATE
    for k, v in {
        "@@SITE_NAME@@": esc(cfg["site_name"]),
        "@@AUTHOR@@": esc(cfg["author"]),
        "@@AUTHOR_URL@@": esc(cfg["author_url"]),
        "@@GEN@@": gen,
        "@@TOTAL@@": str(total),
        "@@CATS@@": str(len(data["categories"])),
        "@@NAV@@": nav,
        "@@SECTIONS@@": "\n".join(sections),
        "@@DRAFT@@": draft_html,
        "@@REPO@@": "https://github.com/whocare-lab/ai-radar",
    }.items():
        html = html.replace(k, v)
    return html


def build_draft(cfg, data):
    today = datetime.date.today()
    year, week, _ = today.isocalendar()
    lines = [
        f"# AI 雷達週報｜{year} 第 {week} 週：五類別精選 GitHub 專案",
        "",
        "> 每週一自動掃描 GitHub，挑出最實用、最新、最多人星星的 AI 專案，分門別類一次看完。",
        "",
        f"⏱ 本週收錄 {sum(len(c['top']) + len(c['new']) for c in data['categories'])} 個專案｜"
        f"更新時間：{data['generated_at']}",
        "",
    ]
    for c in data["categories"]:
        lines.append(f"## {c['icon']} {c['name']}")
        lines.append("")
        picks = (c["top"][:3] + c["new"][:2])[:5]
        for i, r in enumerate(picks, 1):
            desc = r["description"] or "（無描述）"
            delta = r.get("delta", 0)
            arrow = f"（本週 ▲{delta} ⭐）" if delta > 0 else ""
            lines.append(f"{i}. **{r['full_name']}**（⭐ {fmt_stars(r['stars'])}{arrow}）")
            lines.append(f"   {desc}")
            lines.append(f"   {r['html_url']}")
            lines.append("")
    lines += [
        "## 📌 本週觀察",
        "",
        "（這裡留給石頭哥寫自己的看法：哪個工具真的好用、哪個只是噱頭、跟職場的連結。）",
        "",
        "---",
        "",
        f"資料來源：GitHub Search API｜由「{cfg['site_name']}」自動產生",
        f"完整知識庫：{cfg['site_url']}",
    ]
    return f"drafts/ai-radar-{year}-W{week:02d}.md", "\n".join(lines) + "\n"


SITE_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>@@SITE_NAME@@｜每週精選 GitHub AI 專案</title>
<meta name="description" content="每週自動掃描 GitHub，把最實用、最新、最多星星的 AI 專案分門別類：影片和音樂、AI Agent、寫小說和故事、AI 文獻探討、實用 AI 最新技能。">
<style>
:root{--ink:#1f2328;--muted:#667085;--bg:#f7f5f0;--card:#ffffff;--line:#e7e2d8;--accent:#c2410c;--accent-soft:#fff1e8;--up:#15803d}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif;background:var(--bg);color:var(--ink);line-height:1.65}
.wrap{max-width:1080px;margin:0 auto;padding:0 20px}
header{border-bottom:1px solid var(--line);background:linear-gradient(180deg,#fffdf8, var(--bg))}
.badge{display:inline-block;background:var(--accent-soft);color:var(--accent);font-size:.8rem;font-weight:600;padding:4px 12px;border-radius:999px;margin:32px 0 12px}
h1{font-size:2rem;letter-spacing:.02em}
.sub{color:var(--muted);margin:8px 0 20px;max-width:640px}
.stats{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:24px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 16px;font-size:.88rem;color:var(--muted)}
.stat b{color:var(--ink);font-size:1.05rem}
nav{display:flex;flex-wrap:wrap;gap:10px;padding-bottom:28px}
.pill{background:var(--card);border:1px solid var(--line);border-radius:999px;padding:8px 16px;text-decoration:none;color:var(--ink);font-size:.92rem;transition:.15s}
.pill:hover{border-color:var(--accent);color:var(--accent)}
section.cat{padding:36px 0 8px;border-top:1px dashed var(--line);margin-top:28px}
h2{font-size:1.5rem;display:flex;align-items:center;gap:10px}
.cat-icon{font-size:1.4rem}
.cat-desc{color:var(--muted);margin:4px 0 18px}
h3{font-size:1rem;color:var(--accent);margin:22px 0 12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;display:block;text-decoration:none;color:inherit;transition:.15s;position:relative}
.card:hover{border-color:var(--accent);box-shadow:0 4px 14px rgba(194,65,12,.08);transform:translateY(-2px)}
.card-head{display:flex;justify-content:space-between;gap:10px;align-items:baseline}
.repo-name{font-weight:700;font-size:.95rem;word-break:break-all}
.repo-name::first-letter{color:var(--accent)}
.stars{white-space:nowrap;font-size:.85rem;color:#92400e;font-weight:600}
.delta{position:absolute;top:14px;right:14px;font-size:.72rem;font-weight:700}
.card-head{padding-right:64px}
.delta.up{color:var(--up)}
.delta.down{color:#b91c1c}
.desc{font-size:.86rem;color:var(--muted);margin:8px 0 10px;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{font-size:.72rem;background:#f1efe9;border-radius:6px;padding:2px 8px;color:#55503f}
.chip.lang{background:#e8eefc;color:#1d4ed8;font-weight:600}
.empty{color:var(--muted);font-size:.9rem;padding:8px 0}
.draft-box{margin:40px 0;background:var(--accent-soft);border:1px solid #f5cdb5;border-radius:12px;padding:20px;text-align:center}
.draft-link{color:var(--accent);font-weight:700;text-decoration:none;font-size:1.02rem}
.draft-link:hover{text-decoration:underline}
footer{border-top:1px solid var(--line);margin-top:48px;padding:28px 0 48px;color:var(--muted);font-size:.85rem;text-align:center}
footer a{color:var(--accent);text-decoration:none}
@media (max-width:640px){h1{font-size:1.5rem}.grid{grid-template-columns:1fr}}
</style>
</head>
<body>
<header><div class="wrap">
<span class="badge">🛰 每週一 08:00 自動更新</span>
<h1>@@SITE_NAME@@</h1>
<p class="sub">每週自動掃描 GitHub，把最實用、最新、最多星星的 AI 專案分門別類。一頁滑完，不用註冊、不用錢。</p>
<div class="stats">
<span class="stat">收錄專案 <b>@@TOTAL@@</b></span>
<span class="stat">分類 <b>@@CATS@@</b></span>
<span class="stat">更新時間 <b>@@GEN@@</b></span>
<span class="stat">資料來源 <b>GitHub Search API</b></span>
</div>
<nav>@@NAV@@</nav>
</div></header>
<main class="wrap">
@@SECTIONS@@
<div class="draft-box">@@DRAFT@@</div>
</main>
<footer><div class="wrap">
<p>由 <a href="@@AUTHOR_URL@@" target="_blank" rel="noopener">@@AUTHOR@@</a> 維護｜<a href="@@REPO@@" target="_blank" rel="noopener">GitHub 原始碼</a>｜本頁每週由 GitHub Actions 自動產生</p>
<p>星數變化 ▲ 為本週增加。收錄不代表背書，好用不好用，用了才知道。</p>
</div></footer>
</body>
</html>
"""


def main():
    cfg = load_json(CONFIG_PATH, {})
    if not cfg.get("categories"):
        print("設定檔 config/categories.json 遺失或為空", flush=True)
        sys_exit(1)
    new_since = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    print(f"抓取門檻：近 30 天（created:>{new_since}）", flush=True)

    categories = []
    for cat in cfg["categories"]:
        print(f"▶ {cat['icon']} {cat['name']} ...", flush=True)
        got = fetch_category(cat, new_since)
        categories.append({**cat, **got})
        print(f"  熱門 {len(got['top'])} 個 / 新星 {len(got['new'])} 個", flush=True)

    # 與上週快照比對星數變化
    prev = load_json(HISTORY_PATH, {})
    star_map = {}
    for c in categories:
        for r in c["top"] + c["new"]:
            r["delta"] = r["stars"] - prev.get(r["full_name"], r["stars"])
            star_map[r["full_name"]] = r["stars"]
    save_json(HISTORY_PATH, star_map)

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    data = {"generated_at": now, "categories": categories}

    draft_rel, draft_md = build_draft(cfg, data)
    data["draft_file"] = draft_rel
    os.makedirs(DRAFTS_DIR, exist_ok=True)
    with open(os.path.join(ROOT, draft_rel), "w", encoding="utf-8") as f:
        f.write(draft_md)

    save_json(REPOS_PATH, data)
    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        f.write(build_site(cfg, data))

    print(f"完成：{INDEX_PATH}", flush=True)
    print(f"完成：{REPOS_PATH}", flush=True)
    print(f"完成：{draft_rel}", flush=True)


def sys_exit(code):
    raise SystemExit(code)


if __name__ == "__main__":
    main()
