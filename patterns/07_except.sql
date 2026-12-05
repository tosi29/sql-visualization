-- 型A EXCEPT 型A（差集合）
-- 文具から、1000 円以上のものを除く。上下を入れ替えると意味が変わる。
-- WHERE category = '文具' AND NOT (price >= 1000) と同じ結果になる（列に NULL が無いとき）。
SELECT id, name, category, price FROM products WHERE category = '文具'
EXCEPT
SELECT id, name, category, price FROM products WHERE price >= 1000;
