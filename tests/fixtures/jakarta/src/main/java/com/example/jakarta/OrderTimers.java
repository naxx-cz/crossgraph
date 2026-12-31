package com.example.jakarta;

import jakarta.ejb.Schedule;
import jakarta.ejb.Singleton;

@Singleton
public class OrderTimers {
    @Schedule(hour = "2", minute = "30", persistent = false)
    public void nightly() {}
}
