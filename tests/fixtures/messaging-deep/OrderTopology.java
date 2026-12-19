package com.example.streams;

import org.apache.kafka.streams.StreamsBuilder;
import org.apache.kafka.streams.kstream.Consumed;
import org.apache.kafka.streams.kstream.KStream;
import org.apache.kafka.streams.kstream.Produced;

public class OrderTopology {
    public void build(StreamsBuilder builder) {
        KStream<String, String> raw = builder.stream("orders.raw");
        builder.table("orders.table");
        builder.globalTable("orders.global");
        raw.to("order-events", Produced.with(null, null));
        raw.through("orders.repartition");
        builder.stream("orders.raw", Consumed.with(null, null));
    }
}
