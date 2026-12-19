package com.example.orders;

import java.util.List;
import org.springframework.stereotype.Service;

@Service
public class OrderService {
    private final OrderRepository orderRepository;
    private final InventoryClient inventoryClient;
    private final OrderEvents orderEvents;
    private final OrderNotifications orderNotifications;

    public OrderService(
            OrderRepository orderRepository,
            InventoryClient inventoryClient,
            OrderEvents orderEvents,
            OrderNotifications orderNotifications) {
        this.orderRepository = orderRepository;
        this.inventoryClient = inventoryClient;
        this.orderEvents = orderEvents;
        this.orderNotifications = orderNotifications;
    }

    public List<Order> list(String sku) {
        return orderRepository.findBySku(sku);
    }

    public Order create(Order order) {
        inventoryClient.getInventory(order.getSku());
        orderRepository.insertOrder(order.getId(), order.getSku(), order.getQty());
        orderEvents.publishCreated(order);
        orderNotifications.notifyCreated(order);
        return order;
    }
}
