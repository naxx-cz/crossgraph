using Microsoft.AspNetCore.Mvc;

[ApiController]
[Route("api/[controller]")]
public class OrdersController : ControllerBase
{
    [HttpGet]
    public IActionResult List()
    {
        return Ok();
    }

    [HttpPost]
    public IActionResult Create()
    {
        return Ok();
    }

    [HttpGet("{id}")]
    public IActionResult Get(string id)
    {
        return Ok(id);
    }

    [HttpPut("{id}")]
    public IActionResult Replace(string id)
    {
        return Ok(id);
    }

    [HttpPatch("{id}")]
    public IActionResult Patch(string id)
    {
        return Ok(id);
    }

    [HttpDelete("{id}")]
    public IActionResult Delete(string id)
    {
        return Ok(id);
    }
}
