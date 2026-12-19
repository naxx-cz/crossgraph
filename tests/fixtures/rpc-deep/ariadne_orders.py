from ariadne import QueryType, MutationType

query = QueryType()
mutation = MutationType()


@query.field("order")
def resolve_order(*_args):
    return {"id": "1"}


@mutation.field("createOrder")
def resolve_create(*_args):
    return {"id": "1"}
