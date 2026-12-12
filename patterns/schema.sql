-- 全パターン共通の小さなサンプルデータ。商品表と、JOIN の題材にする注文表。
CREATE TABLE products (
    id       INTEGER PRIMARY KEY,
    name     VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    price    INTEGER NOT NULL
);

INSERT INTO products VALUES
    (1,  'ノート',         '文具',   300),
    (2,  'ボールペン',     '文具',   150),
    (3,  '万年筆',         '文具',   3500),
    (4,  'マグカップ',     '雑貨',   900),
    (5,  'トートバッグ',   '雑貨',   1800),
    (6,  '傘',             '雑貨',   2500),
    (7,  'コーヒー豆',     '食品',   1200),
    (8,  'クッキー',       '食品',   500),
    (9,  '紅茶',           '食品',   800),
    (10, 'ハンドクリーム', '日用品', 600),
    (11, 'タオル',         '日用品', 1000);

-- 注文表。JOIN で行が消える・増えるところを見せるため、次のようにしてある。
-- * ノート（1）とコーヒー豆（7）は注文が 2 件ずつある（結合すると行が増える）
-- * 注文が 1 件も無い商品がある（INNER JOIN で消える）
-- * 注文 107 の商品 12 は、販売を終えて商品表から消えている（相手が無い注文）
CREATE TABLE orders (
    order_id   INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL,
    quantity   INTEGER NOT NULL
);

INSERT INTO orders VALUES
    (101, 1,  3),
    (102, 1,  1),
    (103, 4,  2),
    (104, 7,  1),
    (105, 7,  4),
    (106, 9,  2),
    (107, 12, 1);
