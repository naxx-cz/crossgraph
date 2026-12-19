import { useMutation, useQuery } from "@tanstack/react-query";
import { api, createOrder, listOrders } from "../api/client";

export function OrderBoard() {
  const orders = useQuery({
    queryKey: ["orders"],
    queryFn: () => listOrders(),
  });
  const remote = useQuery({
    queryKey: ["orders-remote"],
    queryFn: () => api.get("/orders"),
  });
  const create = useMutation({
    mutationFn: () => createOrder({ sku: "sku-1" }),
  });
  return { orders, remote, create };
}

export function useOrder(id: string) {
  return useQuery({
    queryKey: ["order", id],
    queryFn: () => fetch(`/api/orders/${id}`),
  });
}
