-- OR の道を 1 本足す
-- 「食品も入れて」と言われたときの書き直し。
SELECT id, name, category, price
FROM products
WHERE category = '雑貨';
-- 書き直し後
SELECT id, name, category, price
FROM products
WHERE category = '雑貨'
   OR category = '食品';
