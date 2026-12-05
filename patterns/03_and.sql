-- 型C: 複数の WHERE 条件を AND でつないでしぼる
-- すべてに当てはまったものだけが残る。
SELECT id, name, category, price
FROM products
WHERE category = '雑貨'
  AND price >= 1000;
