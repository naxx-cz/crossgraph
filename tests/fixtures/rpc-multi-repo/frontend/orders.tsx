import { gql, useMutation, useQuery } from "@apollo/client";

const GET_ORDER = gql`
  query GetOrder($id: ID!) {
    order(id: $id) {
      id
      sku
    }
  }
`;

const CREATE_ORDER = gql`
  mutation CreateOrder($sku: String!) {
    createOrder(sku: $sku) {
      id
    }
  }
`;

export function OrdersPage() {
  useQuery(GET_ORDER, { variables: { id: "1" } });
  useMutation(CREATE_ORDER);
  return null;
}
