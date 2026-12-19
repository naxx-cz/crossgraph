package main

import (
	"context"

	pb "example/orders"
	"google.golang.org/grpc"
)

func fetch(conn *grpc.ClientConn) error {
	client := pb.NewOrderServiceClient(conn)
	_, err := client.GetOrder(context.Background(), &pb.GetOrderRequest{Id: "1"})
	return err
}

func main() {}
