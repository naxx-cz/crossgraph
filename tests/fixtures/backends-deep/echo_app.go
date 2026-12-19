package main

import "github.com/labstack/echo/v4"

func main() {
	e := echo.New()
	api := e.Group("/api")
	api.GET("/echo/orders", listOrders)
	api.POST("/echo/orders", createOrder)
	api.PUT("/echo/orders/:id", replaceOrder)
	api.PATCH("/echo/orders/:id", patchOrder)
	api.DELETE("/echo/orders/:id", deleteOrder)
}

func listOrders(c echo.Context) error    { return nil }
func createOrder(c echo.Context) error   { return nil }
func replaceOrder(c echo.Context) error  { return nil }
func patchOrder(c echo.Context) error    { return nil }
func deleteOrder(c echo.Context) error   { return nil }
