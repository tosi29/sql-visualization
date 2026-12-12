-- 集合演算を変える（UNION → EXCEPT）
-- 「文具か 1000 円以上」から「文具のうち 1000 円以上を除く」へ。A と B の流れはそのまま。
SELECT id, name, category, price FROM products WHERE category = '文具'
UNION
SELECT id, name, category, price FROM products WHERE price >= 1000;
-- 書き直し後
SELECT id, name, category, price FROM products WHERE category = '文具'
EXCEPT
SELECT id, name, category, price FROM products WHERE price >= 1000;
