using Confluent.Kafka;
using MassTransit;

public record OrderCreated(string Id);
public record ReserveInventory(string Sku);

public class OrderConsumer : IConsumer<OrderCreated>
{
    public Task Consume(ConsumeContext<OrderCreated> context)
    {
        return Task.CompletedTask;
    }
}

public class BillingPublisher
{
    public async Task Publish(IPublishEndpoint publishEndpoint, ISendEndpoint sendEndpoint)
    {
        await publishEndpoint.Publish<OrderCreated>(new OrderCreated("1"));
        await sendEndpoint.Send<ReserveInventory>(new ReserveInventory("sku-1"));
    }
}

public class KafkaBridge
{
    public async Task Run(IProducer<string, string> producer, IConsumer<string, string> consumer)
    {
        await producer.ProduceAsync("billing-events", new Message<string, string> { Value = "created" });
        consumer.Subscribe("order-events");
    }
}
