-- INNER JOIN を WHERE でしぼる
-- 結びつけた組を、左の表（商品）の列の条件でしぼる。
SELECT products.name, orders.order_id, orders.quantity
FROM products
INNER JOIN orders ON products.id = orders.product_id
WHERE products.category = '食品';
