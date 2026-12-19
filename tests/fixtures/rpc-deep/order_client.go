package gateway

import (
	"context"

	pb "example/orders"
	"google.golang.org/grpc"
)

func Fetch(conn *grpc.ClientConn, id string) error {
	client := pb.NewOrderServiceClient(conn)
	_, err := client.GetOrder(context.Background(), &pb.GetOrderRequest{Id: id})
	return err
}
