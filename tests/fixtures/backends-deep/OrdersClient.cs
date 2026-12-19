using System.Net.Http;
using System.Net.Http.Json;
using Refit;

public interface IInventoryApi
{
    [Get("/api/inventory/{sku}")]
    Task<string> GetInventory(string sku);

    [Post("/api/inventory/{sku}")]
    Task Reserve(string sku);
}

public class OrdersClient
{
    private readonly HttpClient _client;

    public OrdersClient(HttpClient client)
    {
        _client = client;
    }

    public async Task Call()
    {
        await _client.GetAsync("http://orders/api/orders");
        await _client.PostAsync("http://orders/api/orders", null);
        await _client.PostAsJsonAsync("http://orders/api/orders", new { id = "1" });
        await _client.PutAsync("http://orders/api/orders/1", null);
        await _client.DeleteAsync("http://orders/api/orders/1");
        var request = new HttpRequestMessage(HttpMethod.Patch, "http://orders/api/orders/1");
        await _client.SendAsync(request);
    }
}
