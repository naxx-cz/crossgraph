CREATE TABLE orders (
    id BIGINT PRIMARY KEY,
    sku VARCHAR(64) NOT NULL,
    qty INT NOT NULL
);

CREATE TABLE order_items (
    id BIGINT PRIMARY KEY,
    order_id BIGINT NOT NULL,
    sku VARCHAR(64) NOT NULL,
    CONSTRAINT fk_order_items_order FOREIGN KEY (order_id) REFERENCES orders(id)
);

ALTER TABLE orders ADD COLUMN note VARCHAR(128);
