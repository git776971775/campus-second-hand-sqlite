from datetime import date
from pathlib import Path

from flask import Flask, redirect, render_template, request, url_for

from db import get_connection

app = Flask(__name__)
app.config["SECRET_KEY"] = "campus-second-hand-demo"


def run_sql_file(file_path: Path) -> None:
    sql_text = file_path.read_text(encoding="utf-8")
    with get_connection() as conn:
        conn.executescript(sql_text)
        conn.commit()


def init_database() -> None:
    run_sql_file(Path("sql/schema.sql"))
    run_sql_file(Path("sql/seed.sql"))


def ensure_schema_ready() -> None:
    required_tables = {"user", "item", "orders"}
    required_views = {"sold_items_view", "unsold_items_view"}
    with get_connection() as conn:
        table_rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        view_rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='view'"
        ).fetchall()

    current_tables = {row["name"] for row in table_rows}
    current_views = {row["name"] for row in view_rows}

    if not required_tables.issubset(current_tables) or not required_views.issubset(
        current_views
    ):
        init_database()


@app.before_request
def bootstrap_database() -> None:
    ensure_schema_ready()


def fetch_all(query: str, params=()):
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return rows


def fetch_one(query: str, params=()):
    with get_connection() as conn:
        row = conn.execute(query, params).fetchone()
    return row


@app.get("/")
def index():
    aggregate_total = fetch_one("SELECT COUNT(*) AS total_items FROM item")
    aggregate_by_category = fetch_all(
        """
        SELECT category, COUNT(*) AS cnt
        FROM item
        GROUP BY category
        ORDER BY cnt DESC, category
        """
    )
    aggregate_avg = fetch_one("SELECT ROUND(AVG(price), 2) AS avg_price FROM item")
    max_publisher = fetch_one(
        """
        SELECT u.user_id, u.user_name, COUNT(i.item_id) AS item_count
        FROM user u
        LEFT JOIN item i ON u.user_id = i.seller_id
        GROUP BY u.user_id, u.user_name
        ORDER BY item_count DESC, u.user_id
        LIMIT 1
        """
    )
    sold_view = fetch_all("SELECT * FROM sold_items_view ORDER BY item_id")
    unsold_view = fetch_all("SELECT * FROM unsold_items_view ORDER BY item_id")
    return render_template(
        "index.html",
        aggregate_total=aggregate_total,
        aggregate_by_category=aggregate_by_category,
        aggregate_avg=aggregate_avg,
        max_publisher=max_publisher,
        sold_view=sold_view,
        unsold_view=unsold_view,
    )


@app.get("/users")
def users():
    user_rows = fetch_all("SELECT * FROM user ORDER BY user_id")
    return render_template("users.html", users=user_rows)


@app.get("/items")
def items():
    all_items = fetch_all(
        """
        SELECT i.*, u.user_name AS seller_name
        FROM item i
        JOIN user u ON i.seller_id = u.user_id
        ORDER BY i.item_id
        """
    )

    unsold_items = fetch_all("SELECT * FROM item WHERE status = 0 ORDER BY item_id")
    expensive_items = fetch_all("SELECT * FROM item WHERE price > 30 ORDER BY price DESC")
    daily_goods_items = fetch_all(
        "SELECT * FROM item WHERE category IN ('DailyGoods', '生活用品') ORDER BY item_id"
    )
    u001_items = fetch_all("SELECT * FROM item WHERE seller_id = 'u001' ORDER BY item_id")

    return render_template(
        "items.html",
        all_items=all_items,
        unsold_items=unsold_items,
        expensive_items=expensive_items,
        daily_goods_items=daily_goods_items,
        u001_items=u001_items,
    )


@app.get("/orders")
def orders():
    all_orders = fetch_all(
        """
        SELECT o.order_id, o.item_id, i.item_name, o.buyer_id, u.user_name AS buyer_name, o.order_date
        FROM orders o
        JOIN item i ON o.item_id = i.item_id
        JOIN user u ON o.buyer_id = u.user_id
        ORDER BY o.order_id
        """
    )

    sold_with_buyer = fetch_all(
        """
        SELECT i.item_id, i.item_name, u.user_name AS buyer_name
        FROM item i
        JOIN orders o ON i.item_id = o.item_id
        JOIN user u ON o.buyer_id = u.user_id
        ORDER BY i.item_id
        """
    )

    u001_sold_status = fetch_all(
        """
        SELECT i.item_id, i.item_name,
               CASE WHEN o.item_id IS NULL THEN '未购买' ELSE '已购买' END AS purchased_status
        FROM item i
        LEFT JOIN orders o ON i.item_id = o.item_id
        WHERE i.seller_id = 'u001'
        ORDER BY i.item_id
        """
    )

    return render_template(
        "orders.html",
        all_orders=all_orders,
        sold_with_buyer=sold_with_buyer,
        u001_sold_status=u001_sold_status,
    )


@app.post("/ops/init-db")
def ops_init_db():
    init_database()
    return redirect(url_for("index"))


@app.post("/ops/add-custom-item")
def ops_add_custom_item():
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO item (item_id, item_name, category, price, status, seller_id)
            VALUES (?, ?, ?, ?, 0, ?)
            """,
            ("i006", "NotebookStand", "DailyGoods", 42, "u002"),
        )
        conn.commit()
    return redirect(url_for("items"))


@app.post("/ops/update-price")
def ops_update_price():
    item_id = request.form.get("item_id", "i003")
    new_price = request.form.get("new_price", "88")
    with get_connection() as conn:
        conn.execute("UPDATE item SET price = ? WHERE item_id = ?", (new_price, item_id))
        conn.commit()
    return redirect(url_for("items"))


@app.post("/ops/delete-unsold")
def ops_delete_unsold():
    item_id = request.form.get("item_id", "i005")
    with get_connection() as conn:
        conn.execute("DELETE FROM item WHERE item_id = ? AND status = 0", (item_id,))
        conn.commit()
    return redirect(url_for("items"))


@app.post("/purchase")
def purchase():
    item_id = request.form.get("item_id", "").strip()
    buyer_id = request.form.get("buyer_id", "").strip()
    order_id = request.form.get("order_id", "").strip()
    order_date = request.form.get("order_date", date.today().isoformat()).strip()

    if not item_id or not buyer_id or not order_id:
        return redirect(url_for("orders"))

    with get_connection() as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            item_row = conn.execute(
                "SELECT status FROM item WHERE item_id = ?", (item_id,)
            ).fetchone()
            if item_row is None or item_row["status"] != 0:
                conn.rollback()
                return redirect(url_for("orders"))

            conn.execute(
                """
                INSERT INTO orders (order_id, item_id, buyer_id, order_date)
                VALUES (?, ?, ?, ?)
                """,
                (order_id, item_id, buyer_id, order_date),
            )
            conn.commit()
        except Exception:
            conn.rollback()
    return redirect(url_for("orders"))


if __name__ == "__main__":
    ensure_schema_ready()
    app.run(host="0.0.0.0", port=5000, debug=True)

