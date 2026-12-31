package com.example.micronaut;

import io.micronaut.scheduling.annotation.Scheduled;

public class CatalogJobs {
    @Scheduled(cron = "${jobs.cron}")
    public void tick() {}
}
