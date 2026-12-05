"""見本ページ用の data.json を作る。DuckDB で 200 万行の架空の商品表を作り、件数を数える。

    uv run python -m explorations.ten_ideas.gen_data

乱数ではなく id のハッシュで値を決めるので、何度実行しても同じ表になる。
値段の約 0.3% を NULL にしている（patterns/schema.sql は NOT NULL だが、NULL の扱いを見るため）。
"""

import json
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
con = duckdb.connect()
con.execute("""
CREATE TABLE products AS
WITH b AS (
  SELECT i AS id,
    (hash(i, 'c') % 1000000)/1e6 AS uc,
    ((hash(i, 'u1') % 999999)+1)/1e6 AS u1,
    (hash(i, 'u2') % 1000000)/1e6 AS u2,
    (hash(i, 's') % 1000000)/1e6 AS us,
    (hash(i, 'n') % 1000000)/1e6 AS un,
    (hash(i, 'z') % 1000000)/1e6 AS uz
  FROM range(1, 2000001) t(i)
), c AS (
  SELECT *, CASE WHEN uc < .18 THEN '文具' WHEN uc < .40 THEN '雑貨' WHEN uc < .60 THEN '食品'
                 WHEN uc < .75 THEN '日用品' WHEN uc < .85 THEN '家電' ELSE '衣料' END AS category,
         sqrt(-2*ln(u1))*cos(2*pi()*u2) AS z
  FROM b
), p AS (
  SELECT *, CASE category WHEN '文具' THEN 600 WHEN '雑貨' THEN 1400 WHEN '食品' THEN 900
              WHEN '日用品' THEN 700 WHEN '家電' THEN 6000 ELSE 3000 END * exp(0.8*z) AS raw
  FROM c
)
SELECT id::INTEGER AS id,
  CASE category
    WHEN '文具' THEN ['ノート','ボールペン','万年筆','付箋','定規','クリップ'][1+(un*6)::INT%6]
    WHEN '雑貨' THEN ['マグカップ','トートバッグ','傘','キャンドル','花瓶','コースター'][1+(un*6)::INT%6]
    WHEN '食品' THEN ['コーヒー豆','クッキー','紅茶','はちみつ','ジャム','チョコレート'][1+(un*6)::INT%6]
    WHEN '日用品' THEN ['ハンドクリーム','タオル','歯ブラシ','洗剤','石けん','スポンジ'][1+(un*6)::INT%6]
    WHEN '家電' THEN ['ドライヤー','電気ケトル','トースター','扇風機','加湿器','ライト'][1+(un*6)::INT%6]
    ELSE ['Tシャツ','靴下','帽子','マフラー','手袋','パーカー'][1+(un*6)::INT%6] END
    || ' ' || lpad(((hash(id,'m') % 9000)+1000)::VARCHAR, 4, '0') AS name,
  category,
  CASE WHEN uz < .003 THEN NULL
       WHEN us < .12 THEN [500, 800, 980, 1000, 1000, 1200, 1500, 2000, 3000][1+(us/.12*9)::INT%9]
       ELSE greatest(50, round(raw/10)*10)::INT END AS price
FROM p
""")


def q(sql: str) -> list:
    return con.execute(sql).fetchall()


d = {}
d["total"] = q("select count(*) from products")[0][0]
d["by_cat_band"] = q("""
select category,
 case when price is null then 'NULL' when price<500 then 'b0' when price<1000 then 'b1' when price<2000 then 'b2' when price<5000 then 'b3' else 'b4' end band,
 count(*) from products group by all order by all""")
d["cat_c"] = q(
    """select category, case when price is null then 'N' when price>=1000 then 'T' else 'F' end, count(*) from products group by all order by all"""
)
d["q1"] = q(
    "select count(*) from products where category='文具' or category='雑貨' and price>=1000"
)[0][0]
d["q1_paren"] = q(
    "select count(*) from products where (category='文具' or category='雑貨') and price>=1000"
)[0][0]
d["q2"] = q(
    "select count(*) from (select id,name,category,price from products where category='文具' except select id,name,category,price from products where price>=1000)"
)[0][0]
d["q2_andnot"] = q(
    "select count(*) from products where category='文具' and not (price>=1000)"
)[0][0]
d["q2_rev"] = q(
    "select count(*) from (select id,name,category,price from products where price>=1000 except select id,name,category,price from products where category='文具')"
)[0][0]
d["near"] = q(
    "select category, price, count(*) from products where price between 950 and 1050 and category in ('文具','雑貨') group by all order by all"
)
samp = {}
regions = {
    "st_T": "category='文具' and price>=1000",
    "st_F": "category='文具' and price<1000",
    "st_N": "category='文具' and price is null",
    "zk_T": "category='雑貨' and price>=1000",
    "zk_F": "category='雑貨' and price<1000",
    "zk_N": "category='雑貨' and price is null",
    "ot_T": "category not in ('文具','雑貨') and price>=1000",
    "ot_F": "category not in ('文具','雑貨') and price<1000",
    "st_1000": "category='文具' and price=1000",
    "zk_1000": "category='雑貨' and price=1000",
}
for k, w in regions.items():
    samp[k] = q(
        f"select id,name,category,price from products where {w} order by hash(id,'pick') limit 3"
    )
d["samples"] = samp
(HERE / "data.json").write_text(
    json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
)
print({k: v for k, v in d.items() if k not in ("samples", "by_cat_band", "near")})
print(d["near"])
