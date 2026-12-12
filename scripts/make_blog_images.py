"""블로그용 이미지(PNG)를 만듭니다. index.html 안의 데이터를 읽어 blog/ 폴더에 저장합니다.

    python scripts/make_blog_images.py

필요: pip install playwright && playwright install chromium (한글 글꼴 필요)
"""
import datetime as dt
import html
import json
import os
import re
import statistics

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "blog")
WIDTH = 1080
SALE, JEONSE = "#257de0", "#f47230"


def load():
    with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
        raw = re.search(r"const RAW=(\{.*?\});\n", f.read(), re.S).group(1)
    with open(os.path.join(ROOT, "blog_config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    return json.loads(raw), cfg


def won(v):
    v = int(round(v))
    e, r = divmod(v, 10000)
    if e:
        return f"{e}억" + (f" {r:,}만" if r else "")
    return f"{r:,}만"


def esc(s):
    return html.escape(str(s))


PAGE = """<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}}
body{{width:{w}px;background:#fff;font-family:"NanumGothic","Noto Sans CJK KR","Apple SD Gothic Neo",sans-serif;color:#191919}}
.wrap{{padding:44px 48px 0}}
.tag{{display:inline-block;background:#1a1a1a;color:#ffdf5d;font-weight:800;font-size:20px;padding:6px 14px;border-radius:8px}}
h1{{font-size:40px;font-weight:900;margin:16px 0 6px;letter-spacing:-.02em;line-height:1.25}}
.sub{{font-size:21px;color:#555;margin-bottom:22px}}
.sum{{display:flex;gap:14px;margin-bottom:20px}}
.sum div{{flex:1;background:#f6f6f4;border-radius:14px;padding:16px 18px}}
.sum small{{display:block;font-size:17px;color:#666}}
.sum b{{font-size:34px;font-weight:900}}
table{{width:100%;border-collapse:collapse;font-size:20px}}
th{{text-align:left;font-size:16px;color:#666;font-weight:700;padding:10px 8px;border-bottom:2px solid #191919}}
td{{padding:12px 8px;border-bottom:1px solid #e6e6e2;vertical-align:top}}
td.r,th.r{{text-align:right}}
.apt{{font-weight:800;font-size:21px}} .mut{{display:block;font-size:15px;color:#777;margin-top:2px}}
.px{{font-weight:800;white-space:nowrap}}
.up{{color:#d03b3c;font-weight:800;white-space:nowrap}} .dn{{color:#1757ac;font-weight:800;white-space:nowrap}} .eq{{color:#777;font-weight:700}}
.foot{{margin-top:26px;background:#0b2190;color:#fff;display:flex;justify-content:space-between;align-items:center;padding:20px 48px;font-size:18px}}
.foot b{{font-size:22px}}
.note{{font-size:16px;color:#777;margin-top:14px;line-height:1.5}}
</style></head><body><div class="wrap">{body}</div>
<div class="foot"><b>광교중앙역 광개토부동산</b><span>자료: 국토교통부 실거래가 · {updated} 기준</span></div></body></html>"""


def shot(page, body, updated, path):
    page.set_content(PAGE.format(w=WIDTH, body=body, updated=updated))
    page.wait_for_timeout(150)
    page.screenshot(path=path, full_page=True)


def window_of(meta):
    """자료의 월 칸(1~12) → (연, 월). 최근 12개월 형식(meta.ym)과 예전 형식(그해 1~12월) 모두 읽습니다."""
    if meta.get("ym"):
        return [(int(s[:4]), int(s[5:7])) for s in meta["ym"]]
    return [(meta["year"], m) for m in range(1, 13)]


def period_label(meta):
    w = window_of(meta)[:meta.get("months", 12)]
    (y0, m0), (y1, m1) = w[0], w[-1]
    return f"{y0}.{m0}~{y1}.{m1}" if y0 != y1 else f"{y0}년 {m0}~{m1}월"


def fresh_week(data):
    """최근 7일 새로 등록된 거래(자동 갱신 기록). 없으면 최근 7일 계약 거래로 대신합니다."""
    meta, G = data["meta"], data["g"]
    if meta.get("fresh7"):
        return "new", [dict(reg=e[0], kind=e[1], gu=e[2], dong=e[3], apt=e[4], y=e[5], m=e[6], d=e[7],
                            a=e[8], f=e[9], v=e[10], p=e[11] or None, b=e[12] if len(e) > 12 else "") for e in meta["fresh7"]]
    win = window_of(meta)
    day_of = lambda x: dt.date(*win[x[0] - 1], x[1])
    rows = []
    for gu, ds in G.items():
        for dong, aps in ds.items():
            for apt, o in aps.items():
                for x in o["s"]:
                    rows.append((gu, dong, apt, x))
    last = max(day_of(x) for *_, x in rows)
    start = last - dt.timedelta(days=6)
    out = []
    for gu, dong, apt, x in rows:
        day = day_of(x)
        if day < start:
            continue
        cands = [y for y in G[gu][dong][apt]["s"] if int(y[2]) == int(x[2]) and day_of(y) < day]
        p = max(cands, key=lambda y: (y[0], y[1])) if cands else None
        out.append(dict(reg=None, kind=0, gu=gu, dong=dong, apt=apt, y=day.year, m=day.month, d=x[1], a=x[2], f=x[3], v=x[4],
                        p=[*win[p[0] - 1], p[1], p[2], p[3], p[4]] if p else None))
    out.sort(key=lambda i: (i["y"], i["m"], i["d"]))
    return "recent", out


def weekly_image(page, data, conf, mode, items, path):
    meta = data["meta"]
    sel = [i for i in items if i["kind"] == 0
           and (not conf.get("gu") or i["gu"] == conf["gu"])
           and (not conf.get("dongs") or i["dong"] in conf["dongs"])]
    sel.sort(key=lambda i: (i["y"], i["m"], i["d"], i["v"]), reverse=True)
    cmp_ = [i for i in sel if i["p"]]
    ups = sum(1 for i in cmp_ if i["v"] > i["p"][5])
    downs = sum(1 for i in cmp_ if i["v"] < i["p"][5])
    if mode == "new":   # 등록(갱신)일 기준 7일
        upd = dt.date.fromisoformat(meta["updated"])
        start, end = upd - dt.timedelta(days=6), upd
    else:               # 계약일 기준 7일: 실제 자료의 마지막 계약일에서 거꾸로
        win = window_of(meta)
        allday = [dt.date(*win[x[0] - 1], x[1]) for g in data["g"].values() for ds in g.values() for o in ds.values() for x in o["s"]]
        end = max(allday) if allday else dt.date.fromisoformat(meta["updated"])
        start = end - dt.timedelta(days=6)
    period = f"{start.month}/{start.day}~{end.month}/{end.day}"
    head = "최근 7일 새로 등록된" if mode == "new" else "최근 7일 계약된"
    rows = []
    for i in sel[:15]:
        p = i["p"]
        if p:
            dv = i["v"] - p[5]
            pct = dv / p[5] * 100 if p[5] else 0
            ch = (f'<span class="up">▲ {won(dv)}<br>(+{pct:.1f}%)</span>' if dv > 0 else
                  f'<span class="dn">▼ {won(-dv)}<br>({pct:.1f}%)</span>' if dv < 0 else '<span class="eq">변동 없음</span>')
            prev = f'<span class="px">{won(p[5])}원</span><span class="mut">{str(p[0])[2:]}.{p[1]}.{p[2]} · {p[4]}층</span>'
        else:
            ch, prev = '<span class="eq">-</span>', '<span class="mut">같은 면적 직전 거래 없음</span>'
        rows.append(f'<tr><td><span class="apt">{esc(i["apt"])}</span><span class="mut">{esc(i["dong"])} · {area_txt(f'{i["gu"]}|{i["dong"]}|{i["apt"]}', i["a"])}</span></td>'
                    f'<td><span class="px">{won(i["v"])}원</span><span class="mut">{str(i["y"])[2:]}.{i["m"]}.{i["d"]} 계약 · {(bd(i.get("b")) + " ") if i.get("b") else ""}{i["f"]}층</span></td>'
                    f'<td>{prev}</td><td class="r">{ch}</td></tr>')
    more = f'<p class="note">※ 표에는 최근 계약 순 15건만 실었습니다(전체 {len(sel)}건은 대시보드에서 확인).</p>' if len(sel) > 15 else ""
    note = ("※ 자동 갱신 때 새로 공개된 거래 기준이며, 계약일은 그 이전일 수 있습니다." if mode == "new"
            else "※ 최근 계약일 기준 7일 안의 거래입니다. 실거래 신고 기한(30일) 때문에 이후 더 늘 수 있습니다.")
    body = (f'<span class="tag">이번 주 실거래</span><h1>{esc(conf["title"])}<br>{head} 매매 실거래</h1>'
            f'<div class="sub">{period} · 같은 단지·같은 전용면적의 직전 거래와 비교</div>'
            f'<div class="sum"><div><small>매매</small><b>{len(sel)}</b>건</div><div><small>직전 대비 상승</small><b style="color:#d03b3c">{ups}</b>건</div>'
            f'<div><small>직전 대비 하락</small><b style="color:#1757ac">{downs}</b>건</div></div>'
            + (f'<table><thead><tr><th>단지</th><th>이번 거래</th><th>직전 거래</th><th class="r">변동</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
               if rows else '<p class="sub">이 기간에 해당 지역 거래가 없습니다.</p>')
            + more + f'<p class="note">{note}</p>')
    shot(page, body, meta["updated"], path)
    return len(sel)


WOLSE = "#00b894"


def bd(v):
    v = (v or "").strip()
    return "" if not v else (v if v.endswith("동") else v + "동")


def scatter_svg(pts, M, color, label_fmt, mlab=None):
    """pts: [(월, 일, 값, 라벨용 dict)] → 최고가 표시가 있는 산점도 SVG"""
    vals = [v for _, _, v, _ in pts]
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.12, hi * 0.03)
    lo, hi = lo - pad, hi + pad
    step = next(s for s in (500, 1000, 2000, 2500, 5000, 10000, 20000, 50000) if (hi - lo) / s <= 6)
    lo, hi = (int(lo) // step) * step, -(-int(hi) // step) * step
    W, H, L, T, B = 984, 420, 110, 46, 40
    X = lambda m, d: L + ((m - 1) * 30.5 + d) / (M * 30.5) * (W - L - 20)
    Y = lambda v: T + (hi - v) / (hi - lo) * (H - T - B)
    top = max(pts, key=lambda q: (q[2], q[0], q[1]))
    med = statistics.median(vals)
    g = []
    for v in range(lo, hi + 1, step):
        g.append(f'<line x1="{L}" x2="{W - 20}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#ececea"/>'
                 f'<text x="{L - 10}" y="{Y(v) + 5:.1f}" text-anchor="end" font-size="15" fill="#666">{won(v)}</text>')
    for i in range(M):
        g.append(f'<text x="{X(i + 1, 15):.1f}" y="{H - 10}" text-anchor="middle" font-size="16" fill="#666">{mlab(i) if mlab else f"{i + 1}월"}</text>')
    g.append(f'<line x1="{L}" x2="{W - 20}" y1="{Y(med):.1f}" y2="{Y(med):.1f}" stroke="#191919" stroke-dasharray="6 5" opacity=".5"/>'
             f'<rect x="{L + 4}" y="{Y(med) - 26:.1f}" width="{len("중위 " + won(med)) * 13 + 14}" height="22" rx="5" fill="#fff" fill-opacity=".9"/>'
             f'<text x="{L + 11}" y="{Y(med) - 10:.1f}" font-size="15" fill="#555">중위 {won(med)}</text>')
    for q in pts:
        if q is not top:
            g.append(f'<circle cx="{X(q[0], q[1]):.1f}" cy="{Y(q[2]):.1f}" r="8" fill="{color}" fill-opacity=".75" stroke="#fff" stroke-width="2"/>')
    cx, cy = X(top[0], top[1]), Y(top[2])
    lab = label_fmt(top)
    tw = len(lab) * 15 + 24
    lx = min(max(L, cx - tw / 2), W - 20 - tw)
    g.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="15" fill="none" stroke="#191919" stroke-width="3"/>'
             f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="9" fill="{color}"/>'
             f'<rect x="{lx:.1f}" y="{max(2, cy - 50):.1f}" width="{tw}" height="30" rx="7" fill="#191919"/>'
             f'<text x="{lx + tw / 2:.1f}" y="{max(2, cy - 50) + 21:.1f}" text-anchor="middle" font-size="17" font-weight="700" fill="#ffdf5d">{lab}</text>')
    return f'<svg width="{W}" height="{H}">{"".join(g)}</svg>', top, med


TYPES = {}   # blog_config.json 의 "types": {"구|동|단지": {"84.46": "A", ...}}


def area_txt(key, a):
    """전용면적 표시. 타입표가 있는 단지면 '전용 84.46㎡ (84A)'처럼 타입을 붙입니다."""
    tp = TYPES.get(key, {}).get(f"{float(a):.2f}")
    if not tp:
        return f"전용 {a}㎡"
    # 'A'처럼 글자만 있으면 면적 앞자리를 붙이고(84A), '39A'처럼 숫자로 시작하면 그대로 씁니다.
    label = tp if tp[0].isdigit() else f"{int(float(a))}{tp}"
    return f"전용 {a}㎡ ({label})"


def main_area(rows):
    cnt = {}
    for x in rows:
        cnt[int(x[2])] = cnt.get(int(x[2]), 0) + 1
    return max(cnt, key=cnt.get) if cnt else None


def danji_images(page, data, conf, prefix):
    meta, G = data["meta"], data["g"]
    o = G.get(conf["gu"], {}).get(conf["dong"], {}).get(conf["apt"])
    if not o:
        print("단지를 찾지 못했습니다:", conf)
        return []
    M, name = meta["months"], conf["apt"]
    win = window_of(meta)
    per = period_label(meta)
    # 축 라벨: 첫 칸과 1월에는 연도를 붙입니다(예: 26.1월)
    mlab = lambda i: f"{win[i][0] % 100}.{win[i][1]}월" if i == 0 or win[i][1] == 1 else f"{win[i][1]}월"
    md = lambda x: f"{win[x[0] - 1][1]}/{x[1]}"
    ymd = lambda x: f"{win[x[0] - 1][0] % 100}.{win[x[0] - 1][1]:02d}.{x[1]:02d}"
    key = f'{conf["gu"]}|{conf["dong"]}|{conf["apt"]}'
    upd = meta["updated"]
    sale = o["s"]
    jeon = [x for x in o["r"] if x[6] == 0]
    wol = [x for x in o["r"] if x[6] == 1]
    made = []

    def save(suffix, body):
        p = os.path.join(OUT, f"{prefix}-{suffix}.png")
        shot(page, body, upd, p)
        made.append(p)

    # 1) 월별 거래건수 (매매·전세·월세)
    series = [("매매", sale, SALE), ("전세", jeon, JEONSE), ("월세(반전세 포함)", wol, WOLSE)]
    counts = []
    for _, rows, _c in series:
        c = [0] * M
        for x in rows:
            c[x[0] - 1] += 1
        counts.append(c)
    mx = max(max(c) for c in counts + [[1]])
    W, H, L, B = 984, 400, 30, 44
    bw = (W - L) / M
    sw = bw * 0.26
    bars = []
    for i in range(M):
        x0 = L + i * bw + bw * 0.1
        for j, (_, _, col) in enumerate(series):
            v = counts[j][i]
            h = v / mx * (H - B - 30)
            x = x0 + j * (sw + 2)
            bars.append(f'<rect x="{x:.1f}" y="{H - B - h:.1f}" width="{sw:.1f}" height="{h:.1f}" rx="3" fill="{col}"/>')
            if v:
                bars.append(f'<text x="{x + sw / 2:.1f}" y="{H - B - h - 5:.1f}" text-anchor="middle" font-size="13" fill="#333">{v}</text>')
        star = "*" if i + 1 == M and meta.get("full", M) < M else ""
        bars.append(f'<text x="{L + i * bw + bw / 2:.1f}" y="{H - 14}" text-anchor="middle" font-size="16" fill="#666">{mlab(i)}{star}</text>')
    svg = f'<svg width="{W}" height="{H}"><line x1="{L}" x2="{W}" y1="{H - B}" y2="{H - B}" stroke="#191919" stroke-width="1.5"/>{"".join(bars)}</svg>'
    legend = " &nbsp; ".join(f'<b style="color:{c}">■ {n} {sum(counts[k])}건</b>' for k, (n, _, c) in enumerate(series))
    save("monthly", f'<span class="tag">{per} 실거래</span><h1>{esc(name)} 월별 거래건수</h1>'
                    f'<div class="sub">{esc(conf["dong"])} · {legend}</div>{svg}'
                    '<p class="note">* 이번 달은 집계 중이며, 신고 기한(매매 30일·임대차 30일) 때문에 최근 1~2개월 건수는 이후 늘 수 있습니다.</p>')

    # 2) 매매가 분포 (가장 많이 거래된 면적)
    a = main_area(sale)
    if a is not None:
        rows = [x for x in sale if int(x[2]) == a]
        svg, top, med = scatter_svg([(x[0], x[1], x[4], x) for x in rows], M, SALE,
                                    lambda q: f"최고 {won(q[2])}원 · {md(q[3])} · {(bd(q[3][5] if len(q[3]) > 5 else '') + ' ') if len(q[3]) > 5 and q[3][5] else ''}{q[3][3]}층", mlab)
        save("price", f'<span class="tag">{per} 매매 실거래</span><h1>{esc(name)} 전용 {a}㎡ 매매가</h1>'
                      f'<div class="sub">점 하나가 거래 1건 · 검은 테두리가 기간 중 최고가</div>'
                      f'<div class="sum"><div><small>거래</small><b>{len(rows)}</b>건</div><div><small>최고가</small><b>{won(top[2])}</b></div>'
                      f'<div><small>중위가</small><b>{won(med)}</b></div></div>{svg}')

    # 3) 전세 보증금 분포
    a = main_area(jeon)
    if a is not None:
        rows = [x for x in jeon if int(x[2]) == a]
        svg, top, med = scatter_svg([(x[0], x[1], x[4], x) for x in rows], M, JEONSE,
                                    lambda q: f"최고 {won(q[2])}원 · {md(q[3])} · {q[3][3]}층", mlab)
        new_n = sum(1 for x in rows if x[7] == 0)
        ren_n = sum(1 for x in rows if x[7] == 1)
        save("jeonse-price", f'<span class="tag">{per} 전세 실거래</span><h1>{esc(name)} 전용 {a}㎡ 전세 보증금</h1>'
                             f'<div class="sub">점 하나가 계약 1건 · 신규 {new_n}건 · 갱신 {ren_n}건</div>'
                             f'<div class="sum"><div><small>계약</small><b>{len(rows)}</b>건</div><div><small>최고 보증금</small><b>{won(top[2])}</b></div>'
                             f'<div><small>중위 보증금</small><b>{won(med)}</b></div></div>{svg}'
                             '<p class="note">※ 갱신 계약은 기존 계약을 이어 가는 것이라 신규 계약보다 낮게 찍히는 경우가 많습니다.</p>')

    ctype = lambda x: ["신규", "갱신", "-"][x[7]] + (" (갱신요구권)" if x[8] else "")

    # 4) 최근 매매 10건 (동 포함)
    if sale:
        recent = sorted(sale, key=lambda x: (x[0], x[1]), reverse=True)[:10]
        rows = "".join(f'<tr><td>{ymd(x)}</td><td>{area_txt(key, x[2])}</td>'
                       f'<td class="r">{bd(x[5]) if len(x) > 5 and x[5] else "<span class=mut>등기 전 미공개</span>"}</td><td class="r">{x[3]}층</td>'
                       f'<td class="r"><span class="px">{won(x[4])}원</span></td></tr>' for x in recent)
        save("recent", f'<span class="tag">최근 매매 실거래</span><h1>{esc(name)} 최근 매매 10건</h1>'
                       f'<div class="sub">{esc(conf["dong"])} · 최근 계약 순</div>'
                       f'<table><thead><tr><th>계약일</th><th>면적</th><th class="r">동</th><th class="r">층</th><th class="r">거래가</th></tr></thead><tbody>{rows}</tbody></table>'
                       '<p class="note">※ 동은 소유권 이전등기를 마친 거래만 공개됩니다.'
                       + (' 해제(취소) 신고된 거래는 제외했습니다.' if meta.get("source") == "api" else '') + '</p>')

    # 5) 최근 전세 10건
    if jeon:
        recent = sorted(jeon, key=lambda x: (x[0], x[1]), reverse=True)[:10]
        rows = "".join(f'<tr><td>{ymd(x)}</td><td>{area_txt(key, x[2])}</td><td class="r">{x[3]}층</td>'
                       f'<td class="r"><span class="px">{won(x[4])}원</span></td><td class="r">{ctype(x)}</td></tr>' for x in recent)
        save("jeonse-recent", f'<span class="tag">최근 전세 실거래</span><h1>{esc(name)} 최근 전세 10건</h1>'
                              f'<div class="sub">{esc(conf["dong"])} · 최근 계약 순</div>'
                              f'<table><thead><tr><th>계약일</th><th>면적</th><th class="r">층</th><th class="r">보증금</th><th class="r">구분</th></tr></thead><tbody>{rows}</tbody></table>'
                              '<p class="note">※ 전·월세는 개인정보 보호를 위해 동 정보가 공개되지 않습니다.</p>')

    # 6) 최근 월세(반전세) 10건
    if wol:
        recent = sorted(wol, key=lambda x: (x[0], x[1]), reverse=True)[:10]
        rows = "".join(f'<tr><td>{ymd(x)}</td><td>{area_txt(key, x[2])}</td><td class="r">{x[3]}층</td>'
                       f'<td class="r"><span class="px">{won(x[4])}원 / {x[5]:,}만원</span></td><td class="r">{ctype(x)}</td></tr>' for x in recent)
        save("wolse-recent", f'<span class="tag">최근 월세 실거래</span><h1>{esc(name)} 최근 월세·반전세 10건</h1>'
                             f'<div class="sub">{esc(conf["dong"])} · 보증금 / 월세 · 최근 계약 순</div>'
                             f'<table><thead><tr><th>계약일</th><th>면적</th><th class="r">층</th><th class="r">보증금 / 월세</th><th class="r">구분</th></tr></thead><tbody>{rows}</tbody></table>'
                             '<p class="note">※ 실거래 자료에는 월세와 반전세 구분이 없어, 보증금이 있는 월세 계약을 모두 함께 보여줍니다.</p>')
    return made


def gallery(made, data):
    items = "".join(f'<figure><img src="{os.path.basename(p)}" alt="{os.path.basename(p)}"><figcaption>'
                    f'<a href="{os.path.basename(p)}" download>{os.path.basename(p)} 내려받기</a></figcaption></figure>' for p in made)
    page = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>블로그용 이미지 | 광개토부동산</title><meta name="robots" content="noindex">
<style>body{{font-family:system-ui,"Apple SD Gothic Neo",sans-serif;margin:0;background:#f6f6f4;color:#191919}}main{{max-width:1100px;margin:0 auto;padding:24px}}
figure{{background:#fff;border:1px solid #e4e4e0;border-radius:12px;padding:12px;margin:0 0 20px}}img{{width:100%;height:auto;display:block}}figcaption{{padding-top:8px;font-size:14px}}</style></head>
<body><main><p><a href="../">← 대시보드</a></p><h1>블로그용 이미지</h1><p>{data["meta"]["updated"]} 자동 갱신 기준입니다. 이미지를 눌러 저장하거나 '내려받기'를 누르세요.</p>{items}</main></body></html>"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


def main():
    data, cfg = load()
    TYPES.update(cfg.get("types", {}))
    os.makedirs(OUT, exist_ok=True)
    mode, items = fresh_week(data)
    made = []
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_page(viewport={"width": WIDTH, "height": 600}, device_scale_factor=1)
        for c in cfg.get("weekly", []):
            p = os.path.join(OUT, f"weekly-new-{c['slug']}.png")
            n = weekly_image(page, data, c, mode, items, p)
            made.append(p)
            print(f"{p}: {n}건")
        for c in cfg.get("danji", []):
            made += danji_images(page, data, c, os.path.join(OUT, f"danji-{c['slug']}"))
        b.close()
    gallery(made, data)
    print("블로그 이미지", len(made), "개 완료")


if __name__ == "__main__":
    main()
