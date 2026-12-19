package orders

import (
	"context"

	pb "example/orders"
	"google.golang.org/grpc"
)

type orderServer struct {
	pb.UnimplementedOrderServiceServer
}

func Register(s *grpc.Server) {
	pb.RegisterOrderServiceServer(s, &orderServer{})
}

func (s *orderServer) GetOrder(ctx context.Context, req *pb.GetOrderRequest) (*pb.Order, error) {
	return &pb.Order{Id: req.Id}, nil
}
