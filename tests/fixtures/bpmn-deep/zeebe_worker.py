from pyzeebe import ZeebeWorker, ZeebeClient, create_insecure_channel

channel = create_insecure_channel()
client = ZeebeClient(channel)
worker = ZeebeWorker(channel)


@worker.task(task_type="payment-charge")
async def charge(order_id: str) -> dict:
    return {"charged": True}


async def start() -> None:
    await client.run_process("payment-settlement", {"orderId": "o-1"})
    await client.publish_message(name="PaymentConfirmed", correlation_key="o-1")
