-- 関門の値を変える
-- 「やっぱり 2000 円以上で」と言われたときの書き直し。関門の数も並びも変わらない。
SELECT id, name, category, price
FROM products
WHERE category = '雑貨'
  AND price >= 1000;
-- 書き直し後
SELECT id, name, category, price
FROM products
WHERE category = '雑貨'
  AND price >= 2000;
