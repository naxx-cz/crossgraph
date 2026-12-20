package com.example.orders;

import org.springframework.ws.server.endpoint.annotation.Endpoint;
import org.springframework.ws.server.endpoint.annotation.PayloadRoot;
import org.springframework.ws.server.endpoint.annotation.SoapAction;

@Endpoint
public class OrderEndpoint {
    @PayloadRoot(namespace = "http://example.com/orders", localPart = "GetOrderRequest")
    @SoapAction("http://example.com/orders/GetOrder")
    public GetOrderResponse getOrder(GetOrderRequest request) {
        return new GetOrderResponse();
    }
}
