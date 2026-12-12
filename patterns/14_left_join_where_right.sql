-- LEFT JOIN を右の表の列でしぼる（よくある落とし穴）
-- 注文の無い商品も残すつもりの LEFT JOIN でも、WHERE で注文の列をしぼると、
-- 空欄（NULL）との比較は真にならないので、注文の無い商品は全部消える。結果は INNER JOIN と同じ。
SELECT products.name, orders.order_id, orders.quantity
FROM products
LEFT JOIN orders ON products.id = orders.product_id
WHERE orders.quantity >= 2;
