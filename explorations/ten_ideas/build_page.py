"""data.json（200万行の合成表で数えた件数）から、10案の見本ページ page.html を組み立てる。

    uv run python -m explorations.ten_ideas.build_page

図は patterns/04 と patterns/07 の 2 クエリ専用に、座標や注記を手で置いた見本。
sqlviz の描き方（任意の SQL から決定論的に描くもの）ではない。
data.json を作り直すときは gen_data.py を使う。
"""

import json
from html import escape
from pathlib import Path

HERE = Path(__file__).parent
D = json.loads((HERE / "data.json").read_text(encoding="utf-8"))


def f(n):
    return f"{n:,}"


cc = {(c, s): n for c, s, n in D["cat_c"]}
OTHERS = ["食品", "日用品", "家電", "衣料"]
st = {s: cc[("文具", s)] for s in "TFN"}
zk = {s: cc[("雑貨", s)] for s in "TFN"}
ot = {s: sum(cc[(c, s)] for c in OTHERS) for s in "TFN"}
TOTAL = D["total"]
Q1, Q1P = D["q1"], D["q1_paren"]
Q2, Q2N, Q2R = D["q2"], D["q2_andnot"], D["q2_rev"]
st_all = sum(st.values())
zk_all = sum(zk.values())
assert Q1 == st_all + zk["T"]
assert Q2 == st["F"] + st["N"] and Q2N == st["F"]
assert Q2R == zk["T"] + ot["T"]
SAMP = D["samples"]
NEAR = {(c, p): n for c, p, n in D["near"]}

SQL_A = """SELECT id, name, category, price
FROM products
WHERE category = '文具'
   OR category = '雑貨'
  AND price >= 1000;"""
SQL_B = """SELECT id, name, category, price FROM products
WHERE category = '文具'
EXCEPT
SELECT id, name, category, price FROM products
WHERE price >= 1000;"""


def svg(w, h, body, label):
    return (
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{escape(label)}" '
        f'xmlns="http://www.w3.org/2000/svg">{body}</svg>'
    )


def t(x, y, s, cls="", anchor="middle", size=None):
    st_ = f' font-size="{size}"' if size else ""
    c = f' class="{cls}"' if cls else ""
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}"{c}{st_}>{escape(s)}</text>'


# ---------- 1 ベン図 ----------
def venn_a():
    b = []
    b.append(
        '<defs><clipPath id="vaC2"><circle cx="315" cy="105" r="82"/></clipPath></defs>'
    )
    b.append('<ellipse cx="220" cy="200" rx="210" ry="62" class="dr"/>')
    b.append('<circle cx="125" cy="105" r="82" class="kp"/>')
    b.append(
        '<ellipse cx="220" cy="200" rx="210" ry="62" class="kp" clip-path="url(#vaC2)"/>'
    )
    b.append('<circle cx="125" cy="105" r="82" class="ol"/>')
    b.append('<circle cx="315" cy="105" r="82" class="ol"/>')
    b.append('<ellipse cx="220" cy="200" rx="210" ry="62" class="ol"/>')
    b.append(t(125, 62, "文具", "ko b"))
    b.append(t(125, 102, f(st["F"] + st["N"]), "ko n"))
    b.append(t(125, 172, f(st["T"]), "ko n"))
    b.append(t(315, 62, "雑貨", "b"))
    b.append(t(315, 102, f(zk["F"] + zk["N"]), "n"))
    b.append(t(315, 172, f(zk["T"]), "ko n"))
    b.append(t(220, 226, "値段 ≥ 1000", "b"))
    b.append(t(220, 248, f(ot["T"]), "n"))
    b.append(t(436, 16, f"どれでもない {f(ot['F'] + ot['N'])}", "m", "end"))
    return svg(
        440,
        270,
        "".join(b),
        "ベン図。文具の円全体と、雑貨と1000円以上の重なりが塗られている",
    )


def venn_b():
    b = []
    b.append(
        '<defs><clipPath id="vbC1"><circle cx="160" cy="135" r="95"/></clipPath></defs>'
    )
    b.append('<circle cx="160" cy="135" r="95" class="kp"/>')
    b.append('<circle cx="290" cy="135" r="95" class="dr" clip-path="url(#vbC1)"/>')
    b.append('<circle cx="160" cy="135" r="95" class="ol"/>')
    b.append('<circle cx="290" cy="135" r="95" class="ol"/>')
    b.append(t(150, 24, "上: 文具", "b"))
    b.append(t(300, 24, "下: 値段 ≥ 1000", "b"))
    b.append(t(118, 130, f(Q2), "ko n"))
    b.append(t(118, 152, "残る", "ko"))
    b.append(t(225, 130, f(st["T"]), "n"))
    b.append(t(225, 152, "除く", ""))
    b.append(t(335, 130, f(Q2R), "n"))
    b.append(
        t(
            436,
            258,
            f"どちらでもない {f(zk['F'] + zk['N'] + ot['F'] + ot['N'])}",
            "m",
            "end",
        )
    )
    return svg(
        440,
        266,
        "".join(b),
        "ベン図。文具の円から、1000円以上との重なりを除いた部分が塗られている",
    )


# ---------- 2 2次元マップ ----------
BANDS = [
    ("b0", "〜499"),
    ("b1", "500〜"),
    ("b2", "1000〜"),
    ("b3", "2000〜"),
    ("b4", "5000〜"),
    ("NULL", "NULL"),
]
CATS = ["文具", "雑貨", "食品", "日用品", "家電", "衣料"]
band = {(c, b): n for c, b, n in D["by_cat_band"]}


def keep_a(c, bk):
    return c == "文具" or (c == "雑貨" and bk in ("b2", "b3", "b4"))


def keep_b(c, bk):
    return c == "文具" and bk in ("b0", "b1", "NULL")


def man(n):
    return f"{n / 10000:.1f}万" if n >= 10000 else f(n)


def heat(keep):
    mx = max(band.values())
    rows = []
    for c in CATS:
        cells = []
        for bk, _ in BANDS:
            n = band[(c, bk)]
            a = 0.08 + 0.55 * (n / mx) ** 0.6
            k = keep(c, bk)
            cls = "hk" if k else "hd"
            cells.append(f'<td class="{cls}" style="--a:{a:.2f}">{man(n)}</td>')
        rows.append(f"<tr><th>{c}</th>{''.join(cells)}</tr>")
    head = "".join(f"<th>{lab}</th>" for _, lab in BANDS)
    return (
        f'<div class="scroll"><table class="heat"><thead><tr><th></th>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


# ---------- 3 見本の行 ----------
def sample_table(groups):
    out = ['<div class="scroll"><table class="samp"><tbody>']
    for keep, label, n, key, k in groups:
        cls = "gk" if keep else "gd"
        mark = "残る" if keep else "落ちる"
        out.append(
            f'<tr class="grp {cls}"><td colspan="3"><span class="tag">{mark}</span>{escape(label)} <b class="num">{f(n)}件</b></td></tr>'
        )
        for _id, name, cat, price in SAMP[key][:k]:
            p = "NULL" if price is None else f"{price:,}"
            pc = ' class="nul"' if price is None else ""
            out.append(
                f'<tr class="{cls}"><td>{escape(name)}</td><td>{cat}</td><td{pc}>{p}</td></tr>'
            )
    out.append("</tbody></table></div>")
    return "".join(out)


def samp_a():
    return sample_table(
        [
            (True, "文具・1000円以上", st["T"], "st_T", 1),
            (True, "文具・1000円未満", st["F"], "st_F", 1),
            (True, "文具・値段 NULL", st["N"], "st_N", 1),
            (True, "雑貨・1000円以上", zk["T"], "zk_T", 1),
            (False, "雑貨・1000円未満", zk["F"], "zk_F", 1),
            (False, "その他・1000円以上", ot["T"], "ot_T", 1),
        ]
    )


def samp_b():
    return sample_table(
        [
            (True, "文具・1000円未満", st["F"], "st_F", 2),
            (True, "文具・値段 NULL", st["N"], "st_N", 1),
            (False, "文具・1000円以上（下の集合で除く）", st["T"], "st_T", 2),
            (False, "文具以外", TOTAL - st_all, "ot_T", 1),
        ]
    )


# ---------- 4 ファネル ----------
S = 400 / TOTAL


def bar(cx, y, n, cls, h=28):
    w = max(n * S, 2)
    return (
        f'<rect x="{cx - w / 2:.1f}" y="{y}" width="{w:.1f}" height="{h}" class="{cls}"/>',
        w,
    )


def trap(cx1, w1, y1, cx2, w2, y2):
    return (
        f'<polygon class="tr" points="{cx1 - w1 / 2:.1f},{y1} {cx1 + w1 / 2:.1f},{y1} '
        f'{cx2 + w2 / 2:.1f},{y2} {cx2 - w2 / 2:.1f},{y2}"/>'
    )


def funnel_a():
    b = []
    r, w0 = bar(220, 8, TOTAL, "dr")
    b.append(r)
    b.append(t(220, 27, f"全件 {f(TOTAL)}", "b"))
    r, wl = bar(110, 82, st_all, "dr")
    b.append(r)
    r, wr = bar(330, 82, zk_all, "dr")
    b.append(r)
    b.append(trap(220 - 100, 200, 36, 110, wl, 82))
    b.append(trap(220 + 100, 200, 36, 330, wr, 82))
    b.append(t(110, 76, "文具", "b"))
    b.append(t(330, 76, "雑貨", "b"))
    b.append(t(110 + wl / 2 + 6, 101, f(st_all), "n", "start"))
    b.append(t(330 + wr / 2 + 6, 101, f(zk_all), "n", "start"))
    r, wl2 = bar(110, 150, st_all, "kp")
    b.append(r)
    r, wr2 = bar(330, 150, zk["T"], "kp")
    b.append(r)
    b.append(trap(110, wl, 110, 110, wl2, 150))
    b.append(trap(330, wr, 110, 330, wr2, 150))
    b.append(t(110, 144, "値段は問わない", "m"))
    b.append(t(330, 144, "値段 ≥ 1000", "b"))
    b.append(t(330 + wr2 / 2 + 6, 169, f(zk["T"]), "n", "start"))
    r, wm = bar(220, 222, Q1, "kp")
    b.append(r)
    b.append(trap(110, wl2, 178, 220 - wm / 2 + wl2 / 2, wl2, 222))
    b.append(trap(330, wr2, 178, 220 + wm / 2 - wr2 / 2, wr2, 222))
    b.append(t(220, 241, f(Q1), "ko n"))
    b.append(t(220 + wm / 2 + 8, 241, "どちらか", "m", "start"))
    return svg(440, 256, "".join(b), "OR で2列に分かれたファネル")


def funnel_b():
    b = []
    C = 220
    r, w0 = bar(C, 8, TOTAL, "dr")
    b.append(r)
    b.append(t(C, 27, f"全件 {f(TOTAL)}", "b"))
    r, w1 = bar(C, 86, st_all, "dr")
    b.append(r)
    b.append(trap(C, w0, 36, 170, w1, 86))
    b.append(t(C + w1 / 2 + 8, 98, "上: 文具", "b", "start"))
    b.append(t(C + w1 / 2 + 8, 116, f(st_all), "n", "start"))
    r, w2 = bar(C, 168, Q2, "kp")
    b.append(r)
    b.append(trap(C, w1, 114, 170, w2, 168))
    b.append(t(C + w2 / 2 + 8, 180, f(Q2), "n", "start"))
    b.append(t(C + w2 / 2 + 8, 198, "残る", "m", "start"))
    b.append(t(C - w1 / 2 - 10, 145, "下: 1000円以上を除く", "b", "end"))
    b.append(t(C - w1 / 2 - 10, 163, f"−{f(st['T'])}", "n", "end"))
    return svg(
        440, 210, "".join(b), "1列のファネル。全件から文具、そこから1000円以上を除く"
    )


# ---------- 5 電気回路 ----------
def sw(x1, x2, y, label, neg=False):
    cls = "swn" if neg else "sw"
    s = f'<rect x="{x1}" y="{y - 15}" width="{x2 - x1}" height="30" rx="4" class="{cls}"/>'
    return s + t((x1 + x2) / 2, y + 5, label, "b")


def wire(*pts):
    return f'<polyline class="wi" points="{" ".join(f"{x},{y}" for x, y in pts)}"/>'


def lamp(x, y, n):
    return (
        f'<circle cx="{x}" cy="{y}" r="15" class="kp lo"/>'
        + f'<path d="M{x - 7},{y - 7} L{x + 7},{y + 7} M{x + 7},{y - 7} L{x - 7},{y + 7}" class="lx"/>'
        + t(x, y - 24, "結果", "m")
        + t(x, y + 36, f(n), "n")
    )


def circuit_a():
    b = []
    b.append(wire((26, 100), (55, 100)))
    b.append(wire((55, 50), (55, 150)))
    b.append(wire((55, 50), (95, 50)))
    b.append(wire((225, 50), (380, 50)))
    b.append(wire((55, 150), (72, 150)))
    b.append(wire((192, 150), (210, 150)))
    b.append(wire((325, 150), (380, 150)))
    b.append(wire((380, 50), (380, 150)))
    b.append(wire((380, 100), (400, 100)))
    b.append('<circle cx="20" cy="100" r="6" class="term"/>')
    b.append(t(20, 82, "全件", "m"))
    b.append(t(20, 126, "200万", "m"))
    b.append(sw(95, 225, 50, "category = 文具"))
    b.append(sw(72, 192, 150, "category = 雑貨"))
    b.append(sw(210, 325, 150, "price ≥ 1000"))
    b.append(t(302, 42, f(st_all), "n"))
    b.append(t(352, 142, f(zk["T"]), "n", size=12))
    b.append(t(210, 100, "並列 = OR", "m"))
    b.append(t(265, 182, "直列 = AND", "m"))
    b.append(lamp(415, 100, Q1))
    return svg(
        460,
        196,
        "".join(b),
        "電気回路。文具のスイッチと、雑貨と1000円以上の直列が並列につながる",
    )


def circuit_b():
    b = []
    b.append('<circle cx="20" cy="80" r="6" class="term"/>')
    b.append(t(20, 62, "全件", "m"))
    b.append(t(20, 106, "200万", "m"))
    b.append(wire((26, 80), (60, 80)))
    b.append(wire((190, 80), (240, 80)))
    b.append(wire((400, 80), (405, 80)))
    b.append(sw(60, 190, 80, "category = 文具"))
    b.append(sw(240, 400, 80, "price ≥ 1000 ではない", neg=True))
    b.append(t(320, 54, "反転スイッチ（EXCEPT）", "m"))
    b.append(t(215, 70, f(st_all), "n", size=12))
    b.append(lamp(420, 80, Q2))
    b.append(t(250, 130, f"price が NULL の {f(st['N'])}件は向きが決まらない", "w"))
    b.append(t(250, 150, "EXCEPT は通し、AND NOT は止める", "w"))
    b.append('<path d="M300,96 L280,116" class="wl"/>')
    return svg(
        460,
        162,
        "".join(b),
        "電気回路。文具のスイッチと、反転した1000円以上のスイッチの直列",
    )


# ---------- 6 件数表 ----------
YES, NO, NUL = (
    '<span class="y">○</span>',
    '<span class="x">×</span>',
    '<span class="nul">NULL</span>',
)
SYM = {"T": YES, "F": NO, "N": NUL}


def count_table(head, rows):
    h = "".join(f"<th>{x}</th>" for x in head)
    body = []
    for cells, n, keep, note in rows:
        cls = "rk" if keep else "rd"
        c = "".join(f"<td class=c>{x}</td>" for x in cells)
        nt = f'<span class="wn">{note}</span>' if note else ""
        body.append(
            f'<tr class="{cls}">{c}<td class="num">{f(n)}</td><td>{"残る" if keep else "落ちる"}{nt}</td></tr>'
        )
    return f'<div class="scroll"><table class="ct"><thead><tr>{h}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def ct_a():
    rows = []
    for cat, a, bb, src in (
        ("文具", "T", "F", st),
        ("雑貨", "F", "T", zk),
        ("他", "F", "F", ot),
    ):
        for s in "TFN":
            keep = cat == "文具" or (cat == "雑貨" and s == "T")
            rows.append(([SYM[a], SYM[bb], SYM[s]], src[s], keep, ""))
    return count_table(["文具", "雑貨", "price≥1000", "件数", "結果"], rows)


def ct_b():
    o = {s: zk[s] + ot[s] for s in "TFN"}
    rows = [
        ([YES, YES], st["T"], False, ""),
        ([YES, NO], st["F"], True, ""),
        ([YES, NUL], st["N"], True, "AND NOT なら落ちる"),
        ([NO, YES], o["T"], False, ""),
        ([NO, NO], o["F"], False, ""),
        ([NO, NUL], o["N"], False, ""),
    ]
    return count_table(["上: 文具", "下: price≥1000", "件数", "結果"], rows)


# ---------- 7 日本語訳 ----------
def jp_a():
    return (
        f'<div class="jp"><p>商品のうち、<mark>次のどちらかに当てはまるもの</mark>'
        f'<span class="jn">{f(Q1)}件</span></p><ul>'
        f'<li>カテゴリが文具（<strong>値段は問わない</strong>）<span class="jn">{f(st_all)}件</span></li>'
        f'<li>カテゴリが雑貨で、かつ値段が 1000円以上<span class="jn">{f(zk["T"])}件</span></li>'
        f"</ul></div>"
    )


def jp_b():
    return (
        f'<div class="jp"><p>カテゴリが文具の商品<span class="jn">{f(st_all)}件</span>から、'
        f'値段が 1000円以上の商品<span class="jn">{f(st["T"])}件</span>を除いたもの'
        f'<span class="jn">{f(Q2)}件</span>。</p>'
        f'<p class="jw">値段が空（NULL）の文具 {f(st["N"])}件は、除かれずに残る。</p></div>'
    )


# ---------- 8 検索画面風 ----------
def chk(label, on, n=None):
    c = "on" if on else ""
    num = f'<span class="fn">{man(n)}</span>' if n is not None else ""
    return f'<div class="fr {c}"><span class="box"></span>{label}{num}</div>'


def panel_a():
    return (
        f'<div class="panel"><div class="ph">絞り込み</div>'
        f'<div class="pg"><div class="pgh">条件セット 1</div><div class="fl">カテゴリ</div>'
        f"{chk('文具', True, st_all)}{chk('雑貨', False, zk_all)}"
        f'<div class="fl">価格</div><div class="rng"><span>下限なし</span>〜<span>上限なし</span></div></div>'
        f'<div class="or">または</div>'
        f'<div class="pg"><div class="pgh">条件セット 2</div><div class="fl">カテゴリ</div>'
        f"{chk('文具', False, st_all)}{chk('雑貨', True, zk_all)}"
        f'<div class="fl">価格</div><div class="rng"><span class="set">1,000円</span>〜<span>上限なし</span></div></div>'
        f'<div class="pbtn">{f(Q1)}件を表示</div></div>'
    )


def panel_b():
    return (
        f'<div class="panel"><div class="ph">絞り込み</div>'
        f'<div class="pg"><div class="fl">カテゴリ</div>'
        f"{chk('文具', True, st_all)}{chk('雑貨', False, zk_all)}{chk('食品ほか', False, TOTAL - st_all - zk_all)}"
        f'<div class="fl">価格</div><div class="rng ex"><span class="set">1,000円以上</span>を除外</div>'
        f"{chk('価格未設定の商品も含める', True, st['N'])}</div>"
        f'<div class="pbtn">{f(Q2)}件を表示</div></div>'
    )


# ---------- 9 ニアミス比較 ----------
def near(rows, mx):
    out = ['<div class="nm">']
    for lab, sql, n, cls, note in rows:
        w = n / mx * 100
        nt = f'<div class="nmn">{note}</div>' if note else ""
        out.append(
            f'<div class="nmr"><div class="nml"><b>{lab}</b><code>{escape(sql)}</code></div>'
            f'<div class="nmb"><span class="{cls}" style="width:{w:.1f}%"></span><em>{f(n)}</em></div>{nt}</div>'
        )
    out.append("</div>")
    return "".join(out)


def near_a():
    return near(
        [
            ("書いたとおり", "文具 OR 雑貨 AND price≥1000", Q1, "kp", ""),
            (
                "括弧を付けたら",
                "(文具 OR 雑貨) AND price≥1000",
                Q1P,
                "dr",
                f"差 {f(Q1 - Q1P)}件は、1000円未満の文具 {f(st['F'])}件と値段 NULL の文具 {f(st['N'])}件",
            ),
        ],
        Q1,
    )


def near_b():
    return near(
        [
            ("書いたとおり", "文具 EXCEPT price≥1000", Q2, "kp", ""),
            (
                "上下を逆にしたら",
                "price≥1000 EXCEPT 文具",
                Q2R,
                "dr",
                f"4倍以上に増える。文具以外の1000円以上 {f(Q2R)}件",
            ),
            (
                "AND NOT で書いたら",
                "文具 AND NOT price≥1000",
                Q2N,
                "dr",
                f"値段 NULL の文具 {f(st['N'])}件だけ減る",
            ),
        ],
        Q2R,
    )


# ---------- 10 境界と NULL ----------
def boundary(cat, keep_hi, note1, note2):
    prices = list(range(950, 1051, 10))
    vals = [NEAR[(cat, p)] for p in prices]
    mx = max(vals)
    x0, x1, y1, hmax = 40, 432, 170, 80
    slot = (x1 - x0) / len(prices)
    bx = by = 0.0  # 1000 円の棒の上端。下のループで決まる
    b = []
    for i, (p, n) in enumerate(zip(prices, vals, strict=True)):
        h = n / mx * hmax
        x = x0 + i * slot + 3
        keep = (p >= 1000) == keep_hi
        b.append(
            f'<rect x="{x:.1f}" y="{y1 - h:.1f}" width="{slot - 6:.1f}" height="{h:.1f}" class="{"kp" if keep else "dr"}"/>'
        )
        if p % 20 == 0:
            b.append(t(x + (slot - 6) / 2, y1 + 18, str(p), "m"))
        if p == 1000:
            bx, by = x + (slot - 6) / 2, y1 - h
            b.append(t(bx, by - 6, f(n), "n", size=12))
    cut = x0 + prices.index(1000) * slot
    b.append(f'<line x1="{cut:.1f}" y1="74" x2="{cut:.1f}" y2="{y1 + 4}" class="cut"/>')
    b.append(t(cut - 5, 86, "≥ 1000", "b", "end", size=12))
    b.append(f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" class="ax"/>')
    b.append(t(x0, 28, note1, "w", "start"))
    b.append(t(x0, 48, note2, "w", "start"))
    b.append(f'<path d="M{bx - 30:.1f},54 L{bx:.1f},{by - 22:.1f}" class="wl"/>')
    b.append(t(x0 - 8, y1 + 18, "円", "m", "end"))
    return svg(440, 196, "".join(b), f"{cat}の値段 950〜1050円の件数。1000円に境目の線")


def bound_a():
    return boundary(
        "雑貨", True, "ちょうど1000円も残る（≥ だから）", "> と書いたら落ちる"
    )


def bound_b():
    return boundary("文具", False, "ちょうど1000円は除かれる", "> と書いたら残る")


def pills(items):
    return (
        '<div class="pills">'
        + "".join(
            f'<span class="pill {"pk" if k else "pd"}">{escape(s)}</span>'
            for s, k in items
        )
        + "</div>"
    )


# ---------- カード ----------
CARDS = [
    (
        "ベン図",
        "条件を円で描き、各領域に件数を書く。塗った所が結果。",
        venn_a(),
        venn_b(),
        f"値段 NULL の行は円の内にも外にも置けない（文具 {f(st['N'])}件・雑貨 {f(zk['N'])}件）",
        f"値段 NULL の文具 {f(st['N'])}件は「残る」{f(Q2)}件の中に入っているが、図からは読めない",
        "EXCEPT の向き（どちらの円から削るか）と、括弧の有無で塗りの形が変わること。",
        "条件が4つを超えると描けない。NULL は図の外に注記するしかない。",
    ),
    (
        "2次元マップ",
        "カテゴリ × 価格帯の件数。黄色のマスが結果に入る。",
        heat(keep_a),
        heat(keep_b),
        "",
        "",
        "「文具の行が端から端まで黄色」という形で、値段の条件が文具にかかっていないと分かる。",
        "軸は2つまで。条件の境目（1000円）が価格帯の区切りとずれると、マスを半分だけ塗ることになる。",
    ),
    (
        "見本の行",
        "領域ごとの件数と、各領域から抜き出した実際の行。",
        samp_a(),
        samp_b(),
        "",
        "",
        "「この商品が入るのはおかしい」と、知っている品物の感覚で気づける。",
        "ルールは読み手が推し量るしかない。見本の選び方しだいで誤りが隠れる。",
    ),
    (
        "ファネル",
        "条件ごとに残る件数を段で見せる。",
        funnel_a(),
        funnel_b(),
        "",
        "",
        "どの条件で何件減ったか。AND を重ねるだけのクエリにはいちばん素直。",
        "OR は列を分けるしかない。段の順番に意味があるように見えてしまう。",
    ),
    (
        "電気回路",
        "AND を直列、OR を並列のスイッチで描く。",
        circuit_a(),
        circuit_b(),
        "",
        "",
        "括弧の位置が配線の形になる。「文具は値段のスイッチを通らない」が見える。",
        "EXCEPT と NULL は回路の比喩に乗らない。回路図に慣れない人には読みにくい。",
    ),
    (
        "件数表",
        "条件の ○ × NULL の組み合わせごとの件数。",
        ct_a(),
        ct_b(),
        "",
        "",
        "組み合わせを全部並べるので抜けがない。NULL も1行として必ず出る。",
        "条件が1つ増えるごとに行が2〜3倍になる。表を読み慣れた人向け。",
    ),
    (
        "日本語訳",
        "テンプレートで文章にし、件数を添える。",
        jp_a(),
        jp_b(),
        "",
        "",
        "いちばん読みやすい。「値段は問わない」と書き出せば、括弧の誤りが言葉で分かる。",
        "文面が自然なぶん、SQL の誤りまでもっともらしく読めてしまう。",
    ),
    (
        "検索画面風",
        "通販サイトの絞り込みパネルとして描く。",
        panel_a(),
        panel_b(),
        "",
        "",
        "通販サイトを使う人なら説明なしで読める。NULL は「価格未設定を含める」で自然に出せる。",
        "本物の画面は条件の間を AND でしかつながない。OR をまたぐ形は「条件セット」のような独自の部品が要る。",
    ),
    (
        "ニアミス比較",
        "ありがちな書き違いと件数を並べ、差の中身を書く。",
        near_a(),
        near_b(),
        "",
        "",
        "誤りそのものを件数の差で見せる。差の内訳が「何が違うか」の答えになる。",
        "どの書き違いと比べるかを先に決めておく必要がある。想定外の誤りは出てこない。",
    ),
    (
        "境界と NULL",
        "境目ちょうどの件数と、NULL の件数を取り出す。",
        bound_a()
        + pills(
            [
                (f"値段 NULL の雑貨 {f(zk['N'])}件 → 落ちる", False),
                (f"値段 NULL の文具 {f(st['N'])}件 → 残る", True),
            ]
        ),
        bound_b()
        + pills(
            [
                (f"値段 NULL の文具 {f(st['N'])}件 → 残る（EXCEPT だから）", True),
                ("AND NOT で書くと落ちる", False),
            ]
        ),
        "",
        "",
        "≥ と > の違い、NULL の扱いという、ほかの図で見落とす点を拾える。",
        "これだけでは全体の形が分からない。ほかの図に添える補助向き。",
    ),
]


def card(i, c):
    name, what, fa, fb, wa, wb, good, bad = c
    warn_a = f'<p class="wcap qa">{escape(wa)}</p>' if wa else ""
    warn_b = f'<p class="wcap qb">{escape(wb)}</p>' if wb else ""
    return (
        f'<article class="card" id="c{i}"><header><span class="no">{i}</span><h2>{name}</h2></header>'
        f'<p class="what">{what}</p>'
        f'<div class="fig qa">{fa}</div><div class="fig qb">{fb}</div>{warn_a}{warn_b}'
        f"<dl><dt>見つけやすい</dt><dd>{good}</dd><dt>苦手</dt><dd>{bad}</dd></dl></article>"
    )


HEAD_END = "</style>"


def render() -> str:
    """page.html の中身を返す。同じ data.json と template.html からは毎回同じものができる。"""
    tpl = (HERE / "template.html").read_text(encoding="utf-8")
    head, body = tpl.split(HEAD_END, 1)
    body = body.replace(
        "{{CARDS}}", "".join(card(i + 1, c) for i, c in enumerate(CARDS))
    )
    body = body.replace("{{SQL_A}}", escape(SQL_A)).replace("{{SQL_B}}", escape(SQL_B))
    body = (
        body.replace("{{TOTAL}}", f(TOTAL))
        .replace("{{Q1}}", f(Q1))
        .replace("{{Q2}}", f(Q2))
    )
    return (
        '<!doctype html>\n<html lang="ja">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"{head}{HEAD_END}\n</head>\n<body>{body}</body>\n</html>\n"
    )


OUT = HERE / "page.html"

if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8", newline="\n")
    print(OUT)
