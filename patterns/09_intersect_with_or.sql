-- 型B INTERSECT 型A
-- 雑貨か食品のうち、1000 円未満のもの。
SELECT id, name, category, price FROM products
WHERE category = '雑貨' OR category = '食品'
INTERSECT
SELECT id, name, category, price FROM products
WHERE price < 1000;
