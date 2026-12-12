-- 関門を入れ替え、列をしぼる
-- 別の列の関門に替わったものは「削除」と「追加」の組として示す。結果の列の変更も示す。
SELECT id, name, category, price
FROM products
WHERE category = '食品'
  AND price < 1000;
-- 書き直し後
SELECT id, name
FROM products
WHERE category = '食品'
  AND NOT (name = 'クッキー');
