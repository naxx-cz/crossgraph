package main

import "github.com/labstack/echo/v4"

func main() {
	e := echo.New()
	e.GET("/api/echo/orders", listOrders)
	e.POST("/api/echo/orders", createOrder)
}

func listOrders(c echo.Context) error {
	return c.JSON(200, []string{})
}

func createOrder(c echo.Context) error {
	return c.JSON(201, map[string]string{"ok": "true"})
}
