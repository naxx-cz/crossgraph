CREATE TABLE orders (
    id BIGINT PRIMARY KEY,
    sku VARCHAR(64) NOT NULL,
    qty INT NOT NULL
);

INSERT INTO orders (id, sku, qty) VALUES (1, 'sku-1', 1);
