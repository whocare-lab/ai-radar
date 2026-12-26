#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
石頭哥的 AI 雷達 — 每週 GitHub 專案雷達
流程：GitHub Search API 抓取 → 與上週快照比對星數變化 → 產生靜態網站 index.html → 產生週報草稿。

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
    return f"""<a class="card" data-stars="{r['stars']}" data-delta="{delta}" href="{esc(r['html_url'])}" target="_blank" rel="noopener">
  <div class="card-head">
    <span class="repo-name">{esc(r['full_name'])}</span>
  </div>
  <p class="desc">{desc}</p>
  <div class="chips"><strong>星數 {r['stars']:,}</strong>{delta_html}{lang}{topics}</div>
</a>"""


def build_site(cfg, data):
    gen = data["generated_at"]
    total = sum(len(c["top"]) + len(c["new"]) for c in data["categories"])
    nav = "".join(
        f'<option value="{c["id"]}">{esc(c["name"])}</option>' for c in data["categories"]
    )
    sections = []
    for c in data["categories"]:
        top_cards = "".join(repo_card(r) for r in c["top"]) or '<p class="empty">本週無符合門檻的熱門專案</p>'
        new_cards = "".join(repo_card(r) for r in c["new"]) or '<p class="empty">近 30 天暫無符合門檻的新星</p>'
        sections.append(f"""<section id="{c['id']}" class="cat">
  <h2>{esc(c['name'])}</h2>
  <p class="cat-desc">{esc(c['desc'])}</p>
  <h3>長青熱門</h3>
  <div class="grid">{top_cards}</div>
  <h3>近 30 天新星</h3>
  <div class="grid">{new_cards}</div>
</section>""")
    draft = data.get("draft_file", "")
    draft_html = f'<a class="draft-link" href="{esc(draft)}" target="_blank" rel="noopener">本週週報草稿</a>' if draft else ""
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
<meta name="description" content="每週一 08:00 自動更新。每週自動掃描 GitHub，把最實用、最新、最多星星的 AI 專案分門別類：影片和音樂、AI Agent、寫小說和故事、AI 文獻探討、實用 AI 最新技能。">
<link rel="icon" href="data:,">
<style>
*{box-sizing:border-box}
body{margin:0;background:#f6f5ee;color:#162e32;font:20px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}
.wrap{width:min(90%,1640px);margin:auto}
header{background:linear-gradient(105deg,#09242b,#114849);color:white;border-top:6px solid #efae52;padding:2em 0}
.banner{display:grid;grid-template-columns:3fr 2fr;align-items:center;gap:6%}
h1,h2,h3,p{margin:0}
h1{font-size:clamp(42px,4.3vw,82px);letter-spacing:.025em}
time,strong,.up{color:#9d4308}
time{display:block;color:#ffd08c;font-weight:700}
.stats{color:#c5e6de;margin-top:1em}
#chart{height:160px;display:flex;align-items:end;gap:3px;border-bottom:1px solid #83c3b5}
#chart i{flex:1;background:linear-gradient(#ffcd7c,#d08b44);transition:height .45s}
.filters{display:grid;grid-template-columns:2fr 1fr 1fr auto;gap:12px;padding:1.3em 0}
input,select,button{font:inherit;color:inherit;min-width:0;min-height:52px;border-radius:5px;border:1px solid #869998;background:white;padding:0 .75em}
button{background:#0a5454;color:white;cursor:pointer}
:focus-visible{outline:3px solid #c36311;outline-offset:3px}
:focus:not(:focus-visible){outline:none}
output{display:block;border-bottom:2px solid #123a3c;padding-bottom:.6em}
h2{font-size:2em;margin-top:.6em}
h3{margin:1em 0 .4em;color:#12645d}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 3em}
a{color:#085b59}
.card{padding:1.2em 0;border-top:1px solid #a3b6b1;text-decoration:none;color:inherit;transition:background .25s}
.card:hover{background:#e6eee7}
.repo-name{font-size:1.25em;font-weight:750;color:#075954}
.desc{margin:.55em 0;max-width:42em}
.chips{display:flex;gap:.25em .85em;flex-wrap:wrap;color:#446368}
.chip{min-width:0}
.lang{font-weight:bold}
footer,.draft-box{text-align:center;padding:2em 0}
footer{background:#09242b;color:white}
footer a{color:#ffce89}
@media(max-width:840px){
body{font-size:16px}.banner,.grid{display:block}figure{margin:1em 0 0}#chart{height:66px;gap:1px}
header{padding:1em 0}.filters{grid-template-columns:1fr 1fr;gap:8px}
input{grid-column:1/-1}button{grid-column:1/-1}
input,select,button{min-height:46px}
h1{font-size:clamp(29px,9vw,48px)}h2{font-size:1.65em}
}
@media(prefers-reduced-motion:no-preference){.grid:not([hidden]){animation:reveal .25s ease-out}@keyframes reveal{from{opacity:.45;transform:translateY(5px)}}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}

figure{min-width:0;margin-inline:0}
#chart{background:repeating-linear-gradient(to top,#a4dbcf26 0 1px,transparent 1px 25%);cursor:crosshair;touch-action:pan-y}
#chart i{pointer-events:none;background:linear-gradient(#a0decb,#508e89);transition:height .35s ease}
#chart .picked{background:linear-gradient(#ffdf8a,#ef934e);box-shadow:0 0 10px #efac5477}
#chart:focus-visible{outline-color:#ffcd7c}
#inspect{color:#ffda95;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:44px;min-height:44px}
figcaption{color:#c5e6de}
.card:focus{background:#e4eee8}
@media(prefers-reduced-motion:no-preference){
 .card:hover .repo-name,.card:focus-visible .repo-name{text-decoration:underline;text-underline-offset:.22em}
}
</style>
</head>
<body>
<header><div class="wrap banner"><div>
<time>更新時間　@@GEN@@</time>
<h1>@@SITE_NAME@@</h1>
<p>每週一 08:00 自動更新。每週自動掃描 GitHub，把最實用、最新、最多星星的 AI 專案分門別類。一頁滑完，不用註冊、不用錢。</p>
<p class="stats">收錄 @@TOTAL@@ 筆　／　@@CATS@@ 個分類　／　GitHub Search API</p>
</div><figure><figcaption>星數比較 · 對數刻度，滑動或按方向鍵</figcaption>
<div id="chart" role="slider" aria-label="依結果順序查看星數" tabindex="0" aria-valuemin="1"></div>
<a id="inspect" href="#results"></a></figure>
</div></header>
<main class="wrap">
<div class="filters">
<input type="search" placeholder="搜尋專案、用途或標籤" aria-label="搜尋專案">
<select id="category" aria-label="分類"><option value="">全部分類</option>@@NAV@@</select>
<select id="sort" aria-label="各組排序"><option value="">原始順序</option><option value="stars">星數最高</option><option value="delta">本週增星</option></select>
<button>重設</button></div>
<output id="results" aria-live="polite"></output>
@@SECTIONS@@
<div class="draft-box">@@DRAFT@@</div>
</main>
<footer><div class="wrap">
<p>由 <a href="@@AUTHOR_URL@@" target="_blank" rel="noopener">@@AUTHOR@@</a> 維護｜<a href="@@REPO@@" target="_blank" rel="noopener">GitHub 原始碼</a>｜本頁每週由 GitHub Actions 自動產生</p>
<p>星數變化 ▲ 為本週增加。收錄不代表背書，好用不好用，用了才知道。</p>
<p><a href="https://vocus.cc/user/@iiStone">創作者：石頭哥/元智DBA博士生</a></p>
</div></footer>
<script>
const get = s => document.querySelector(s)
const query=get('input'), category=get('#category'), sort=get('#sort')
const grids=[...document.querySelectorAll('.grid')].map(grid=>({
  grid, cards:[...grid.querySelectorAll('.card')], section:grid.closest('section')
}))
const peak=Math.log1p(Math.max(1,...grids.flatMap(g=>g.cards.map(c=>Number(c.dataset.stars)))))
const bars=grids.flatMap(g=>g.cards).map(()=>get('#chart').appendChild(document.createElement('i')))
const chart=get('#chart'), inspect=get('#inspect')
let visible=[], current=0
function highlight(index){
  if(!visible.length) return
  bars[current]?.classList.remove('picked')
  current=Math.min(visible.length-1,Math.max(0,index))
  const card=visible[current]
  bars[current].classList.add('picked')
  const name=card.querySelector('.repo-name').textContent
  inspect.textContent=Number(card.dataset.stars).toLocaleString('zh-TW')+' 星 · '+name+' ↓'
  chart.setAttribute('aria-valuenow',current+1)
  chart.setAttribute('aria-valuetext',inspect.textContent)
}
function jump(){
  visible[current]?.focus({preventScroll:true})
  visible[current]?.scrollIntoView({block:'center'})
}
inspect.onclick=e=>{e.preventDefault();jump()}
chart.onkeydown=e=>{
  const keys={ArrowLeft:current-1,ArrowDown:current-1,ArrowRight:current+1,ArrowUp:current+1,Home:0,End:visible.length-1}
  if(e.key==='Enter') jump()
  if(Object.hasOwn(keys,e.key)){e.preventDefault();highlight(keys[e.key])}
}
chart.onpointerdown=chart.onpointermove=e=>{
  const box=chart.getBoundingClientRect()
  highlight(Math.floor(visible.length*(e.clientX-box.left)/box.width))
}
function update(){
  visible=[]
  for(const {grid,cards,section} of grids){
    section.hidden=!!category.value && section.id!==category.value
    const ordered=cards.slice()
    if(sort.value) ordered.sort((a,b)=>b.dataset[sort.value]-a.dataset[sort.value])
    let count=0
    for(const card of ordered){
      grid.append(card)
      card.hidden=!card.textContent.toLowerCase().includes(query.value.trim().toLowerCase())
      if(!section.hidden && !card.hidden){visible.push(card);count++}
    }
    grid.hidden=grid.previousElementSibling.hidden=!count && !!(cards.length || query.value)
  }
  for(const section of document.querySelectorAll('section')){
    if(!section.querySelector('.grid:not([hidden])')) section.hidden=true
  }
  bars.forEach((bar,i)=>{
    bar.hidden=i>=visible.length
    bar.style.height=100*Math.log1p(Number(visible[i]?.dataset.stars||0))/peak+'%'
  })
  chart.style.visibility=visible.length?'visible':'hidden'
  chart.tabIndex=visible.length?0:-1
  chart.setAttribute('aria-valuemax',Math.max(1,visible.length))
  inspect.textContent=visible.length?'':'沒有符合的專案'
  inspect.tabIndex=chart.tabIndex
  if(visible.length) inspect.href='#results'
  else inspect.removeAttribute('href')
  highlight(0)
  get('output').textContent=visible.length ? '符合 '+visible.length+' 筆　／　依分類與榜單分組排序' : '找不到符合的專案，請換個關鍵字或重設。'
}
for(const field of [query,category,sort]) field.oninput=update
get('button').onclick=()=>{query.value=category.value=sort.value='';update();query.focus()}
update()
</script>
</body>
</html>
"""


def main():
    cfg = load_json(CONFIG_PATH, {})
    if not cfg.get("categories"):
        print("設定檔 config/categories.json 遺失或為空", flush=True)
        sys_exit(1)
    import sys
    if sys.argv[1:] == ["--render-only"]:
        with open(REPOS_PATH, encoding="utf-8") as source:
            page = build_site(cfg, json.load(source))
        with open(INDEX_PATH, "w", encoding="utf-8") as output:
            output.write(page)
        return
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
