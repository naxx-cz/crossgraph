package com.example.quarkus;

import io.quarkus.hibernate.orm.panache.PanacheRepository;

public class ItemRepository implements PanacheRepository<ItemEntity> {}
