-- 全パターン共通の小さなサンプルデータ。商品表 1 つだけ（JOIN は将来の課題）。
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
