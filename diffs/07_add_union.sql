-- 集合演算を足す
-- 元の問い合わせを A にして、B の流れを UNION で足す。
SELECT id, name, category, price FROM products WHERE category = '文具';
-- 書き直し後
SELECT id, name, category, price FROM products WHERE category = '文具'
UNION
SELECT id, name, category, price FROM products WHERE price >= 2000;
