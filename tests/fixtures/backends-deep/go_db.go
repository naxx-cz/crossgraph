package main

import (
	"database/sql"

	"github.com/jmoiron/sqlx"
	"gorm.io/gorm"
)

type InventoryItem struct {
	SKU string
	Qty int
}

func (InventoryItem) TableName() string {
	return "inventory"
}

func loadInventory(db *sql.DB, xdb *sqlx.DB, gdb *gorm.DB) {
	db.Query("SELECT sku, qty FROM inventory WHERE sku = $1", "sku-1")
	db.QueryRow("SELECT qty FROM inventory WHERE sku = $1", "sku-1")
	db.Exec("UPDATE inventory SET qty = qty - 1 WHERE sku = $1", "sku-1")
	xdb.Select(&[]InventoryItem{}, "SELECT sku, qty FROM inventory")
	xdb.Get(&InventoryItem{}, "SELECT sku, qty FROM inventory WHERE sku = $1", "sku-1")
	gdb.Table("inventory_audit").Find(&[]InventoryItem{})
}
