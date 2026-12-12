-- 括弧を足して、AND のかかり方を直す
-- patterns/04 の書き直し。値段の条件が雑貨だけでなく文具にもかかるようになる。
SELECT id, name, category, price
FROM products
WHERE category = '文具'
   OR category = '雑貨'
  AND price >= 1000;
-- 書き直し後
SELECT id, name, category, price
FROM products
WHERE (category = '文具' OR category = '雑貨')
  AND price >= 1000;
