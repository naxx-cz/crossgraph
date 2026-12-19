package main

import (
	"github.com/gin-gonic/gin"
	"github.com/jmoiron/sqlx"
)

type InventoryItem struct {
	SKU string `db:"sku"`
	Qty int    `db:"qty"`
}

func getInventory(c *gin.Context) {
	db := sqlx.MustConnect("postgres", "dsn")
	var item InventoryItem
	_ = db.Get(&item, "SELECT sku, qty FROM inventory WHERE sku = $1", c.Param("sku"))
	c.JSON(200, item)
}

func main() {
	r := gin.Default()
	api := r.Group("/api")
	api.GET("/inventory/:sku", getInventory)
	r.Run(":8081")
}
