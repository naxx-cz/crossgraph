package main

import "github.com/gin-gonic/gin"

func main() {
	r := gin.Default()
	r.GET("/health", health)
	api := r.Group("/api")
	api.GET("/orders", listOrders)
	api.POST("/orders", createOrder)
	api.PUT("/orders/:id", replaceOrder)
	api.PATCH("/orders/:id", patchOrder)
	api.DELETE("/orders/:id", deleteOrder)
}

func health(c *gin.Context)        {}
func listOrders(c *gin.Context)    {}
func createOrder(c *gin.Context)   {}
func replaceOrder(c *gin.Context)  {}
func patchOrder(c *gin.Context)    {}
func deleteOrder(c *gin.Context)   {}
