package main

import (
	"net/http"

	"github.com/gin-gonic/gin"
	"github.com/segmentio/kafka-go"
)

type FulfillmentServer struct{}

func (s *FulfillmentServer) Health(w http.ResponseWriter, r *http.Request) {
	w.WriteHeader(http.StatusOK)
}

func health(c *gin.Context) {
	c.JSON(http.StatusOK, gin.H{"status": "ok"})
}

func fulfill(c *gin.Context) {
	http.Get("http://inventory-service/api/inventory/sku-1")
	c.JSON(http.StatusAccepted, gin.H{"status": "queued"})
}

func consumeOrders() {
	reader := kafka.NewReader(kafka.ReaderConfig{
		Brokers: []string{"kafka:9092"},
		Topic:   "order-events",
	})
	_ = reader
}

func main() {
	router := gin.Default()
	router.GET("/health", health)
	router.POST("/fulfill", fulfill)
	http.HandleFunc("/ready", nil)
	consumeOrders()
	router.Run(":8081")
}
