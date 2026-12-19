var builder = WebApplication.CreateBuilder(args);
var app = builder.Build();

app.MapGet("/health", () => Results.Ok());
var api = app.MapGroup("/api");
api.MapGet("/minimal/orders", () => Results.Ok());
api.MapPost("/minimal/orders", () => Results.Ok());
api.MapPut("/minimal/orders/{id}", (string id) => Results.Ok(id));
api.MapPatch("/minimal/orders/{id}", (string id) => Results.Ok(id));
api.MapDelete("/minimal/orders/{id}", (string id) => Results.Ok(id));

app.Run();
