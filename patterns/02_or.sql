-- 型B: 複数の WHERE 条件を OR でつないでしぼる
-- どれか 1 つでも当てはまれば残る。
SELECT id, name, category, price
FROM products
WHERE category = '食品'
   OR price >= 2000
   OR name = 'タオル';
