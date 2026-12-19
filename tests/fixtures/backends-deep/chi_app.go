package main

import (
	"net/http"

	"github.com/go-chi/chi/v5"
)

func main() {
	r := chi.NewRouter()
	r.Get("/health", health)
	r.Route("/api", func(r chi.Router) {
		r.Get("/chi/orders", listOrders)
		r.Post("/chi/orders", createOrder)
		r.Put("/chi/orders/{id}", replaceOrder)
		r.Patch("/chi/orders/{id}", patchOrder)
		r.Delete("/chi/orders/{id}", deleteOrder)
	})
	http.HandleFunc("/ready", ready)
	mux := http.NewServeMux()
	mux.HandleFunc("GET /status", status)
}

func health(w http.ResponseWriter, r *http.Request)  {}
func ready(w http.ResponseWriter, r *http.Request)   {}
func status(w http.ResponseWriter, r *http.Request)  {}
func listOrders(w http.ResponseWriter, r *http.Request) {}
func createOrder(w http.ResponseWriter, r *http.Request) {}
func replaceOrder(w http.ResponseWriter, r *http.Request) {}
func patchOrder(w http.ResponseWriter, r *http.Request) {}
func deleteOrder(w http.ResponseWriter, r *http.Request) {}
