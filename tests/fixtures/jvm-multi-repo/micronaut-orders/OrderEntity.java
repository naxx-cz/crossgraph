package com.example.micronaut;

import io.micronaut.data.annotation.MappedEntity;
import io.micronaut.data.annotation.Query;
import io.micronaut.data.jdbc.annotation.JdbcRepository;
import io.micronaut.data.model.query.builder.sql.Dialect;
import io.micronaut.data.repository.CrudRepository;

@MappedEntity("mn_orders")
public class OrderEntity {
    private Long id;
}

@JdbcRepository(dialect = Dialect.ANSI)
interface OrderJdbcRepository extends CrudRepository<OrderEntity, Long> {
    @Query("SELECT * FROM mn_orders WHERE id = :id")
    OrderEntity findOne(Long id);
}
