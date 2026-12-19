package com.example.sql;

import jakarta.persistence.EntityManager;
import org.springframework.data.jpa.repository.Query;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.simple.JdbcClient;

public class ReportRepository {
    private final JdbcTemplate jdbcTemplate;
    private final JdbcClient jdbcClient;
    private final EntityManager entityManager;

    public ReportRepository(JdbcTemplate jdbcTemplate, JdbcClient jdbcClient, EntityManager entityManager) {
        this.jdbcTemplate = jdbcTemplate;
        this.jdbcClient = jdbcClient;
        this.entityManager = entityManager;
    }

    @Query(value = "SELECT id, total FROM qx_invoices WHERE id = :id", nativeQuery = true)
    public Object findInvoice(Long id) {
        return null;
    }

    public void load() {
        jdbcTemplate.query("SELECT id FROM qx_invoices", (rs, row) -> rs.getLong("id"));
        jdbcTemplate.update("UPDATE qx_invoices SET total = 1 WHERE id = 2");
        jdbcClient.sql("DELETE FROM qx_invoices WHERE id = 3").update();
        entityManager.createNativeQuery("SELECT total FROM qx_invoices WHERE id = 4");
    }
}
