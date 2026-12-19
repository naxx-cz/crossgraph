using System.ComponentModel.DataAnnotations.Schema;
using Microsoft.EntityFrameworkCore;

[Table("billing")]
public class BillingRecord
{
    public string Id { get; set; } = "";
}

[Table("orders")]
public class Order
{
    public string Id { get; set; } = "";
    public string Sku { get; set; } = "";
}

public class BillingContext : DbContext
{
    public DbSet<BillingRecord> Billing { get; set; }
    public DbSet<Order> Orders { get; set; }

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<Order>().ToTable("orders");
        modelBuilder.Entity<BillingRecord>().ToTable("billing");
    }
}
