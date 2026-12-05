-- AND と OR を括弧なしで混ぜる
-- AND が OR より先に結びつくので、値段の条件は雑貨にだけかかる。文具は値段を問わず残る。
-- (category = '文具' OR category = '雑貨') AND price >= 1000 とは結果が違う。
SELECT id, name, category, price
FROM products
WHERE category = '文具'
   OR category = '雑貨'
  AND price >= 1000;
