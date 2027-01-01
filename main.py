"""每日客觀晨間新聞 Podcast：讀 Google 文件口播稿（備援：Gemini 依 RSS 標題撰稿）→ edge-tts → 更新 feed.xml"""
import asyncio
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

TW = timezone(timedelta(hours=8))
DOCS = Path("docs")
EPISODES = DOCS / "episodes"
COVER = DOCS / "cover.jpg"
FEED = DOCS / "feed.xml"
VOICES = ("zh-TW-HsiaoChenNeural",)  # 使用者決定固定女聲
KEEP_DAYS = 7
TITLE = "早辰日報"
DESC = "每日早晨彙整台灣各大報的教育與時事新聞，以及國際局勢，比較各家報導並標明不同立場。本節目由 AI 彙整多家媒體報導，並以合成語音播報。"
FONTS = ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "C:/Windows/Fonts/msjhbd.ttc")  # CI / 本機預覽
SEPARATOR = "===來源==="
BRIEF_MARK = "模式：簡要版"  # 備援集數的 .txt 第一行，build_feed 據此在標題加「（簡要版）」
MIN_CHARS = 600
DOC_RETRIES, DOC_WAIT = 3, 600
URL_RE = re.compile(r"https?://\S+|www\.\S+")

_owner, _, _repo = os.environ.get("GITHUB_REPOSITORY", "owner/daily-news-podcast").partition("/")
BASE_URL = f"https://{_owner.lower()}.github.io/{_repo}/"

GN = "hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
RSS = {
    "台灣焦點": f"https://news.google.com/rss?{GN}",
    "科技": f"https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?{GN}",
    "AI": f"https://news.google.com/rss/search?q=AI+%E4%BA%BA%E5%B7%A5%E6%99%BA%E6%85%A7+when:1d&{GN}",
    "財經": f"https://news.google.com/rss/headlines/section/topic/BUSINESS?{GN}",
}

FALLBACK_PROMPT = """你是一位嚴謹、客觀中立的晨間新聞主播。今天是 {date}。
以下是今天 Google News 的新聞標題，每則標題最後的「 - 」之後是報導媒體。
請挑選約 8 到 12 則，依台灣焦點、科技與 AI、財經的順序，寫成一篇繁體中文單人晨間口播簡報。

嚴格規定：
1. 只能陳述標題本身與來源媒體提供的資訊。不得補充任何標題沒有的數字、原因、引述、背景、影響或推測。
2. 每一則都必須以「據某某媒體報導」標明來源，例如「據中央社報導」。
3. 剔除誇張、聳動與情緒性用語，不做評論或價值判斷。
4. 開頭以「早安，歡迎收聽{title}簡要版」問候並說出日期，段落之間用簡短自然的轉場，結尾簡短道別。
5. 純口播文字：不可出現任何條列符號、編號、標題、Markdown、網址或括號註記。
6. 只輸出口播稿本文，不要任何前言或說明。

今日標題：
{headlines}"""


# ---------- 主要來源：Google 文件 ----------

def parse_doc(raw, today):
    """回傳 (正文, 來源清單)；稿子無效時回傳 None。"""
    lines = raw.lstrip("﻿").strip().splitlines()
    if not lines:
        return None
    m = re.fullmatch(r"\s*日期\s*[：:]\s*(\d{4}-\d{2}-\d{2})\s*", lines[0])
    if not m or m.group(1) != today:
        print(f"文件日期不符：{lines[0][:40]!r}（今天 {today}）")
        return None
    text = "\n".join(lines[1:])
    if SEPARATOR in text:
        body, sources = text.split(SEPARATOR, 1)
    else:
        body, sources = URL_RE.sub("", text), ""
    body, sources = body.strip(), sources.strip()
    n = len(re.sub(r"\s", "", body))
    if n < MIN_CHARS:
        print(f"正文只有 {n} 字，少於 {MIN_CHARS}")
        return None
    return body, sources


def fetch_doc(today):
    url = f"https://docs.google.com/document/d/{os.environ['GDOC_ID']}/export?format=txt"
    for attempt in range(1 + DOC_RETRIES):
        if attempt:
            print(f"{DOC_WAIT // 60} 分鐘後重抓文件（第 {attempt}/{DOC_RETRIES} 次重試）")
            time.sleep(DOC_WAIT)
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                result = parse_doc(r.read().decode("utf-8-sig"), today)
        except Exception as e:
            print(f"下載文件失敗：{e}")
            result = None
        if result:
            return result
    return None


# ---------- 備援：Gemini 依 RSS 標題撰稿 ----------

def fetch_headlines(per_feed=10):
    import feedparser

    lines = []
    for name, url in RSS.items():
        lines.append(f"【{name}】")
        lines += [e.title for e in feedparser.parse(url).entries[:per_feed]]
    if sum(1 for l in lines if not l.startswith("【")) < 5:
        sys.exit("抓不到足夠的新聞標題")
    return "\n".join(lines)


def fallback_script(date):
    from google import genai
    from google.genai import errors

    headlines = fetch_headlines()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = FALLBACK_PROMPT.format(date=date, title=TITLE, headlines=headlines)
    models = ("gemini-3.5-flash", "gemini-3.5-flash-lite")
    for model in models:
        try:
            text = client.models.generate_content(model=model, contents=prompt).text
            print(f"備援使用模型 {model}")
            return clean(text or ""), f"{BRIEF_MARK}\n依下列 Google News RSS 標題撰稿：\n{headlines}"
        except errors.APIError as e:
            if e.code not in (404, 429) or model == models[-1]:
                raise
            print(f"{model} 回傳 {e.code}，改用下一個模型")


def clean(text):
    """保險：去掉模型偶爾漏出的網址、引用標記、Markdown 與條列符號。"""
    text = URL_RE.sub("", text)
    text = re.sub(r"\[\d+(?:,\s*\d+)*\]", "", text)
    text = re.sub(r"^\s*(?:[-*•·#>]+|\d+[.、)])\s*", "", text, flags=re.M)
    text = text.replace("*", "").replace("#", "")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 300:
        sys.exit(f"備援口播稿過短（{len(text)} 字），中止")
    return text


# ---------- 語音、封面、feed ----------

def tts(text, out: Path, retries=3):
    import edge_tts

    tmp = out.with_suffix(".part")
    for voice in VOICES:
        for attempt in range(1 + retries):
            try:
                asyncio.run(edge_tts.Communicate(text, voice).save(str(tmp)))
                if tmp.stat().st_size > 10_000:
                    tmp.replace(out)
                    print(f"使用語音 {voice}")
                    return
                raise RuntimeError("音檔過小")
            except Exception as e:
                print(f"TTS {voice} 第 {attempt + 1} 次失敗：{e}")
    tmp.unlink(missing_ok=True)
    sys.exit("TTS 重試後仍失敗，不產生本集")


def make_cover():
    if COVER.exists():
        return
    from PIL import Image, ImageDraw, ImageFont

    font_path = next((f for f in FONTS if Path(f).exists()), None)
    if not font_path:
        sys.exit("找不到中文字型，無法產生封面")
    img = Image.new("RGB", (1400, 1400), "#0b1f3a")
    d = ImageDraw.Draw(img)
    d.ellipse((560, 230, 840, 510), fill="#f2c14e")  # 朝陽
    d.rectangle((0, 400, 1400, 1400), fill="#0b1f3a")  # 地平線遮住下半
    d.rectangle((420, 400, 980, 406), fill="#f2c14e")  # 地平線
    d.text((700, 700), TITLE, font=ImageFont.truetype(font_path, 240), fill="#ffffff", anchor="mm")
    for i, y in enumerate(range(960, 1180, 60)):  # 水面倒影
        w = 360 - i * 90
        d.rectangle((700 - w // 2, y, 700 + w // 2, y + 12), fill="#f2c14e")
    img.save(COVER, "JPEG", quality=85, optimize=True)
    assert COVER.stat().st_size < 500_000


def prune(today):
    cutoff = today - timedelta(days=KEEP_DAYS)
    for f in EPISODES.glob("*"):
        try:
            day = datetime.strptime(f.stem, "%Y-%m-%d").date()
        except ValueError:
            continue
        if day <= cutoff:
            f.unlink()
            print(f"刪除過期檔案 {f.name}")


def build_feed():
    """ponytail: feed 每次由 docs/episodes 現有檔案重建，音檔與 item 永遠一致。"""
    items = []
    for mp3 in sorted(EPISODES.glob("*.mp3"), reverse=True):  # 新的在前
        day = datetime.strptime(mp3.stem, "%Y-%m-%d").replace(hour=6, tzinfo=TW)
        txt = mp3.with_suffix(".txt")
        notes = txt.read_text("utf-8") if txt.exists() else ""
        title = f"{TITLE} {mp3.stem}"
        if notes.startswith(BRIEF_MARK):
            title += "（簡要版）"
            notes = "本集為備援模式簡要版，僅依 Google News 標題整理。"
        summary = f"{DESC}\n\n{notes}"[:3800]
        url = f"{BASE_URL}episodes/{mp3.name}"
        items.append(f"""    <item>
      <title>{escape(title)}</title>
      <description>{escape(summary)}</description>
      <pubDate>{format_datetime(day)}</pubDate>
      <guid isPermaLink="true">{url}</guid>
      <enclosure url="{url}" length="{mp3.stat().st_size}" type="audio/mpeg"/>
      <itunes:explicit>false</itunes:explicit>
      <itunes:episodeType>full</itunes:episodeType>
    </item>""")
    FEED.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{TITLE}</title>
    <link>{BASE_URL}</link>
    <atom:link href="{BASE_URL}feed.xml" rel="self" type="application/rss+xml"/>
    <language>zh-tw</language>
    <description>{DESC}</description>
    <itunes:author>Seno</itunes:author>
    <itunes:summary>{DESC}</itunes:summary>
    <itunes:image href="{BASE_URL}cover.jpg"/>
    <itunes:category text="News"/>
    <itunes:explicit>false</itunes:explicit>
    <itunes:type>episodic</itunes:type>
    <itunes:owner><itunes:name>Seno</itunes:name><itunes:email>bones0912@gmail.com</itunes:email></itunes:owner>
{chr(10).join(items)}
  </channel>
</rss>
""", "utf-8")


def main():
    now = datetime.now(TW)
    date = now.strftime("%Y-%m-%d")
    EPISODES.mkdir(parents=True, exist_ok=True)
    # 排程觸發時，當天已有集數就跳過（備援排程用）；手動觸發一律重做
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and (EPISODES / f"{date}.mp3").exists():
        print(f"{date} 已有集數，跳過")
        return
    make_cover()
    result = fetch_doc(date)
    if result:
        print("路徑：使用 Google 文件稿子")
    else:
        print("路徑：文件稿子無效，啟用備援模式（簡要版）")
        result = fallback_script(now.strftime("%Y年%m月%d日"))
    body, sources = result
    print(body)
    tts(body, EPISODES / f"{date}.mp3")
    (EPISODES / f"{date}.txt").write_text(sources, "utf-8")
    prune(now.date())
    build_feed()


if __name__ == "__main__":
    main()
