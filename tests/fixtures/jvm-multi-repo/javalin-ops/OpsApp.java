package com.example.javalin;

import io.javalin.Javalin;

public class OpsApp {
    public static void main(String[] args) {
        Javalin app = Javalin.create();
        app.get("/javalin/ops", ctx -> ctx.result("ok"));
        app.post("/javalin/ops", ctx -> ctx.result("created"));
        app.put("/javalin/ops/{id}", ctx -> ctx.result("updated"));
        app.patch("/javalin/ops/{id}", ctx -> ctx.result("patched"));
        app.delete("/javalin/ops/{id}", ctx -> ctx.result("deleted"));
    }
}
