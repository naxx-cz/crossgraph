import { useMutation, useQuery } from "@tanstack/react-query";
import useSWR from "swr";
import axios from "axios";

export function OrderBoard() {
  const orders = useQuery({
    queryKey: ["orders"],
    queryFn: () => axios.get("/api/orders"),
  });
  const create = useMutation({
    mutationFn: () => fetch("/api/orders", { method: "POST" }),
  });
  return { orders, create };
}

export function useInventory(sku: string) {
  return useSWR(`/api/inventory/${sku}`, (url: string) => fetch(url));
}

export function useOrder(id: string) {
  return useQuery({
    queryKey: ["order", id],
    queryFn: () => fetch(`/api/orders/${id}`),
  });
}
