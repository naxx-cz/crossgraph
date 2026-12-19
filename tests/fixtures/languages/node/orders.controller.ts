import { Controller, Get, Post } from "@nestjs/common";

@Controller("api/nest/orders")
export class OrdersController {
  @Get()
  list() {
    return [];
  }

  @Post()
  create() {
    return { ok: true };
  }
}
