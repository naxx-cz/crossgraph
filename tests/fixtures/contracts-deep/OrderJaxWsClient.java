package com.example.client;

import jakarta.xml.ws.Service;
import jakarta.xml.ws.WebServiceClient;

@WebServiceClient(name = "OrderPort", targetNamespace = "http://example.com/orders")
public class OrderJaxWsClient {
    public OrderPort getOrderPort() {
        Service service = Service.create(null, null);
        return service.getPort(OrderPort.class);
    }

    public GetOrderResponse call(OrderPort port) {
        return port.GetOrder(new GetOrderRequest());
    }
}
