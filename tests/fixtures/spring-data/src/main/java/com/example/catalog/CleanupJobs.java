package com.example.catalog;

import net.javacrumbs.shedlock.spring.annotation.SchedulerLock;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
public class CleanupJobs {
    private final JdbcTemplate jdbcTemplate;

    public CleanupJobs(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    @Scheduled(cron = "${jobs.cleanup.cron}")
    @SchedulerLock(name = "cleanupOrderItems")
    public void cleanup() {
        jdbcTemplate.update("DELETE FROM order_item_audit WHERE stale = true");
    }

    @Scheduled(fixedRate = 5000, fixedDelay = 1000)
    public void heartbeat() {}
}
