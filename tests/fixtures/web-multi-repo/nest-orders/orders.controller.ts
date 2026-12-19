import { Controller, Get, Post } from "@nestjs/common";
import { HttpService } from "@nestjs/axios";

@Controller("api/orders")
export class OrdersController {
  constructor(private readonly httpService: HttpService) {}

  @Get()
  list() {
    return [];
  }

  @Post()
  create() {
    return { ok: true };
  }

  @Get(":id")
  getOne() {
    return { id: "1" };
  }

  loadInventory(sku: string) {
    return this.httpService.get(`/api/inventory/${sku}`);
  }
}
