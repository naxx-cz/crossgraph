using System.Net.Http;
using Confluent.Kafka;
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;

[ApiController]
[Route("api/[controller]")]
public class BillingController : ControllerBase
{
    private readonly HttpClient _client;
    private readonly BillingContext _db;

    public BillingController(HttpClient client, BillingContext db)
    {
        _client = client;
        _db = db;
    }

    [HttpGet("{id}")]
    public async Task<IActionResult> Get(string id)
    {
        await _client.GetAsync("http://python-orders/api/orders");
        _db.Orders.FromSqlRaw("SELECT id, sku FROM orders");
        return Ok(id);
    }
}

public class BillingConsumer
{
    public void Start(IConsumer<string, string> consumer)
    {
        consumer.Subscribe("order-events");
    }
}
