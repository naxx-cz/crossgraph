import { Controller, Get, Post, Put, Patch, Delete, All } from "@nestjs/common";
import { HttpService } from "@nestjs/axios";
import { MessagePattern, EventPattern } from "@nestjs/microservices";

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

  @Put(":id")
  replace() {
    return { ok: true };
  }

  @Patch(":id")
  update() {
    return { ok: true };
  }

  @Delete(":id")
  remove() {
    return { ok: true };
  }

  @All("health")
  health() {
    return { ok: true };
  }

  async loadInventory(sku: string) {
    return this.httpService.get(`/api/inventory/${sku}`);
  }

  @MessagePattern("orders.lookup")
  lookup() {
    return { ok: true };
  }

  @EventPattern("orders.created")
  onCreated() {
    return { ok: true };
  }
}
