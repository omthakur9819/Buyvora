import io
import os
import uuid
from functools import wraps

import pandas as pd
import psycopg2
import psycopg2.extras
from psycopg2 import errors as pg_errors
from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from db import get_conn, get_cursor

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB uploads

UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "static", "images")
ALLOWED_IMAGE = {"jpg", "jpeg", "png", "webp"}
CATEGORIES = [
    "Electronics",
    "Books",
    "Home & Kitchen",
    "Fashion",
    "Sports",
    "Toys",
    "Other",
]

# Remote demo images (Unsplash CDN — for local/student demos only).
WEB_PRODUCTS = [
    (
        "Studio Wireless Headphones",
        "Electronics",
        129.99,
        40,
        "Premium sound, ANC, 30-hour battery, fold-flat design.",
        "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=600&auto=format&fit=crop&q=80",
    ),
    (
        "The Art of Code",
        "Books",
        24.99,
        80,
        "Illustrated essays on programming craft, design, and creativity.",
        "https://images.unsplash.com/photo-1544947950-fa07a98d237f?w=600&auto=format&fit=crop&q=80",
    ),
    (
        "Pro Stand Mixer",
        "Home & Kitchen",
        149.00,
        15,
        "10-speed 5-quart bowl; whisk, dough hook, and paddle included.",
        "https://images.unsplash.com/photo-1556911220-bff31c812dba?w=600&auto=format&fit=crop&q=80",
    ),
    (
        "Classic Denim Jacket",
        "Fashion",
        79.95,
        50,
        "Relaxed fit, indigo wash, 100% cotton denim.",
        "https://images.unsplash.com/photo-1434389677669-e08b4cac3105?w=600&auto=format&fit=crop&q=80",
    ),
    (
        "Carbon Road Bike",
        "Sports",
        899.00,
        8,
        "Lightweight frame, carbon fork, 20-speed Shimano groupset.",
        "https://images.unsplash.com/photo-1485965120184-e220f721d03e?w=600&auto=format&fit=crop&q=80",
    ),
]


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_IMAGE


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)

    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Admin access only.", "danger")
            return redirect(url_for("index"))
        return f(*args, **kwargs)

    return decorated


def is_admin_user() -> bool:
    return session.get("role") == "admin"


def merge_session_cart_into_db(user_id: int) -> None:
    """Merge guest session cart into cart_items after login/signup."""
    sc = session.get("cart") or {}
    if not sc:
        return
    with get_cursor(commit=True, dict_rows=True) as cur:
        for pid_str, q in sc.items():
            try:
                pid = int(pid_str)
                add_q = int(q)
            except (TypeError, ValueError):
                continue
            if add_q < 1:
                continue
            cur.execute("SELECT stock FROM products WHERE product_id = %s", (pid,))
            row = cur.fetchone()
            if not row:
                continue
            stock = row["stock"]
            cur.execute(
                "SELECT quantity FROM cart_items WHERE user_id = %s AND product_id = %s",
                (user_id, pid),
            )
            ex = cur.fetchone()
            base = int(ex["quantity"]) if ex else 0
            new_qty = min(base + add_q, stock)
            if new_qty < 1:
                continue
            if ex:
                cur.execute(
                    """
                    UPDATE cart_items SET quantity = %s, updated_at = NOW()
                    WHERE user_id = %s AND product_id = %s
                    """,
                    (new_qty, user_id, pid),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO cart_items (user_id, product_id, quantity)
                    VALUES (%s, %s, %s)
                    """,
                    (user_id, pid, new_qty),
                )
    session["cart"] = {}


def fetch_cart_dict_for_user(user_id: int) -> dict:
    with get_cursor(dict_rows=True) as cur:
        cur.execute(
            "SELECT product_id, quantity FROM cart_items WHERE user_id = %s",
            (user_id,),
        )
        return {str(r["product_id"]): int(r["quantity"]) for r in cur.fetchall()}


def seed_demo_data():
    with get_cursor(commit=True, dict_rows=True) as cur:
        cur.execute("SELECT COUNT(*) AS c FROM users")
        if cur.fetchone()["c"] > 0:
            return
        admin_hash = generate_password_hash("admin123")
        user_hash = generate_password_hash("user123")
        cur.execute(
            """
            INSERT INTO users (name, email, password, role)
            VALUES (%s, %s, %s, %s)
            """,
            ("Admin User", "admin@buyvora.local", admin_hash, "admin"),
        )
        cur.execute(
            """
            INSERT INTO users (name, email, password, role)
            VALUES (%s, %s, %s, %s)
            """,
            ("Demo User", "user@buyvora.local", user_hash, "user"),
        )
        products = [
            (
                "Wireless Headphones",
                "Electronics",
                79.99,
                50,
                "Noise isolating, 30h battery.",
                "/static/images/products/headphones.jpg",
            ),
            (
                "Python Crash Course",
                "Books",
                39.99,
                120,
                "Hands-on intro to Python.",
                "/static/images/products/python-course.jpg",
            ),
            (
                "Stainless Kettle",
                "Home & Kitchen",
                29.50,
                40,
                "1.7L capacity.",
                "/static/images/products/kettle.webp",
            ),
            (
                "Running Shoes",
                "Fashion",
                89.00,
                35,
                "Lightweight daily trainer.",
                "/static/images/products/running-shoes.webp",
            ),
        ]
        for row in products:
            cur.execute(
                """
                INSERT INTO products (name, category, price, stock, description, image_url)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                row,
            )
        cur.execute("SELECT user_id FROM users WHERE email = %s", ("user@buyvora.local",))
        uid = cur.fetchone()["user_id"]
        cur.execute(
            "SELECT product_id, price FROM products ORDER BY product_id LIMIT 2"
        )
        rows = cur.fetchall()
        if len(rows) >= 2:
            total = float(rows[0]["price"]) * 2 + float(rows[1]["price"])
            cur.execute(
                """
                INSERT INTO orders (user_id, total_amount, status)
                VALUES (%s, %s, 'completed') RETURNING order_id
                """,
                (uid, total),
            )
            oid = cur.fetchone()["order_id"]
            cur.execute(
                """
                INSERT INTO order_items (order_id, product_id, quantity, price)
                VALUES (%s, %s, %s, %s), (%s, %s, %s, %s)
                """,
                (
                    oid,
                    rows[0]["product_id"],
                    2,
                    rows[0]["price"],
                    oid,
                    rows[1]["product_id"],
                    1,
                    rows[1]["price"],
                ),
            )
            cur.execute(
                "UPDATE products SET stock = stock - 2 WHERE product_id = %s",
                (rows[0]["product_id"],),
            )
            cur.execute(
                "UPDATE products SET stock = stock - 1 WHERE product_id = %s",
                (rows[1]["product_id"],),
            )
            cur.execute(
                """
                INSERT INTO reviews (user_id, product_id, rating, comment)
                VALUES (%s, %s, 5, %s), (%s, %s, 4, %s)
                """,
                (
                    uid,
                    rows[0]["product_id"],
                    "Great purchase!",
                    uid,
                    rows[1]["product_id"],
                    "Very useful.",
                ),
            )


def patch_demo_product_images():
    """Assign bundled images to the four seed products (updates existing DB rows by name)."""
    mapping = (
        ("Wireless Headphones", "/static/images/products/headphones.jpg"),
        ("Python Crash Course", "/static/images/products/python-course.jpg"),
        ("Stainless Kettle", "/static/images/products/kettle.webp"),
        ("Running Shoes", "/static/images/products/running-shoes.webp"),
    )
    with get_cursor(commit=True) as cur:
        for name, url in mapping:
            cur.execute(
                "UPDATE products SET image_url = %s WHERE name = %s",
                (url, name),
            )


def seed_web_products():
    """Insert WEB_PRODUCTS if missing (idempotent by product name)."""
    with get_cursor(commit=True, dict_rows=True) as cur:
        for row in WEB_PRODUCTS:
            cur.execute("SELECT 1 FROM products WHERE name = %s", (row[0],))
            if cur.fetchone():
                continue
            cur.execute(
                """
                INSERT INTO products (name, category, price, stock, description, image_url)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                row,
            )


def patch_web_product_image_urls():
    """Refresh image_url for WEB_PRODUCTS (fixes broken / moved Unsplash links)."""
    with get_cursor(commit=True) as cur:
        for row in WEB_PRODUCTS:
            name, _, _, _, _, url = row
            cur.execute(
                "UPDATE products SET image_url = %s WHERE name = %s",
                (url, name),
            )


_catalog_bootstrapped = False


@app.before_request
def ensure_session_cart():
    if "cart" not in session:
        session["cart"] = {}


@app.before_request
def _bootstrap_catalog_once():
    global _catalog_bootstrapped
    if _catalog_bootstrapped:
        return
    try:
        patch_demo_product_images()
        seed_web_products()
        patch_web_product_image_urls()
        _catalog_bootstrapped = True
    except Exception:
        pass


def fetch_products(search=None, category=None):
    sql = """
        SELECT p.*,
               COALESCE((
                   SELECT AVG(r.rating)::float FROM reviews r WHERE r.product_id = p.product_id
               ), 0) AS avg_rating,
               COALESCE((
                   SELECT COUNT(*)::int FROM reviews r WHERE r.product_id = p.product_id
               ), 0) AS review_count
        FROM products p
        WHERE 1=1
    """
    params = []
    if search:
        sql += " AND (p.name ILIKE %s OR p.description ILIKE %s)"
        q = f"%{search}%"
        params.extend([q, q])
    if category:
        sql += " AND p.category = %s"
        params.append(category)
    sql += " ORDER BY p.product_id DESC"
    with get_cursor(dict_rows=True) as cur:
        cur.execute(sql, tuple(params))
        return cur.fetchall()


@app.route("/")
def index():
    """Landing: sign-in focused. Logged-in users go straight to the shop."""
    if session.get("user_id"):
        return redirect(url_for("shop"))
    return render_template("home.html")


@app.route("/shop")
def shop():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "").strip() or None
    products = fetch_products(search=q or None, category=cat)
    return render_template(
        "index.html",
        products=products,
        q=q,
        category=cat,
        categories=CATEGORIES,
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        nxt = request.args.get("next") or request.form.get("next") or url_for("shop")
        with get_cursor(dict_rows=True) as cur:
            cur.execute(
                "SELECT user_id, name, email, password, role FROM users WHERE email = %s",
                (email,),
            )
            row = cur.fetchone()
        if not row or not check_password_hash(row["password"], password):
            flash("Invalid email or password.", "danger")
            return render_template("login.html")
        session["user_id"] = row["user_id"]
        session["name"] = row["name"]
        session["email"] = row["email"]
        session["role"] = row["role"]
        if row["role"] == "admin":
            session["cart"] = {}
            with get_cursor(commit=True) as cur:
                cur.execute("DELETE FROM cart_items WHERE user_id = %s", (row["user_id"],))
        else:
            merge_session_cart_into_db(row["user_id"])
        flash("Welcome back!", "success")
        return redirect(nxt)
    return render_template("login.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 6:
            flash("Fill all fields; password min 6 characters.", "warning")
            return render_template("signup.html")
        pw_hash = generate_password_hash(password)
        try:
            with get_cursor(commit=True, dict_rows=True) as cur:
                cur.execute(
                    """
                    INSERT INTO users (name, email, password, role)
                    VALUES (%s, %s, %s, 'user')
                    RETURNING user_id
                    """,
                    (name, email, pw_hash),
                )
                uid = cur.fetchone()["user_id"]
            session["user_id"] = uid
            session["name"] = name
            session["email"] = email
            session["role"] = "user"
            merge_session_cart_into_db(uid)
            flash("Account created.", "success")
            return redirect(url_for("shop"))
        except pg_errors.UniqueViolation:
            flash("Email already registered.", "danger")
    return render_template("signup.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out.", "info")
    return redirect(url_for("index"))


@app.route("/product/<int:product_id>")
def product_detail(product_id):
    with get_cursor(dict_rows=True) as cur:
        cur.execute(
            """
            SELECT p.*,
                   COALESCE((SELECT AVG(r.rating)::float FROM reviews r WHERE r.product_id = p.product_id), 0) AS avg_rating,
                   COALESCE((SELECT COUNT(*)::int FROM reviews r WHERE r.product_id = p.product_id), 0) AS review_count
            FROM products p WHERE p.product_id = %s
            """,
            (product_id,),
        )
        p = cur.fetchone()
        if not p:
            flash("Product not found.", "warning")
            return redirect(url_for("shop"))
        cur.execute(
            """
            SELECT r.*, u.name AS u_name
            FROM reviews r
            JOIN users u ON r.user_id = u.user_id
            WHERE r.product_id = %s
            ORDER BY r.created_at DESC
            """,
            (product_id,),
        )
        reviews = cur.fetchall()
    return render_template("product.html", product=p, reviews=reviews)


@app.route("/product/<int:product_id>/review", methods=["POST"])
@login_required
def add_review(product_id):
    rating = int(request.form.get("rating", 0))
    comment = request.form.get("comment", "").strip()
    if rating < 1 or rating > 5:
        flash("Invalid rating.", "warning")
        return redirect(url_for("product_detail", product_id=product_id))
    uid = session["user_id"]
    try:
        with get_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO reviews (user_id, product_id, rating, comment)
                VALUES (%s, %s, %s, %s)
                """,
                (uid, product_id, rating, comment),
            )
        flash("Review added.", "success")
    except Exception:
        flash("You already reviewed this product.", "warning")
    return redirect(url_for("product_detail", product_id=product_id))


@app.route("/cart/add", methods=["POST"])
def cart_add():
    if is_admin_user():
        flash("Admin accounts cannot purchase products.", "warning")
        return redirect(request.referrer or url_for("shop"))
    pid = str(request.form.get("product_id", ""))
    qty = int(request.form.get("quantity", 1))
    if qty < 1:
        qty = 1
    uid = session.get("user_id")
    with get_cursor(dict_rows=True) as cur:
        cur.execute("SELECT stock FROM products WHERE product_id = %s", (pid,))
        row = cur.fetchone()
        if not row:
            flash("Product not found.", "danger")
            return redirect(url_for("shop"))
        stock = row["stock"]
    if uid:
        with get_cursor(commit=True, dict_rows=True) as cur:
            cur.execute(
                "SELECT quantity FROM cart_items WHERE user_id = %s AND product_id = %s",
                (uid, int(pid)),
            )
            ex = cur.fetchone()
            current = int(ex["quantity"]) if ex else 0
            if current + qty > stock:
                flash("Not enough stock.", "warning")
                return redirect(request.referrer or url_for("shop"))
            new_q = current + qty
            if ex:
                cur.execute(
                    """
                    UPDATE cart_items SET quantity = %s, updated_at = NOW()
                    WHERE user_id = %s AND product_id = %s
                    """,
                    (new_q, uid, int(pid)),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO cart_items (user_id, product_id, quantity)
                    VALUES (%s, %s, %s)
                    """,
                    (uid, int(pid), new_q),
                )
    else:
        cart = session.get("cart", {})
        current = int(cart.get(pid, 0))
        if current + qty > stock:
            flash("Not enough stock.", "warning")
            return redirect(request.referrer or url_for("shop"))
        cart[pid] = current + qty
        session["cart"] = cart
    flash("Added to cart.", "success")
    return redirect(request.referrer or url_for("shop"))


@app.route("/cart/update", methods=["POST"])
def cart_update():
    if is_admin_user():
        flash("Admin accounts cannot use the cart.", "warning")
        return redirect(url_for("shop"))
    pid = str(request.form.get("product_id", ""))
    qty = int(request.form.get("quantity", 1))
    uid = session.get("user_id")
    if uid:
        with get_cursor(commit=True, dict_rows=True) as cur:
            if qty < 1:
                cur.execute(
                    "DELETE FROM cart_items WHERE user_id = %s AND product_id = %s",
                    (uid, int(pid)),
                )
            else:
                cur.execute("SELECT stock FROM products WHERE product_id = %s", (pid,))
                row = cur.fetchone()
                if not row:
                    flash("Invalid product.", "danger")
                    return redirect(url_for("cart"))
                if qty > row["stock"]:
                    flash("Not enough stock.", "warning")
                    return redirect(url_for("cart"))
                cur.execute(
                    """
                    UPDATE cart_items SET quantity = %s, updated_at = NOW()
                    WHERE user_id = %s AND product_id = %s
                    """,
                    (qty, uid, int(pid)),
                )
    else:
        cart = session.get("cart", {})
        if qty < 1:
            cart.pop(pid, None)
        else:
            with get_cursor(dict_rows=True) as cur:
                cur.execute("SELECT stock FROM products WHERE product_id = %s", (pid,))
                row = cur.fetchone()
                if not row:
                    flash("Invalid product.", "danger")
                    return redirect(url_for("cart"))
                if qty > row["stock"]:
                    flash("Not enough stock.", "warning")
                    return redirect(url_for("cart"))
            cart[pid] = qty
        session["cart"] = cart
    return redirect(url_for("cart"))


@app.route("/cart/remove", methods=["POST"])
def cart_remove():
    if is_admin_user():
        return redirect(url_for("shop"))
    pid = str(request.form.get("product_id", ""))
    uid = session.get("user_id")
    if uid:
        with get_cursor(commit=True) as cur:
            cur.execute(
                "DELETE FROM cart_items WHERE user_id = %s AND product_id = %s",
                (uid, int(pid)),
            )
    else:
        cart = session.get("cart", {})
        cart.pop(pid, None)
        session["cart"] = cart
    return redirect(url_for("cart"))


@app.route("/cart")
def cart():
    if is_admin_user():
        uid = session["user_id"]
        with get_cursor(commit=True) as cur:
            cur.execute("DELETE FROM cart_items WHERE user_id = %s", (uid,))
        session["cart"] = {}
        return render_template("cart.html", items=[], total=0.0, admin_no_cart=True)
    uid = session.get("user_id")
    cart_data = fetch_cart_dict_for_user(uid) if uid else session.get("cart", {})
    items = []
    total = 0.0
    with get_cursor(dict_rows=True) as cur:
        for pid, qty in cart_data.items():
            cur.execute(
                "SELECT product_id, name, price, stock, image_url FROM products WHERE product_id = %s",
                (pid,),
            )
            p = cur.fetchone()
            if not p:
                continue
            line = float(p["price"]) * int(qty)
            total += line
            items.append(
                {
                    "product": p,
                    "quantity": int(qty),
                    "line_total": line,
                }
            )
    return render_template("cart.html", items=items, total=total)


@app.route("/checkout", methods=["POST"])
@login_required
def checkout():
    if is_admin_user():
        flash("Admin accounts cannot place orders.", "warning")
        return redirect(url_for("shop"))
    uid = session["user_id"]
    cart_data = fetch_cart_dict_for_user(uid)
    if not cart_data:
        flash("Cart is empty.", "warning")
        return redirect(url_for("cart"))
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        lines = []
        total = 0.0
        for pid, qty in cart_data.items():
            cur.execute(
                "SELECT product_id, price, stock FROM products WHERE product_id = %s FOR UPDATE",
                (pid,),
            )
            p = cur.fetchone()
            if not p or int(qty) > p["stock"]:
                raise ValueError("stock")
            line_total = float(p["price"]) * int(qty)
            total += line_total
            lines.append((int(pid), int(qty), float(p["price"])))
        cur.execute(
            """
            INSERT INTO orders (user_id, total_amount, status)
            VALUES (%s, %s, 'completed') RETURNING order_id
            """,
            (uid, total),
        )
        oid = cur.fetchone()["order_id"]
        for pid, qty, price in lines:
            cur.execute(
                """
                INSERT INTO order_items (order_id, product_id, quantity, price)
                VALUES (%s, %s, %s, %s)
                """,
                (oid, pid, qty, price),
            )
            cur.execute(
                "UPDATE products SET stock = stock - %s WHERE product_id = %s",
                (qty, pid),
            )
        conn.commit()
        with get_cursor(dict_rows=True) as c2:
            c2.execute(
                "SELECT COUNT(*)::int AS n FROM orders WHERE user_id = %s",
                (uid,),
            )
            user_order_num = c2.fetchone()["n"]
        with get_cursor(commit=True) as c2:
            c2.execute("DELETE FROM cart_items WHERE user_id = %s", (uid,))
        session["cart"] = {}
        flash(f"Order #{user_order_num} placed successfully.", "success")
        return redirect(url_for("orders"))
    except ValueError:
        conn.rollback()
        flash("Invalid quantity or stock issue.", "danger")
        return redirect(url_for("cart"))
    except Exception as ex:
        conn.rollback()
        flash(f"Checkout failed: {ex}", "danger")
        return redirect(url_for("cart"))
    finally:
        cur.close()
        conn.close()


@app.route("/orders")
@login_required
def orders():
    uid = session["user_id"]
    with get_cursor(dict_rows=True) as cur:
        cur.execute(
            """
            SELECT order_id, total_amount, status, created_at,
                   ROW_NUMBER() OVER (ORDER BY created_at ASC)::int AS user_order_num
            FROM orders WHERE user_id = %s ORDER BY created_at DESC
            """,
            (uid,),
        )
        ords = cur.fetchall()
        for o in ords:
            cur.execute(
                """
                SELECT oi.quantity, oi.price, p.name, p.image_url, p.product_id
                FROM order_items oi
                JOIN products p ON oi.product_id = p.product_id
                WHERE oi.order_id = %s
                ORDER BY oi.id
                """,
                (o["order_id"],),
            )
            o["items"] = cur.fetchall()
    return render_template("orders.html", orders=ords)


@app.route("/admin")
@admin_required
def admin():
    with get_cursor(dict_rows=True) as cur:
        cur.execute("SELECT COUNT(*) AS c FROM users")
        users = cur.fetchone()["c"]
        cur.execute("SELECT COUNT(*) AS c FROM products")
        products = cur.fetchone()["c"]
        cur.execute("SELECT COUNT(*) AS c FROM orders")
        orders_c = cur.fetchone()["c"]
        cur.execute("SELECT COUNT(*) AS c FROM cart_items")
        cart_lines_count = cur.fetchone()["c"]
        cur.execute("SELECT COUNT(DISTINCT user_id) AS c FROM cart_items")
        users_with_cart = cur.fetchone()["c"]
        cur.execute(
            """
            SELECT u.user_id, u.name, u.email,
                   COUNT(ci.id)::int AS line_count,
                   COALESCE(SUM(ci.quantity * p.price), 0)::float AS cart_value
            FROM cart_items ci
            JOIN users u ON u.user_id = ci.user_id
            JOIN products p ON p.product_id = ci.product_id
            GROUP BY u.user_id, u.name, u.email
            ORDER BY cart_value DESC NULLS LAST
            """
        )
        cart_summary = cur.fetchall()
        cur.execute(
            """
            SELECT u.name AS user_name, u.email AS user_email,
                   p.name AS product_name, ci.quantity,
                   (ci.quantity * p.price)::float AS line_total
            FROM cart_items ci
            JOIN users u ON u.user_id = ci.user_id
            JOIN products p ON p.product_id = ci.product_id
            ORDER BY u.email, p.name
            """
        )
        cart_lines = cur.fetchall()
        cur.execute(
            """
            SELECT o.order_id, o.user_id, o.total_amount, o.status, o.created_at,
                   u.name AS customer_name, u.email AS customer_email
            FROM orders o
            JOIN users u ON o.user_id = u.user_id
            ORDER BY o.created_at DESC
            """
        )
        all_orders = cur.fetchall()
        for o in all_orders:
            cur.execute(
                """
                SELECT oi.quantity, oi.price, p.name, p.image_url, p.product_id
                FROM order_items oi
                JOIN products p ON p.product_id = oi.product_id
                WHERE oi.order_id = %s
                ORDER BY oi.id
                """,
                (o["order_id"],),
            )
            o["items"] = cur.fetchall()
        cur.execute("SELECT product_id, name, category, price, stock, image_url FROM products ORDER BY product_id DESC")
        plist = cur.fetchall()
    return render_template(
        "admin.html",
        users=users,
        products=products,
        orders_c=orders_c,
        cart_lines_count=cart_lines_count,
        users_with_cart=users_with_cart,
        cart_summary=cart_summary,
        cart_lines=cart_lines,
        all_orders=all_orders,
        plist=plist,
    )


@app.route("/add_product", methods=["GET", "POST"])
@admin_required
def add_product():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "").strip()
        try:
            price = float(request.form.get("price", 0))
            stock = int(request.form.get("stock", 0))
        except ValueError:
            flash("Invalid price or stock.", "danger")
            return render_template("add_product.html", categories=CATEGORIES)
        description = request.form.get("description", "").strip()
        image_url = "/static/images/placeholder.svg"
        f = request.files.get("image")
        if f and f.filename:
            safe_name = secure_filename(f.filename)
            if safe_name and allowed_file(safe_name):
                ext = safe_name.rsplit(".", 1)[1].lower()
                fname = f"{uuid.uuid4().hex}.{ext}"
                os.makedirs(UPLOAD_FOLDER, exist_ok=True)
                path = os.path.join(UPLOAD_FOLDER, fname)
                f.save(path)
                image_url = url_for("static", filename=f"images/{fname}")
        with get_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO products (name, category, price, stock, description, image_url)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (name, category, price, stock, description, image_url),
            )
        flash("Product added.", "success")
        return redirect(url_for("admin"))
    return render_template("add_product.html", categories=CATEGORIES)


@app.route("/admin/edit_product/<int:product_id>", methods=["GET", "POST"])
@admin_required
def edit_product(product_id):
    with get_cursor(dict_rows=True) as cur:
        cur.execute(
            """
            SELECT product_id, name, category, price, stock, description, image_url
            FROM products WHERE product_id = %s
            """,
            (product_id,),
        )
        product = cur.fetchone()
    if not product:
        flash("Product not found.", "danger")
        return redirect(url_for("admin"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        category = request.form.get("category", "").strip()
        try:
            price = float(request.form.get("price", 0))
            stock = int(request.form.get("stock", 0))
        except ValueError:
            flash("Invalid price or stock.", "danger")
            return render_template("edit_product.html", categories=CATEGORIES, product=product)
        description = request.form.get("description", "").strip()
        image_url = product["image_url"]
        f = request.files.get("image")
        if f and f.filename:
            safe_name = secure_filename(f.filename)
            if safe_name and allowed_file(safe_name):
                ext = safe_name.rsplit(".", 1)[1].lower()
                fname = f"{uuid.uuid4().hex}.{ext}"
                os.makedirs(UPLOAD_FOLDER, exist_ok=True)
                path = os.path.join(UPLOAD_FOLDER, fname)
                f.save(path)
                image_url = url_for("static", filename=f"images/{fname}")
            elif safe_name:
                flash("Image must be jpg, png, or webp.", "warning")
                return render_template("edit_product.html", categories=CATEGORIES, product=product)
        with get_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE products
                SET name = %s, category = %s, price = %s, stock = %s, description = %s, image_url = %s
                WHERE product_id = %s
                """,
                (name, category, price, stock, description, image_url, product_id),
            )
        flash("Product updated.", "success")
        return redirect(url_for("admin"))
    return render_template("edit_product.html", categories=CATEGORIES, product=product)


@app.route("/admin/delete_product/<int:product_id>", methods=["POST"])
@admin_required
def delete_product(product_id):
    try:
        with get_cursor(commit=True) as cur:
            cur.execute("DELETE FROM products WHERE product_id = %s", (product_id,))
        flash("Product deleted.", "info")
    except pg_errors.ForeignKeyViolation:
        flash("Cannot delete: product is referenced by past orders.", "danger")
    return redirect(url_for("admin"))


@app.route("/admin/csv_upload", methods=["POST"])
@admin_required
def csv_upload():
    f = request.files.get("file")
    if not f or not f.filename:
        flash("No file.", "warning")
        return redirect(url_for("admin"))
    try:
        stream = io.StringIO(f.stream.read().decode("utf-8"))
        df = pd.read_csv(stream)
        df.columns = [str(c).strip().lower() for c in df.columns]
        required = {"name", "category", "price", "stock"}
        if not required.issubset(set(df.columns)):
            flash("CSV must have columns: name, category, price, stock (optional: description).", "danger")
            return redirect(url_for("admin"))
        count = 0
        with get_cursor(commit=True) as cur:
            for _, row in df.iterrows():
                if "description" in df.columns:
                    d = row["description"]
                    desc = "" if pd.isna(d) else str(d)
                else:
                    desc = ""
                cur.execute(
                    """
                    INSERT INTO products (name, category, price, stock, description, image_url)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        str(row["name"]),
                        str(row["category"]),
                        float(row["price"]),
                        int(row["stock"]),
                        desc,
                        "/static/images/placeholder.svg",
                    ),
                )
                count += 1
        flash(f"Imported {count} products.", "success")
    except Exception as e:
        flash(f"CSV error: {e}", "danger")
    return redirect(url_for("admin"))


@app.route("/dashboard")
@admin_required
def dashboard():
    with get_cursor(dict_rows=True) as cur:
        cur.execute(
            """
            SELECT p.product_id, p.name, COALESCE(SUM(oi.quantity), 0)::int AS units
            FROM products p
            LEFT JOIN order_items oi ON p.product_id = oi.product_id
            GROUP BY p.product_id, p.name
            ORDER BY units DESC NULLS LAST
            LIMIT 10
            """
        )
        top_selling = cur.fetchall()
        cur.execute(
            """
            SELECT p.product_id, p.name, COUNT(r.review_id)::int AS cnt
            FROM products p
            JOIN reviews r ON p.product_id = r.product_id
            GROUP BY p.product_id, p.name
            ORDER BY cnt DESC
            LIMIT 10
            """
        )
        most_reviewed = cur.fetchall()
        cur.execute(
            """
            SELECT p.product_id, p.name, ROUND(AVG(r.rating)::numeric, 2)::float AS avg_r
            FROM products p
            JOIN reviews r ON p.product_id = r.product_id
            GROUP BY p.product_id, p.name
            HAVING COUNT(*) >= 1
            ORDER BY avg_r DESC
            LIMIT 10
            """
        )
        best_rated = cur.fetchall()
        cur.execute(
            """
            SELECT p.product_id, p.name, COALESCE(SUM(oi.quantity * oi.price), 0)::float AS revenue
            FROM products p
            LEFT JOIN order_items oi ON p.product_id = oi.product_id
            GROUP BY p.product_id, p.name
            ORDER BY revenue DESC NULLS LAST
            LIMIT 10
            """
        )
        revenue = cur.fetchall()

    def pack(rows, name_key, val_key):
        return {
            "labels": [str(r[name_key])[:28] for r in rows],
            "values": [float(r[val_key] or 0) for r in rows],
        }

    return render_template(
        "dashboard.html",
        chart_top=pack(top_selling, "name", "units"),
        chart_mr=pack(most_reviewed, "name", "cnt"),
        chart_br=pack(best_rated, "name", "avg_r"),
        chart_rev=pack(revenue, "name", "revenue"),
    )


@app.route("/user_dashboard")
@login_required
def user_dashboard():
    uid = session["user_id"]
    with get_cursor(dict_rows=True) as cur:
        cur.execute(
            "SELECT COALESCE(SUM(total_amount), 0)::float AS s FROM orders WHERE user_id = %s",
            (uid,),
        )
        total_spent = cur.fetchone()["s"]
        cur.execute(
            """
            SELECT p.category, COUNT(*)::int AS cnt
            FROM order_items oi
            JOIN products p ON oi.product_id = p.product_id
            JOIN orders o ON oi.order_id = o.order_id
            WHERE o.user_id = %s
            GROUP BY p.category
            ORDER BY cnt DESC
            """,
            (uid,),
        )
        fav_cats = cur.fetchall()
        cur.execute(
            """
            SELECT p.product_id, p.name, r.rating, r.comment
            FROM reviews r
            JOIN products p ON r.product_id = p.product_id
            WHERE r.user_id = %s
            ORDER BY r.created_at DESC
            """,
            (uid,),
        )
        my_reviews = cur.fetchall()
        cur.execute(
            """
            WITH user_cats AS (
              SELECT DISTINCT p.category
              FROM order_items oi
              JOIN orders o ON oi.order_id = o.order_id
              JOIN products p ON oi.product_id = p.product_id
              WHERE o.user_id = %s
            ),
            bought AS (
              SELECT DISTINCT oi.product_id
              FROM order_items oi
              JOIN orders o ON oi.order_id = o.order_id
              WHERE o.user_id = %s
            ),
            sales AS (
              SELECT p.product_id, SUM(oi.quantity) AS qty
              FROM order_items oi
              JOIN products p ON oi.product_id = p.product_id
              GROUP BY p.product_id
            )
            SELECT p.product_id, p.name, p.price, p.image_url, p.category
            FROM products p
            JOIN user_cats uc ON p.category = uc.category
            LEFT JOIN sales s ON s.product_id = p.product_id
            WHERE p.product_id NOT IN (SELECT product_id FROM bought)
            ORDER BY COALESCE(s.qty, 0) DESC
            LIMIT 8
            """,
            (uid, uid),
        )
        recommended = cur.fetchall()
        if not recommended:
            cur.execute(
                """
                SELECT p.product_id, p.name, p.price, p.image_url, p.category
                FROM products p
                LEFT JOIN (
                    SELECT product_id, SUM(quantity) AS qty FROM order_items GROUP BY product_id
                ) x ON p.product_id = x.product_id
                ORDER BY COALESCE(x.qty, 0) DESC
                LIMIT 8
                """
            )
            recommended = cur.fetchall()
    return render_template(
        "user_dashboard.html",
        total_spent=total_spent,
        fav_cats=fav_cats,
        my_reviews=my_reviews,
        recommended=recommended,
    )


def run_schema():
    path = os.path.join(os.path.dirname(__file__), "schema.sql")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        sql = f.read()
    conn = get_conn()
    conn.autocommit = True
    cur = conn.cursor()
    for stmt in sql.split(";"):
        s = stmt.strip()
        if not s or s.startswith("--"):
            continue
        cur.execute(s)
    cur.close()
    conn.close()


if __name__ == "__main__":
    run_schema()
    seed_demo_data()
    patch_demo_product_images()
    seed_web_products()
    patch_web_product_image_urls()
    app.run(debug=True, host="127.0.0.1", port=5000)
