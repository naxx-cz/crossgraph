package com.example.quarkus;

import io.quarkus.scheduler.Scheduled;

public class ItemJobs {
    @Scheduled(every = "10s")
    public void tick() {}

    @Scheduled(cron = "${jobs.cron}")
    public void cron() {}
}
