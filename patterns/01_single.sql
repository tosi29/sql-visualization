-- 型A: 1 つの WHERE 条件でしぼる
SELECT id, name, category, price
FROM products
WHERE category = '文具';
