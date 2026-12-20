package com.example.orders;

import jakarta.jws.WebMethod;
import jakarta.jws.WebService;

@WebService(
    name = "OrderPort",
    serviceName = "OrderService",
    targetNamespace = "http://example.com/orders"
)
public class InventoryWebService {
    @WebMethod(operationName = "GetInventory", action = "http://example.com/orders/GetInventory")
    public int getInventory(String sku) {
        return 42;
    }
}
