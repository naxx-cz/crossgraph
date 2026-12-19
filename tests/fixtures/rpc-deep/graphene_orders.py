import graphene


class Query(graphene.ObjectType):
    order = graphene.Field(graphene.String)

    def resolve_order(self, info):
        return "1"
