import nats


async def nats_flow(nc) -> None:
    await nc.publish("orders.created", b"x")
    await nc.request("orders.created", b"x")
    await nc.subscribe("orders.created")
    js = nc.jetstream()
    await js.publish("orders.created", b"x")
    await js.subscribe("orders.created")
