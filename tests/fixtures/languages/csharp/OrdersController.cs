using Microsoft.AspNetCore.Mvc;

[ApiController]
[Route("api/orders")]
public class OrdersController : ControllerBase
{
    [HttpGet]
    public IActionResult List()
    {
        return Ok();
    }

    [HttpPost("{id}")]
    public IActionResult Create(string id)
    {
        return Ok(id);
    }
}

public interface IOrderService
{
    void Create();
}
