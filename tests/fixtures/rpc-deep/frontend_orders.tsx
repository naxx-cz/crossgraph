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

export function OrderScreen() {
  const { data } = useQuery(GET_ORDER, { variables: { id: "1" } });
  const [createOrder] = useMutation(CREATE_ORDER);
  return (
    <button onClick={() => createOrder({ variables: { sku: data?.order?.sku } })}>
      {data?.order?.id}
    </button>
  );
}
