package payments

import "github.com/camunda/zeebe/clients/go/v8/pkg/zbc"

func Start(client zbc.Client) {
	client.NewJobWorker().JobType("payment-charge")
	client.NewCreateInstanceCommand().BPMNProcessId("payment-settlement")
	client.NewPublishMessageCommand().MessageName("PaymentConfirmed")
}
