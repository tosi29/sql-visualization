-- 型A UNION 型A（和集合）
-- 文具、または 2000 円以上。両方に当てはまる万年筆は 1 行にまとまる。
-- WHERE category = '文具' OR price >= 2000 と同じ結果になる。
SELECT id, name, category, price FROM products WHERE category = '文具'
UNION
SELECT id, name, category, price FROM products WHERE price >= 2000;
