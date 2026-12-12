-- INNER JOIN（両方に相手がある組だけ）
-- 商品に注文を結びつける。注文の無い商品と、商品表に無い注文は消える。
-- 注文が 2 件ある商品は 2 行になる。
SELECT products.name, orders.order_id, orders.quantity
FROM products
INNER JOIN orders ON products.id = orders.product_id;
