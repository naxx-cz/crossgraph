package com.example.helidonse;

import io.helidon.dbclient.DbClient;
import io.helidon.webclient.WebClient;
import io.helidon.webserver.Routing;
import io.helidon.webserver.http.HttpRouting;

public class AdminServer {
    public void routing(HttpRouting.Builder routing) {
        routing.get("/hse/admin", (req, res) -> res.send("ok"));
        routing.post("/hse/admin", (req, res) -> res.send("created"));
        routing.register("/hse", this::api);
    }

    private void api(HttpRouting.Builder routing) {
        routing.put("/items/{id}", (req, res) -> res.send("updated"));
        routing.patch("/items/{id}", (req, res) -> res.send("patched"));
        routing.delete("/items/{id}", (req, res) -> res.send("deleted"));
    }

    public void se(Routing.Builder routing) {
        routing.get("/hse/health", (req, res) -> res.send("ok"));
    }

    public void call(WebClient webClient, DbClient dbClient) {
        webClient.get().uri("/qx/invoices").request();
        webClient.post().uri("/qx/invoices").submit("{}");
        dbClient.execute().query("SELECT id, total FROM qx_invoices");
        dbClient.execute().createDmlStatement("UPDATE qx_invoices SET total = 0 WHERE id = ?");
        dbClient.execute().dml("DELETE FROM qx_invoices WHERE id = ?");
    }
}
