from sqlalchemy import text

USER_SQL = text("SELECT id, email FROM users WHERE id = :id")
PAYMENT_SQL = text("SELECT id, amount FROM payments WHERE user_id = :user_id")
