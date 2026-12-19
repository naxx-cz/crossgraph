from celery import Celery, shared_task

celery = Celery("orders")


@celery.task
def reserve_stock(sku: str) -> str:
    return sku


@shared_task(name="orders.charge")
def charge_order(order_id: str) -> str:
    return order_id


def enqueue(order_id: str) -> None:
    reserve_stock.delay("sku-1")
    charge_order.apply_async(args=[order_id])
    celery.send_task("orders.audit")
