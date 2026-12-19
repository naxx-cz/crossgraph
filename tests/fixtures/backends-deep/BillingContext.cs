using System.ComponentModel.DataAnnotations.Schema;
using Microsoft.EntityFrameworkCore;

[Table("billing")]
public class BillingRecord
{
    public string Id { get; set; } = "";
}

public class Order
{
    public string Id { get; set; } = "";
}

public class BillingContext : DbContext
{
    public DbSet<BillingRecord> Billing { get; set; }
    public DbSet<Order> Orders { get; set; }

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<Order>().ToTable("orders");
    }

    public void Load()
    {
        Orders.FromSqlRaw("SELECT id FROM orders");
        Database.ExecuteSqlRaw("UPDATE billing SET status = 'paid'");
    }
}
