package com.example.catalog;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;

public class OrderItemJdbc {
    public void load(JdbcTemplate jdbcTemplate, NamedParameterJdbcTemplate named) {
        jdbcTemplate.query("SELECT * FROM order_item_audit", (rs, n) -> null);
        named.query("SELECT * FROM order_item_details", java.util.Map.of(), (rs, n) -> null);
    }
}
