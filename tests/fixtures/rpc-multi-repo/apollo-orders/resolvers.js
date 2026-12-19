const resolvers = {
  Query: {
    order: ({ id }) => ({ id, sku: "sku-1" }),
  },
  Mutation: {
    createOrder: ({ sku }) => ({ id: "1", sku }),
  },
};

module.exports = { resolvers };
