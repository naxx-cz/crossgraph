import { Injectable } from "@angular/core";
import { HttpClient } from "@angular/common/http";

@Injectable({ providedIn: "root" })
export class OrdersService {
  constructor(private readonly http: HttpClient) {}

  list() {
    return this.http.get<unknown[]>("/api/orders");
  }

  create(order: unknown) {
    return this.http.post("/api/orders", order);
  }

  get(id: string) {
    return this.http.get(`/api/orders/${id}`);
  }

  update(id: string, order: unknown) {
    return this.http.patch(`/api/orders/${id}`, order);
  }

  remove(id: string) {
    return this.http.delete(`/api/orders/${id}`);
  }
}
