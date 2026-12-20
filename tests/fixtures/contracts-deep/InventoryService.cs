using System.ServiceModel;

[ServiceContract(Name = "InventoryPort", Namespace = "http://example.com/inventory")]
public interface IInventoryService
{
    [OperationContract(Name = "Reserve", Action = "http://example.com/inventory/Reserve")]
    int Reserve(string sku);
}
