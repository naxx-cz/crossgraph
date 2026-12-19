CREATE TABLE orders (
    id BIGINT PRIMARY KEY,
    sku VARCHAR(64) NOT NULL,
    qty INT NOT NULL
);

CREATE TABLE inventory (
    sku VARCHAR(64) PRIMARY KEY,
    qty INT NOT NULL
);
