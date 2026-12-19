package com.example.quarkus;

import io.quarkus.hibernate.orm.panache.PanacheEntity;
import jakarta.persistence.Entity;
import jakarta.persistence.NamedQuery;
import jakarta.persistence.Table;

@Entity
@Table(name = "qx_invoices")
@NamedQuery(name = "Invoice.all", query = "SELECT * FROM qx_invoices")
public class InvoiceEntity extends PanacheEntity {
    public String number;
}
