package com.example.client;

import org.springframework.ws.client.core.WebServiceTemplate;

public class OrderSoapClient {
    private static final String NAMESPACE = "http://example.com/orders";
    private final WebServiceTemplate webServiceTemplate;

    public OrderSoapClient(WebServiceTemplate webServiceTemplate) {
        this.webServiceTemplate = webServiceTemplate;
    }

    public GetOrderResponse fetch(GetOrderRequest request) {
        return (GetOrderResponse) webServiceTemplate.marshalSendAndReceive(
            "http://orders/ws",
            request
        );
    }

    public Object fetchSource() {
        return webServiceTemplate.sendSourceAndReceive("http://orders/ws", null, null);
    }
}
