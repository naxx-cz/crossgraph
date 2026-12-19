package main

import "github.com/gofiber/fiber/v2"

func main() {
	app := fiber.New()
	api := app.Group("/api")
	api.Get("/fiber/orders", listOrders)
	api.Post("/fiber/orders", createOrder)
	api.Put("/fiber/orders/:id", replaceOrder)
	api.Patch("/fiber/orders/:id", patchOrder)
	api.Delete("/fiber/orders/:id", deleteOrder)
}

func listOrders(c *fiber.Ctx) error   { return nil }
func createOrder(c *fiber.Ctx) error  { return nil }
func replaceOrder(c *fiber.Ctx) error { return nil }
func patchOrder(c *fiber.Ctx) error   { return nil }
func deleteOrder(c *fiber.Ctx) error  { return nil }
