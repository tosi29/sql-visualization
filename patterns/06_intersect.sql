-- 型A INTERSECT 型A（積集合）
-- 文具で、しかも 1000 円以上。
-- WHERE category = '文具' AND price >= 1000 と同じ結果になる。
SELECT id, name, category, price FROM products WHERE category = '文具'
INTERSECT
SELECT id, name, category, price FROM products WHERE price >= 1000;
