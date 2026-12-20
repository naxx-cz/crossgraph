package fulfillment

import (
	"context"

	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/service/s3"
	"github.com/redis/go-redis/v9"
	"go.mongodb.org/mongo-driver/mongo"
)

func Sync(ctx context.Context, rdb *redis.Client, db *mongo.Database, es *elasticsearch.Client, id string) {
	rdb.Get(ctx, "order:"+id)
	rdb.Subscribe(ctx, "order-events")
	db.Collection("policies").Find(ctx, nil)
	es.Search(es.Search.WithIndex("orders-index"))
	_ = &s3.GetObjectInput{Bucket: aws.String("invoice-pdfs")}
}
