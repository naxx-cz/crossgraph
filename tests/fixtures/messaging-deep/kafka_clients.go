package main

import (
	"context"

	"github.com/IBM/sarama"
	"github.com/segmentio/kafka-go"
)

func kafkaGo() {
	writer := kafka.Writer{Topic: "go-orders"}
	reader := kafka.NewReader(kafka.ReaderConfig{Topic: "go-orders"})
	_ = writer
	_ = reader
}

func saramaFlow(producer sarama.SyncProducer, consumer sarama.Consumer, group sarama.ConsumerGroup) {
	_, _, _ = producer.SendMessage(&sarama.ProducerMessage{Topic: "sarama-orders"})
	_, _ = consumer.ConsumePartition("sarama-orders", 0, sarama.OffsetNewest)
	_ = group.Consume(context.Background(), []string{"sarama-orders"}, nil)
}
