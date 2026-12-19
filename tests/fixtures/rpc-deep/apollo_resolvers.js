const resolvers = {
  Query: {
    order: () => ({ id: "1" }),
    orders: () => [],
  },
  Mutation: {
    createOrder: () => ({ id: "1" }),
  },
  Subscription: {
    orderUpdated: () => ({ id: "1" }),
  },
};

module.exports = { resolvers };
