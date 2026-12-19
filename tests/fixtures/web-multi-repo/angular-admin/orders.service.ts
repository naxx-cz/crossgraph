import { Injectable } from "@angular/core";
import { HttpClient } from "@angular/common/http";

@Injectable({ providedIn: "root" })
export class OrdersService {
  constructor(private readonly http: HttpClient) {}

  list() {
    return this.http.get("/api/orders");
  }

  get(id: string) {
    return this.http.get(`/api/orders/${id}`);
  }
}
