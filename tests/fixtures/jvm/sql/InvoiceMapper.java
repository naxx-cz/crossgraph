package com.example.sql;

import org.apache.ibatis.annotations.Delete;
import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Select;
import org.apache.ibatis.annotations.Update;

public interface InvoiceMapper {
    @Select("SELECT id, total FROM qx_invoices WHERE id = #{id}")
    Object find(long id);

    @Insert("INSERT INTO qx_invoices (id, total) VALUES (#{id}, #{total})")
    void insert(long id, int total);

    @Update("UPDATE qx_invoices SET total = #{total} WHERE id = #{id}")
    void update(long id, int total);

    @Delete("DELETE FROM qx_invoices WHERE id = #{id}")
    void delete(long id);
}
