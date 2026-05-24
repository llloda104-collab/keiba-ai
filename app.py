from flask import Flask, render_template, request, jsonify
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import requests
import fitz  # PyMuPDF
import re
import io
import csv
import os
from datetime import datetime

app = Flask(__name__)

JRA_RPDF_URL = "https://www.jra.go.jp/keiba/rpdf/"

VENUES = ["札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"
}

def log_print(*args):
    print("[jra-mobile]", *args, flush=True)

def list_jra_pdfs():
    res = requests.get(JRA_RPDF_URL, headers=HEADERS, timeout=20)
    res.raise_for_status()
    soup = BeautifulSoup(res.content, "html.parser")

    links = []
    for a in soup.find_all("a"):
        text = a.get_text(" ", strip=True)
        href = a.get("href") or ""
        if not href:
            continue
        if ".pdf" not in href.lower():
            continue

        url = urljoin(JRA_RPDF_URL, href)
        venue = next((v for v in VENUES if v in text), None)
        if venue:
            links.append({
                "venue": venue,
                "title": text,
                "url": url,
            })
    return links

def pick_pdf_for_venue(venue):
    links = list_jra_pdfs()
    candidates = [x for x in links if x["venue"] == venue]
    if not candidates:
        return None, links
    # 基本は一番上が最新の開催PDF
    return candidates[0], links

def download_pdf(url):
    res = requests.get(url, headers=HEADERS, timeout=30)
    res.raise_for_status()
    return res.content

def extract_text_from_pdf_bytes(pdf_bytes):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pages = []
    for i, page in enumerate(doc, start=1):
        text = page.get_text("text")
        pages.append(f"\n--- page {i} ---\n{text}")
    return "\n".join(pages)

def extract_race_block(text, race_no):
    # JRA PDFは表組みで崩れるため、まず「11R」「11 レース」「第11競走」系を広く探す
    patterns = [
        rf"(^|\n)\s*{race_no}R\b",
        rf"(^|\n)\s*{race_no}\s*レース",
        rf"(^|\n)\s*第\s*{race_no}\s*競走",
        rf"(^|\n)\s*{race_no}\s*Ｒ",
    ]

    starts = []
    for pat in patterns:
        for m in re.finditer(pat, text, flags=re.MULTILINE):
            starts.append(m.start())

    if not starts:
        return text

    start = min(starts)

    next_starts = []
    for n in range(int(race_no) + 1, 13):
        for pat in [rf"(^|\n)\s*{n}R\b", rf"(^|\n)\s*{n}\s*レース", rf"(^|\n)\s*第\s*{n}\s*競走", rf"(^|\n)\s*{n}\s*Ｒ"]:
            m = re.search(pat, text[start+20:], flags=re.MULTILINE)
            if m:
                next_starts.append(start + 20 + m.start())
    end = min(next_starts) if next_starts else len(text)
    return text[start:end]

def parse_horses_from_text(text):
    rows = []
    seen = set()

    # 代表的な行:
    # 1 サンプルホース 牡3 57.0 騎手名
    # 表が崩れても馬番+馬名だけは拾えるようにする
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw.strip())
        if not line:
            continue

        m = re.match(r"^(\d{1,2})\s+([ァ-ヴーA-Za-z0-9一-龠ぁ-ん・ー]{2,})(?:\s+(.+))?$", line)
        if not m:
            # 枠番 馬番 馬名 のように2つ数字が並ぶケース
            m2 = re.match(r"^\d\s+(\d{1,2})\s+([ァ-ヴーA-Za-z0-9一-龠ぁ-ん・ー]{2,})(?:\s+(.+))?$", line)
            if not m2:
                continue
            no, name, rest = m2.groups()
        else:
            no, name, rest = m.groups()

        try:
            no_int = int(no)
        except:
            continue
        if not (1 <= no_int <= 18):
            continue
        if no in seen:
            continue
        if name in ["馬名", "馬番", "枠番", "騎手", "斤量"]:
            continue

        # 余計な見出しっぽいもの除外
        if len(name) < 2 or "レース" in name or "発走" in name:
            continue

        seen.add(no)

        rest = rest or ""
        weight = ""
        wm = re.search(r"(5[0-9](?:\.\d)?|4[89](?:\.\d)?)", rest)
        if wm:
            weight = wm.group(1)

        jockey = ""
        # 斤量の後ろに出やすい騎手名を雑抽出
        jm = re.search(r"(?:5[0-9](?:\.\d)?|4[89](?:\.\d)?)\s*([ァ-ヴー一-龠・]{2,6})", rest)
        if jm:
            jockey = jm.group(1)
        else:
            jm = re.search(r"([ァ-ヴー一-龠・]{2,6})", rest)
            if jm:
                jockey = jm.group(1)

        idx = len(rows)
        style = ["逃げ", "先行", "差し", "追込"][idx % 4]

        rows.append({
            "馬番": no,
            "馬名": name,
            "騎手": jockey,
            "斤量": weight or "57",
            "脚質": style,
            "単勝オッズ": str(round(4.0 + idx * 1.7, 1)),
            "近走指数": "70",
            "上がり指数": "70",
            "調教": "70",
            "馬場適性": "70",
            "距離適性": "70",
        })

    rows.sort(key=lambda r: int(r["馬番"]))
    return rows

def rows_to_csv(rows):
    if not rows:
        return ""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()

def parse_csv_text(text):
    f = io.StringIO(text)
    reader = csv.DictReader(f)
    return [dict(row) for row in reader]

def score_horses(rows, track="normal", pace="middle", course="tokyo_turf"):
    def n(v, default=70):
        try:
            return float(v)
        except:
            return default

    def style_score(style):
        style = style or ""
        if pace == "slow":
            return 88 if "逃" in style else 84 if "先" in style else 74 if "差" in style else 68
        if pace == "high":
            return 64 if "逃" in style else 73 if "先" in style else 86 if "差" in style else 83
        return 78 if "逃" in style else 82 if "先" in style else 82 if "差" in style else 76

    scored = []
    for r in rows:
        odds = n(r.get("単勝オッズ"), 20)
        recent = n(r.get("近走指数"))
        agari = n(r.get("上がり指数"))
        choko = n(r.get("調教"))
        baba = n(r.get("馬場適性"))
        dist = n(r.get("距離適性"))
        weight = n(r.get("斤量"), 57)

        ability = recent*.36 + agari*.25 + choko*.15 + dist*.16 + baba*.08
        p = style_score(r.get("脚質", ""))

        if course == "tokyo_turf" and agari >= 82:
            ability += 2.5
        if track == "fast" and ("逃" in r.get("脚質", "") or "先" in r.get("脚質", "")):
            p += 2
        if track != "fast" and "差" in r.get("脚質", ""):
            p += 2

        value = max(45, min(90, 60 + (odds - 6) * 1.1))
        total = max(0, min(100, ability*.58 + p*.22 + value*.15 + (57 - weight)*.8))

        rr = dict(r)
        rr["総合"] = round(total, 1)
        rr["コメント"] = "軸候補" if total >= 80 else "穴妙味あり" if value >= 78 else "展開向き" if p >= 85 else "相手候補"
        scored.append(rr)

    return sorted(scored, key=lambda x: x["総合"], reverse=True)

def make_tickets(ranked):
    if not ranked:
        return []
    axis = ranked[0]
    def nos(items):
        return ",".join(str(x.get("馬番")) for x in items if x.get("馬番"))
    return [
        {"type": "3連単 1着固定流し", "budget": 10000, "bet": f'{axis["馬番"]} → {nos(ranked[1:5])} → {nos(ranked[1:7])}'},
        {"type": "3連複 1頭軸流し", "budget": 10000, "bet": f'{axis["馬番"]} － {nos(ranked[1:8])}'},
        {"type": "馬連 1頭流し", "budget": 5000, "bet": f'{axis["馬番"]} － {nos(ranked[1:6])}'},
        {"type": "ワイド 1頭軸", "budget": 5000, "bet": f'{axis["馬番"]} － {nos(ranked[1:6])}'},
    ]

@app.route("/")
def index():
    today = datetime.now().strftime("%Y-%m-%d")
    return render_template("index.html", venues=VENUES, today=today)

@app.route("/api/list-pdfs")
def api_list_pdfs():
    try:
        return jsonify({"ok": True, "items": list_jra_pdfs()})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/api/fetch-jra", methods=["POST"])
def api_fetch_jra():
    data = request.json or {}
    venue = data.get("venue")
    race = str(data.get("race", "11"))

    try:
        target, all_links = pick_pdf_for_venue(venue)
        if not target:
            return jsonify({
                "ok": False,
                "error": f"{venue}の開催場別PDFがJRAページに見つかりませんでした。",
                "available": all_links
            }), 404

        pdf_bytes = download_pdf(target["url"])
        full_text = extract_text_from_pdf_bytes(pdf_bytes)
        race_text = extract_race_block(full_text, race)
        rows = parse_horses_from_text(race_text)
        csv_text = rows_to_csv(rows)

        return jsonify({
            "ok": True,
            "source": target,
            "race": race,
            "chars": len(full_text),
            "race_chars": len(race_text),
            "rows": rows,
            "csv": csv_text,
            "raw_preview": race_text[:4000],
            "note": "JRAのPDF表組みは崩れる場合があります。CSV欄で補正してからシミュレーションしてください。"
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/api/parse-upload", methods=["POST"])
def api_parse_upload():
    if "pdf" not in request.files:
        return jsonify({"ok": False, "error": "PDFファイルがありません"}), 400
    race = str(request.form.get("race", "11"))
    file = request.files["pdf"]
    try:
        pdf_bytes = file.read()
        full_text = extract_text_from_pdf_bytes(pdf_bytes)
        race_text = extract_race_block(full_text, race)
        rows = parse_horses_from_text(race_text)
        return jsonify({
            "ok": True,
            "rows": rows,
            "csv": rows_to_csv(rows),
            "raw_preview": race_text[:4000]
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/api/simulate", methods=["POST"])
def api_simulate():
    data = request.json or {}
    try:
        rows = parse_csv_text(data.get("csv", ""))
        ranked = score_horses(
            rows,
            track=data.get("track", "normal"),
            pace=data.get("pace", "middle"),
            course=data.get("course", "tokyo_turf")
        )
        return jsonify({"ok": True, "ranked": ranked, "tickets": make_tickets(ranked)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5050"))
    app.run(host="0.0.0.0", port=port, debug=True)
