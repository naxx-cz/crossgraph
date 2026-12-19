package main

import (
	"context"
	"net/http"

	"github.com/go-resty/resty/v2"
)

func callServices() {
	http.Get("http://orders/api/orders")
	http.Post("http://orders/api/orders", "application/json", nil)
	req, _ := http.NewRequest("PUT", "http://orders/api/orders/1", nil)
	_ = req
	ctx := context.Background()
	req2, _ := http.NewRequestWithContext(ctx, "DELETE", "http://orders/api/orders/1", nil)
	_ = req2
	client := resty.New()
	client.R().Get("http://inventory/api/inventory/sku-1")
	client.R().Post("http://inventory/api/inventory/sku-1")
	client.R().Patch("http://billing/api/billing/1")
}
