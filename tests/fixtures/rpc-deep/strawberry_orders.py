import strawberry


@strawberry.type
class Query:
    @strawberry.field
    def order(self, id: str) -> str:
        return id

    @strawberry.field
    def orders(self) -> list[str]:
        return []


@strawberry.type
class Mutation:
    @strawberry.mutation
    def create_order(self, sku: str) -> str:
        return sku
