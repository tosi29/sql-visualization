-- OR を AND に変える
-- 1 語の違いで、「どちらか」から「両方」に意味が変わる。結果の件数も大きく変わる。
SELECT id, name, category, price
FROM products
WHERE category = '雑貨'
   OR price >= 1000;
-- 書き直し後
SELECT id, name, category, price
FROM products
WHERE category = '雑貨'
  AND price >= 1000;
