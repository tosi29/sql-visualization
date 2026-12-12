-- LEFT JOIN を左の表の列でしぼる
-- 左の表（商品）の列の条件なら、注文の無い商品も条件しだいで残る。14 と見比べる。
SELECT products.name, orders.order_id, orders.quantity
FROM products
LEFT JOIN orders ON products.id = orders.product_id
WHERE products.category = '雑貨';
