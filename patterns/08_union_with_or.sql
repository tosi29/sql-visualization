-- 型B UNION 型A
-- 雑貨か食品、または 600 円以下。
SELECT id, name, category, price FROM products
WHERE category = '雑貨' OR category = '食品'
UNION
SELECT id, name, category, price FROM products
WHERE price <= 600;
