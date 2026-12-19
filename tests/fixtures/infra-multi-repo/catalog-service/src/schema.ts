import { integer, pgTable, varchar } from "drizzle-orm/pg-core";
import { Entity, Column, PrimaryGeneratedColumn } from "typeorm";

@Entity("catalog_items")
export class CatalogItem {
  @PrimaryGeneratedColumn()
  id!: number;

  @Column()
  sku!: string;
}

export const products = pgTable("catalog_products", {
  id: integer("id").primaryKey(),
  categoryId: integer("category_id").references(() => categories.id),
  name: varchar("name", { length: 128 }),
});

export const categories = pgTable("catalog_categories", {
  id: integer("id").primaryKey(),
  name: varchar("name", { length: 128 }),
});
