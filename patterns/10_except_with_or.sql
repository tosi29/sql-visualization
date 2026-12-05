-- 型B EXCEPT 型A
-- 文具か雑貨から、2000 円以上のものを除く。
SELECT id, name, category, price FROM products
WHERE category = '文具' OR category = '雑貨'
EXCEPT
SELECT id, name, category, price FROM products
WHERE price >= 2000;
