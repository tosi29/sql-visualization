-- 関門を 1 つ足す
-- 「雑貨を出して」に「1000 円以上だけ」と付け足したときの書き直し。
SELECT id, name, category, price
FROM products
WHERE category = '雑貨';
-- 書き直し後
SELECT id, name, category, price
FROM products
WHERE category = '雑貨'
  AND price >= 1000;
