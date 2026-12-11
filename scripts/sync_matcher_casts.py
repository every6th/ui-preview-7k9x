#!/usr/bin/env python3
"""
3-Store Official HP Auto-Sync Script for GitHub Pages Preview (matcher/)
Fetches live roster, explicit MBTI, three-sizes, popularity rankings, badges,
today/tomorrow shifts, and profile Q&A/comments across all 3 stores, and updates:
  - matcher/casts_data.json
  - matcher/index.html (inline EMBEDDED_DB)
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
import html as html_lib
import json
import os
import pathlib
import re
import time
import urllib.request

REPO_ROOT = pathlib.Path(os.environ.get("SYNC_REPO_ROOT") or pathlib.Path(__file__).resolve().parent.parent)
MATCHER_DIR = REPO_ROOT / "matcher"
CASTS_JSON_PATH = MATCHER_DIR / "casts_data.json"
INDEX_HTML_PATH = MATCHER_DIR / "index.html"

STORES_META = {
    "gotanda": {
        "key": "gotanda",
        "store_ja": "五反田",
        "brand": "五反田シンデレラ",
        "en_brand": "CINDERELLA GOTANDA",
        "emoji": "🍇",
        "base_url": "https://gotanda-cinderella.com",
        "tel": "03-5791-5400",
        "access": "JR五反田駅東口 徒歩3分（1階路面）",
        "price_note": "30分 ¥7,000〜（夜¥9,000）／指名料 ¥2,000",
        "line_promo": "公式LINE新規登録で2,000円OFF実施中",
    },
    "tachikawa": {
        "key": "tachikawa",
        "store_ja": "立川",
        "brand": "立川ビッグラブ",
        "en_brand": "BIG LOVE TACHIKAWA",
        "emoji": "🌊",
        "base_url": "https://tachikawa-biglove.com",
        "tel": "042-521-6226",
        "access": "JR立川駅南口 徒歩2分",
        "price_note": "30分 ¥7,000〜（夜¥9,000）／指名料 ¥2,000",
        "line_promo": "HP限定特別割引＆月替わりイベント開催中",
    },
    "hachioji": {
        "key": "hachioji",
        "store_ja": "八王子",
        "brand": "八王子アリス",
        "en_brand": "ALICE HACHIOJI",
        "emoji": "🌸",
        "base_url": "https://alice-hachiouji.com",
        "tel": "042-628-7015",
        "access": "JR八王子駅北口 徒歩1分",
        "price_note": "30分 ¥7,000〜（夜¥9,000）／指名料 ¥2,000",
        "line_promo": "公式LINE新規登録キャンペーン＆月間イベント開催中",
    },
}

MBTI_TYPE_LABELS = {
    "ESFP": "明るく親しみやすい愛嬌タイプ",
    "ENFP": "笑顔で和ませるムードメーカー",
    "ESFJ": "気配り上手な王道彼女タイプ",
    "ENFJ": "包容力のある優しいお姉さん系",
    "ISFP": "自然体で寄り添う癒やし系",
    "INFP": "おっとり素直なピュア系タイプ",
    "ISFJ": "礼儀正しく丁寧な清楚系タイプ",
    "INFJ": "透明感と落ち着きのある上品系",
    "ESTP": "華やかでノリの良い人気タイプ",
    "ENTP": "会話が弾む小悪魔ギャップ系",
    "ESTJ": "スマートに導く綺麗系タイプ",
    "ENTJ": "洗練された大人の美女タイプ",
    "ISTP": "自然体な色気のナチュラル美女",
    "INTP": "控えめな透明感と素顔の魅力系",
    "ISTJ": "凛とした清楚な大和撫子タイプ",
    "INTJ": "気品あふれるモデル系クール美女",
}

FW_MAP = str.maketrans(
    "ＥＩＮＳＴＦＪＰＡＭＢｅｉｎｓｔｆｊｐａｍｂ？：",
    "EINSTFJPAMBeinstfjpamb?:",
)
MBTI_RE = re.compile(r"(?<![A-Za-z])([EI][NS][TF][JP])(?:[-ー－][AT])?(?![A-Za-z])", re.I)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def fetch_url(url: str, timeout: int = 15, retries: int = 2) -> str:
    for attempt in range(retries):
        ts = int(time.time())
        sep = "&" if "?" in url else "?"
        req = urllib.request.Request(
            f"{url}{sep}_={ts}",
            headers={
                "User-Agent": UA,
                "Accept-Language": "ja,en;q=0.8",
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
            },
        )
        try:
            raw = urllib.request.urlopen(req, timeout=timeout).read()
            for enc in ("utf-8", "cp932", "euc_jp"):
                try:
                    return raw.decode(enc)
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", errors="ignore")
        except Exception as exc:
            if attempt + 1 < retries:
                time.sleep(0.8)
                continue
            print(f"[WARN] fetch failed for {url}: {exc}")
            return ""
    return ""


def clean_multiline(raw_html: str) -> str:
    if not raw_html:
        return ""
    s = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html_lib.unescape(s)
    lines = []
    for ln in re.split(r"\r\n|\r|\n", s):
        c = re.sub(r"[ \t\u3000]+", " ", ln).strip()
        if c:
            lines.append(c)
    return "\n".join(lines)


def clean_inline(raw_html: str) -> str:
    return re.sub(r"\s+", " ", clean_multiline(raw_html)).strip()


def parse_size_spec(size_str: str):
    s = size_str or ""
    m_t = re.search(r"T\s*(\d{3})", s, re.I)
    m_b = re.search(r"B?\s*(\d{2,3})\s*\(\s*([A-Z])\s*\)", s, re.I)
    m_w = re.search(r"W\s*(\d{2,3})", s, re.I)
    m_h = re.search(r"H\s*(\d{2,3})", s, re.I)
    return (
        int(m_t.group(1)) if m_t else None,
        int(m_b.group(1)) if m_b else None,
        m_b.group(2).upper() if m_b else "",
        int(m_w.group(1)) if m_w else None,
        int(m_h.group(1)) if m_h else None,
    )


def parse_schedule_map(html_txt: str) -> dict:
    mp = {}
    if not html_txt:
        return mp
    for m in re.finditer(r'<a\b[^>]*\bclass=["\'][^"\']*\bgirl-card\b[^"\']*["\'][^>]*>(.*?)</a>', html_txt, re.S | re.I):
        b = m.group(1)
        m_c = re.search(r"img/c/(\d+)_", b, re.I)
        cno = m_c.group(1) if m_c else ""
        m_n = re.search(r'<h3\b[^>]*\bclass=["\'][^"\']*\bgirl-name\b[^"\']*["\'][^>]*>(.*?)</h3>', b, re.S | re.I)
        nm = clean_inline(m_n.group(1)) if m_n else ""
        tm = "出勤予定"
        m_t = re.search(r"(\d{1,2}:\d{2}\s*[～~\-]\s*(?:\d{1,2}:\d{2}|LAST))", b, re.I)
        if m_t:
            tm = m_t.group(1).replace(" ", "")
        if cno:
            mp[f"cno:{cno}"] = tm
        if nm:
            mp[f"nm:{nm}"] = tm
    return mp


def parse_ranking_map(html_txt: str) -> dict:
    by_cno, by_name = {}, {}
    if not html_txt:
        return {"cno": by_cno, "name": by_name}
    for m in re.finditer(r'<section\b[^>]*\bclass=["\'][^"\']*\brankpage-item\b[^"\']*["\'][^>]*>(.*?)</section>', html_txt, re.S | re.I):
        rb = m.group(1)
        m_rno = re.search(r"No\.(\d+)", rb, re.I)
        if not m_rno:
            continue
        rnum = int(m_rno.group(1))
        m_c = re.search(r"img/c/(\d+)_", rb, re.I)
        if m_c:
            ck = m_c.group(1)
            if ck not in by_cno:
                by_cno[ck] = rnum
        m_nm = re.search(r'<h2\b[^>]*\bclass=["\'][^"\']*\brankpage-name\b[^"\']*["\'][^>]*>\s*([^<\s]+)', rb, re.S | re.I)
        if m_nm:
            nk = m_nm.group(1).strip()
            if nk and nk not in by_name:
                by_name[nk] = rnum
    return {"cno": by_cno, "name": by_name}


def parse_profile_detail(html_txt: str) -> dict:
    qas = []
    for m in re.finditer(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", html_txt, re.S | re.I):
        q = clean_inline(m.group(1))
        a = clean_inline(m.group(2))
        if q and a:
            qas.append([q, a])
    mgr = ""
    m_mgr = re.search(r'class=["\'][^"\']*profilepage-manager-inner[^"\']*["\'][^>]*>(.*?)</div>', html_txt, re.S | re.I)
    if m_mgr:
        mgr = clean_multiline(m_mgr.group(1))
    d0, d1 = "", ""
    m_tr = re.search(r'<table\b[^>]*\bclass=["\'][^"\']*\bschedule-table\b[^"\']*["\'][^>]*>.*?<tbody>\s*<tr>(.*?)</tr>', html_txt, re.S | re.I)
    if m_tr:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", m_tr.group(1), re.S | re.I)
        if len(tds) >= 1:
            v0 = clean_inline(tds[0])
            if v0 and "休" not in v0 and v0 != "-":
                d0 = v0
        if len(tds) >= 2:
            v1 = clean_inline(tds[1])
            if v1 and "休" not in v1 and v1 != "-":
                d1 = v1
    return {"qa": qas, "manager_comment": mgr, "sched_d0": d0, "sched_d1": d1}


def infer_personality_and_mbti(cast_obj: dict, copy_text: str, mgr_comment: str, card_mbti: str) -> dict:
    qa_flat = " / ".join(f"{q}:{a}" for q, a in (cast_obj.get("qa") or []) if a)
    full_blob = "\n".join([
        cast_obj.get("tagline") or "",
        copy_text or "",
        mgr_comment or "",
        qa_flat,
    ])
    norm_ascii = full_blob.translate(FW_MAP)

    explicit_mbti = card_mbti.upper() if card_mbti else ""
    if not explicit_mbti:
        m_exp = MBTI_RE.search(norm_ascii)
        if m_exp:
            explicit_mbti = m_exp.group(1).upper()

    def count_hits(words):
        return sum(wt for w, wt in words if w in full_blob)

    e_hits = count_hits([
        ("元気", 3), ("明る", 3), ("ニコニコ", 2), ("笑顔", 2), ("愛嬌", 3),
        ("ノリ", 3), ("ギャル", 4), ("楽しい", 2), ("楽しく", 2), ("トーク", 3),
        ("おしゃべり", 3), ("人懐っこ", 3), ("フレンドリー", 3), ("盛り上", 3),
        ("太陽", 2), ("活発", 2), ("スノーボード", 2), ("お酒", 2), ("旅行", 1),
    ])
    i_hits = count_hits([
        ("清楚", 3), ("おっとり", 4), ("落ち着", 3), ("控えめ", 3), ("大人し", 3),
        ("上品", 2), ("礼儀", 2), ("黒髪", 2), ("透明感", 2), ("聞き上手", 3),
        ("初々し", 3), ("恥じら", 3), ("ピュア", 2), ("純白", 2), ("静か", 2),
        ("家", 2), ("ドラマ", 1), ("アニメ", 2), ("読書", 2), ("カフェ", 1),
    ])
    n_hits = count_hits([
        ("アイドル", 3), ("天使", 3), ("ヒロイン", 3), ("映画", 2), ("奇跡", 2),
        ("小悪魔", 4), ("オーラ", 3), ("高嶺の花", 3), ("唯一無二", 2), ("カリスマ", 3),
        ("ギャップ", 3), ("魅惑", 2), ("中毒", 2), ("沼", 3), ("芸能人", 3), ("宝石", 2),
    ])
    s_hits = count_hits([
        ("素直", 3), ("自然体", 3), ("親しみ", 3), ("安心", 3), ("家庭的", 3),
        ("丁寧", 2), ("気遣い", 3), ("寄り添", 3), ("居心地", 3), ("健康的", 2),
        ("ご飯", 2), ("料理", 2), ("食べ", 1), ("まじめ", 2), ("真面目", 2), ("一途", 2),
    ])
    f_hits = count_hits([
        ("癒し", 3), ("癒や", 3), ("甘え", 4), ("優し", 3), ("彼女", 3),
        ("恋人", 3), ("イチャ", 3), ("包み込", 3), ("おもてなし", 2), ("献身", 3),
        ("ぬくもり", 2), ("好き♡", 2), ("会いに来て", 2), ("愛情", 2), ("密着", 3),
    ])
    t_hits = count_hits([
        ("クール", 4), ("モデル", 3), ("綺麗系", 3), ("スレンダー", 2), ("凛と", 3),
        ("スマート", 3), ("知的", 3), ("大人っぽ", 3), ("洗練", 2), ("芯が通", 3),
        ("美脚", 2), ("シルエット", 2), ("テクニック", 3), ("実力派", 2),
    ])
    j_hits = count_hits([
        ("リード", 4), ("お姉さん", 4), ("積極的", 3), ("責め", 4), ("引っ張", 3),
        ("包容力", 3), ("任せ", 2), ("しっかり", 2), ("看板", 2), ("エース", 2),
    ])
    p_hits = count_hits([
        ("M好き", 4), ("M気質", 4), ("ドM", 4), ("天然", 3), ("妹", 3),
        ("あどけな", 3), ("小動物", 4), ("未経験", 3), ("守ってあげたい", 4),
        ("甘えん坊", 3), ("マイペース", 3), ("うぶ", 3), ("ウブ", 3), ("童顔", 2),
    ])

    for q, a in (cast_obj.get("qa") or []):
        if a and ("S" in q or "M" in q or "リード" in q):
            a_up = a.translate(str.maketrans("ＳＭｓｍ", "SMSM")).upper()
            if ("M" in a_up and "S" not in a_up) or "されたい" in a or "受け身" in a:
                p_hits += 5
            elif ("S" in a_up and "M" not in a_up) or "したい" in a or "責め" in a:
                j_hits += 5

    seed = max(1, int(cast_obj.get("cno") or 1))

    def pct(pos, neg, bias):
        tot = pos + neg
        if tot == 0:
            return 50 + bias
        raw = int(round((pos / tot) * 100))
        return max(18, min(88, raw + bias))

    e_sc = pct(e_hits, i_hits, ((seed * 7) % 11) - 5)
    n_sc = pct(n_hits, s_hits, ((seed * 13) % 11) - 5)
    f_sc = pct(f_hits + 2, t_hits, ((seed * 17) % 11) - 5)
    j_sc = pct(j_hits, p_hits, ((seed * 23) % 11) - 5)

    if explicit_mbti:
        mbti = explicit_mbti
        mbti_src = "explicit"
        e_sc = max(62, min(92, int(round(51 + 0.35 * e_sc)))) if mbti[0] == "E" else min(38, max(12, int(round(14 + 0.35 * e_sc))))
        n_sc = max(62, min(92, int(round(51 + 0.35 * n_sc)))) if mbti[1] == "N" else min(38, max(12, int(round(14 + 0.35 * n_sc))))
        f_sc = max(62, min(92, int(round(51 + 0.35 * f_sc)))) if mbti[2] == "F" else min(38, max(12, int(round(14 + 0.35 * f_sc))))
        j_sc = max(62, min(92, int(round(51 + 0.35 * j_sc)))) if mbti[3] == "J" else min(38, max(12, int(round(14 + 0.35 * j_sc))))
    else:
        mbti = ("E" if e_sc >= 50 else "I") + ("N" if n_sc >= 50 else "S") + ("F" if f_sc >= 50 else "T") + ("J" if j_sc >= 50 else "P")
        mbti_src = "inferred"

    tags = []
    h = cast_obj.get("height")
    cup = cast_obj.get("cup") or ""
    if isinstance(h, int):
        if h <= 153:
            tags.append(f"小柄{h}cm")
        elif h >= 162:
            tags.append(f"高身長{h}cm")
    if cup:
        if cup in ("F", "G", "H", "I", "J"):
            tags.append(f"迫力{cup}カップ")
        elif cup == "E":
            tags.append("美巨乳Eカップ")
        elif cup in ("C", "D"):
            tags.append(f"美乳{cup}カップ")
        elif cup in ("A", "B"):
            tags.append("華奢スレンダー")

    tag_rules = [
        ("愛嬌・笑顔◎", ["愛嬌", "ニコニコ", "笑顔", "元気"]),
        ("清楚・透明感", ["清楚", "透明感", "黒髪", "純白", "上品"]),
        ("癒やし包み込み", ["癒し", "癒や", "包み込", "優し"]),
        ("恋人イチャ感", ["彼女", "恋人", "イチャ", "密着", "人懐っこ"]),
        ("守りたいピュア感", ["未経験", "初々し", "小動物", "守ってあげたい", "あどけな"]),
        ("M気質・素直", ["M好き", "M気質", "ドM"]),
        ("お姉さんリード", ["お姉さん", "リード", "包容力", "責め"]),
        ("会話盛り上げ上手", ["トーク", "おしゃべり", "話して", "盛り上"]),
        ("ギャル・華やか", ["ギャル", "ノリ"]),
    ]
    for label, kws in tag_rules:
        if len(tags) >= 5:
            break
        if any(kw in full_blob for kw in kws):
            tags.append(label)

    summary_line = ""
    src_txt = copy_text or mgr_comment
    if src_txt:
        raw_lines = [ln.strip() for ln in src_txt.splitlines() if ln.strip()]
        for li, ln in enumerate(raw_lines):
            if any(x in ln for x in ("面接官", "～～", "ご予約", "お問い合わせ", "【", "×")):
                continue
            if re.search(r"[、，のとがはをにでへもや「『（(]$", ln) and (li + 1) < len(raw_lines):
                joined = ln.rstrip() + raw_lines[li + 1]
                if len(joined) <= 54:
                    ln = joined
            if 12 <= len(ln) <= 54:
                if re.search(r"[、，のとがはをにでへもや「『（(]$", ln):
                    ln = ln.rstrip("、， ") + "…"
                summary_line = ln
                break
        if not summary_line:
            flat = re.sub(r"\s+", " ", src_txt).strip()
            m_sent = re.match(r"^(.{12,48}?[。！!？?♪♡❤])", flat)
            if m_sent:
                summary_line = m_sent.group(1)
            else:
                summary_line = flat[:44].rstrip("、， ") + "…"

    return {
        "mbti": mbti,
        "mbti_label": MBTI_TYPE_LABELS.get(mbti, "明るく親しみやすい愛嬌タイプ"),
        "mbti_source": mbti_src,
        "axes": {"e": e_sc, "n": n_sc, "f": f_sc, "j": j_sc},
        "feature_tags": tags[:4],
        "highlight": summary_line or cast_obj.get("highlight") or "",
    }


def main():
    existing_db = {"stores": {}}
    if CASTS_JSON_PATH.is_file():
        try:
            existing_db = json.loads(CASTS_JSON_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass

    jst = timezone(timedelta(hours=9))
    synced_at = datetime.now(jst).strftime("%Y-%m-%d %H:%M")

    # 1. Fetch tier-1 pages (cast.php, schedule.php?sch=0/1, ranking.php) in parallel
    tier1_urls = {}
    for sk, meta in STORES_META.items():
        b = meta["base_url"]
        tier1_urls[f"{sk}:cast"] = f"{b}/cast.php"
        tier1_urls[f"{sk}:sch0"] = f"{b}/schedule.php?sch=0"
        tier1_urls[f"{sk}:sch1"] = f"{b}/schedule.php?sch=1"
        tier1_urls[f"{sk}:rank"] = f"{b}/ranking.php"

    tier1_html = {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = {ex.submit(fetch_url, u, 15): k for k, u in tier1_urls.items()}
        for f in as_completed(futs):
            tier1_html[futs[f]] = f.result()

    parsed_by_store = {}
    extra_by_key = {}
    prof_urls = {}

    for sk, meta in STORES_META.items():
        base = meta["base_url"]
        cast_html = tier1_html.get(f"{sk}:cast", "")
        cards = list(re.finditer(r'<a\b([^>]*\bclass=["\'][^"\']*\bgirl-card\b[^"\']*["\'][^>]*)>(.*?)</a>', cast_html, re.S | re.I))
        if not cards:
            parsed_by_store[sk] = None
            continue

        sch0 = parse_schedule_map(tier1_html.get(f"{sk}:sch0", ""))
        sch1 = parse_schedule_map(tier1_html.get(f"{sk}:sch1", ""))
        ranks = parse_ranking_map(tier1_html.get(f"{sk}:rank", ""))

        prev_by_cno = {
            str(c.get("cno")): c
            for c in (existing_db.get("stores", {}).get(sk, {}).get("casts") or [])
        }

        store_casts = []
        seen_cnos = set()

        for cm in cards:
            a_attrs, body = cm.group(1), cm.group(2)
            m_href = re.search(r'\bhref=["\']([^"\']*)["\']', a_attrs, re.I)
            href = html_lib.unescape(m_href.group(1)).strip() if m_href else ""

            m_nm = re.search(r'<h3\b[^>]*\bclass=["\'][^"\']*\bgirl-name\b[^"\']*["\'][^>]*>(.*?)</h3>', body, re.S | re.I)
            if not m_nm:
                continue
            raw_title = clean_inline(m_nm.group(1))
            if not raw_title or "体験入店" in raw_title:
                continue

            disp_no, girl_name = "", raw_title
            m_no = re.match(r"^No\.?\s*(\d+)?\s*(.+)$", raw_title, re.I)
            if m_no:
                disp_no = f"No.{m_no.group(1)}" if m_no.group(1) else ""
                girl_name = m_no.group(2).strip()
            if not girl_name or "体験入店" in girl_name:
                continue

            cno, rel_img = "", ""
            m_img = re.search(r'<img\b[^>]*\bsrc=["\'](\./img/c/(\d+)_[^"\']+)["\']', body, re.I)
            if m_img:
                rel_img, cno = m_img.group(1), m_img.group(2)
            else:
                m_vid = re.search(r"\./img/c/(\d+)_", body, re.I)
                if m_vid:
                    cno = m_vid.group(1)
                    rel_img = f"./img/c/{cno}_2.jpg"
                else:
                    m_q = re.search(r"[?&]cno=(\d+)", a_attrs + " " + body, re.I)
                    if m_q:
                        cno = m_q.group(1)
                        rel_img = f"./img/c/{cno}_2.jpg"

            if not cno or cno in seen_cnos:
                continue

            size_raw, card_mbti = "", ""
            for m_sz in re.finditer(r'<div\b[^>]*\bclass=["\'][^"\']*\bgirl-size\b[^"\']*["\'][^>]*>(.*?)</div>', body, re.S | re.I):
                txt_sz = clean_inline(m_sz.group(1))
                if not txt_sz:
                    continue
                norm_sz = txt_sz.translate(FW_MAP)
                if "MBTI" in norm_sz.upper() or not re.search(r"T\s*\d{3}", norm_sz, re.I):
                    mm = MBTI_RE.search(norm_sz)
                    if mm:
                        card_mbti = mm.group(1).upper()
                    if "MBTI" in norm_sz.upper():
                        continue
                if not size_raw and (re.search(r"T\s*\d{3}", norm_sz, re.I) or "?" in norm_sz):
                    size_raw = txt_sz

            if size_raw and "?" in size_raw and not re.search(r"\d{3}", size_raw):
                continue

            seen_cnos.add(cno)
            height, bust, cup, waist, hip = parse_size_spec(size_raw)

            m_tg = re.search(r'<div\b[^>]*\bclass=["\'][^"\']*\bgirl-tags-inner\b[^"\']*["\'][^>]*>\s*<span>(.*?)</span>', body, re.S | re.I)
            tagline = clean_inline(m_tg.group(1)) if m_tg else ""

            card_shift = ""
            m_sc = re.search(r'<span\b[^>]*\bclass=["\'][^"\']*\bgirl-schedule-tag\b[^"\']*["\'][^>]*>\s*(?:<span[^>]*>.*?</span>)?\s*([^<]+)</span>', body, re.S | re.I)
            if m_sc:
                card_shift = re.sub(r"^本日出勤[:：]?\s*", "", clean_inline(m_sc.group(1))).strip()
            today_shift = card_shift or sch0.get(f"cno:{cno}") or sch0.get(f"nm:{raw_title}") or ""
            tomorrow_shift = sch1.get(f"cno:{cno}") or sch1.get(f"nm:{raw_title}") or ""

            m_cp = re.search(r'<div\b[^>]*\bclass=["\'][^"\']*\bgirl-media-copy-inner\b[^"\']*["\'][^>]*>\s*<p>(.*?)</p>', body, re.S | re.I)
            copy_text = clean_multiline(m_cp.group(1)) if m_cp else ""

            badges = []
            if "osusume.png" in body:
                badges.append("おすすめ")
            if "shimei.png" in body:
                badges.append("特別指名")
            low_body = body.lower()
            if "new" in low_body and "new_face" not in low_body:
                badges.append("NEW")

            rk = ranks["cno"].get(cno) or ranks["name"].get(girl_name)
            photo_url = base.rstrip("/") + "/" + rel_img.lstrip("./")
            profile_url = f"{base.rstrip('/')}/profile.php?cno={cno}"
            detail_url = href if href.startswith(("http://", "https://")) else (prev_by_cno.get(cno, {}).get("detail_url") or profile_url)

            ck = f"{sk}:{cno}"
            extra_by_key[ck] = {
                "copy_text": copy_text,
                "card_mbti": card_mbti,
                "prev": prev_by_cno.get(cno, {}),
            }
            prof_urls[ck] = profile_url

            store_casts.append({
                "store_key": sk,
                "cno": cno,
                "disp_no": disp_no,
                "name": girl_name,
                "size_text": size_raw or f"T{height or '-'} B{bust or '-'}({cup or '-'}) W{waist or '-'} H{hip or '-'}",
                "height": height,
                "bust": bust,
                "cup": cup,
                "waist": waist,
                "hip": hip,
                "tagline": tagline,
                "today_shift": today_shift,
                "tomorrow_shift": tomorrow_shift,
                "rank": rk,
                "badges": badges,
                "photo_url": photo_url,
                "profile_url": profile_url,
                "detail_url": detail_url,
                "qa": prev_by_cno.get(cno, {}).get("qa") or [],
                "highlight": prev_by_cno.get(cno, {}).get("highlight") or "",
            })

        parsed_by_store[sk] = store_casts

    # 2. Fetch profile.php for brand-new casts + rotating batch of existing casts (gentle concurrency)
    new_prof_keys = [
        ck for ck in prof_urls
        if not extra_by_key[ck]["prev"]
    ]
    existing_prof_keys = [ck for ck in prof_urls if ck not in new_prof_keys]
    slot_idx = int(time.time() // (3 * 3600))
    batch_size = 15
    if existing_prof_keys:
        start = (slot_idx * batch_size) % len(existing_prof_keys)
        rotated = (existing_prof_keys[start:] + existing_prof_keys[:start])[:batch_size]
    else:
        rotated = []
    selected_prof_keys = new_prof_keys + rotated

    prof_html = {}
    if selected_prof_keys:
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(fetch_url, prof_urls[ck], 15, 2): ck for ck in selected_prof_keys}
            for f in as_completed(futs):
                prof_html[futs[f]] = f.result()

    # 3. Assemble final stores payload
    final_stores = {}
    for sk, meta in STORES_META.items():
        casts_list = parsed_by_store.get(sk)
        if casts_list:
            for c in casts_list:
                ck = f"{sk}:{c['cno']}"
                ext = extra_by_key[ck]
                p_raw = prof_html.get(ck, "")
                mgr_comment = ""
                if p_raw:
                    det = parse_profile_detail(p_raw)
                    if det["qa"]:
                        c["qa"] = det["qa"]
                    mgr_comment = det["manager_comment"]
                    if not c["today_shift"] and det["sched_d0"]:
                        c["today_shift"] = det["sched_d0"]
                    if not c["tomorrow_shift"] and det["sched_d1"]:
                        c["tomorrow_shift"] = det["sched_d1"]
                inf = infer_personality_and_mbti(c, ext["copy_text"], mgr_comment, ext["card_mbti"])
                c.update(inf)
            final_stores[sk] = {"meta": meta, "casts": casts_list}
        elif sk in existing_db.get("stores", {}):
            print(f"[WARN] Keeping previous cached roster for {sk} due to empty fetch")
            final_stores[sk] = existing_db["stores"][sk]
        else:
            final_stores[sk] = {"meta": meta, "casts": []}

        exp_cnt = sum(1 for c in final_stores[sk]["casts"] if c.get("mbti_source") == "explicit")
        td_cnt = sum(1 for c in final_stores[sk]["casts"] if c.get("today_shift"))
        rk_cnt = sum(1 for c in final_stores[sk]["casts"] if c.get("rank"))
        print(f"[{sk}] total={len(final_stores[sk]['casts'])}, today={td_cnt}, explicit_mbti={exp_cnt}, ranked={rk_cnt}")

    out_db = {"synced_at": synced_at, "stores": final_stores}
    CASTS_JSON_PATH.write_text(json.dumps(out_db, ensure_ascii=False, indent=2), encoding="utf-8")

    if INDEX_HTML_PATH.is_file():
        html_src = INDEX_HTML_PATH.read_text(encoding="utf-8")
        compact = json.dumps(out_db, ensure_ascii=False, separators=(",", ":"))
        new_html, n = re.subn(
            r"const EMBEDDED_DB = \{.*?\};",
            lambda _: f"const EMBEDDED_DB = {compact};",
            html_src,
            count=1,
            flags=re.S,
        )
        if n != 1:
            raise RuntimeError("Failed to locate EMBEDDED_DB in matcher/index.html")
        INDEX_HTML_PATH.write_text(new_html, encoding="utf-8")

    print(f"Synced successfully at {synced_at} JST")


if __name__ == "__main__":
    main()
