-- LEFT JOIN（左の表の行はすべて残す）
-- 注文の無い商品も、注文の列を空欄（NULL）にして残る。商品表に無い注文は消える。
SELECT products.name, orders.order_id, orders.quantity
FROM products
LEFT JOIN orders ON products.id = orders.product_id;
