from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
from flask_sqlalchemy import SQLAlchemy
import os

from config import Config
from models import db, Content, Product

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

def create_app():
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(app.instance_path, "company.db")
    app.config["UPLOAD_FOLDER"] = os.path.join(app.instance_path, "uploads")
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    db.init_app(app)

    with app.app_context():
        db.create_all()
        seed_defaults()

    register_routes(app)

    # 打印已注册路由，方便调试
    print("Registered routes:")
    for rule in app.url_map.iter_rules():
        print(rule)

    return app

def seed_defaults():
    # Initialize default content keys if not present
    defaults = {
        "site_title": "中乔方舟",
        "home_hero_title": "让生物技术更快走向应用",
        "home_hero_subtitle": "我们专注于仪器与试剂的研发与转化",
        "about_text": "中乔方舟 致力于将前沿生命科学技术转化为可触达的产品与服务。",
        "contact_text": "邮箱：hello@bionova.example  电话：(+1) 555-0100  地址：Cambridge, MA",
    }
    for k, v in defaults.items():
        item = Content.query.get(k)
        if item:
            item.value = v
        else:
            db.session.add(Content(key=k, value=v))
    # Initialize carousel slots
    for i in range(1, 6):
        key = f"carousel_{i}"
        if not Content.query.get(key):
            db.session.add(Content(key=key, value=""))
    db.session.commit()

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def is_admin():
    return session.get("is_admin") is True

def login_locked():
    locked_until = session.get("locked_until")
    if locked_until:
        dt = datetime.fromisoformat(locked_until)
        if datetime.utcnow() < dt:
            return (True, (dt - datetime.utcnow()))
        else:
            session.pop("locked_until", None)
            session["login_attempts"] = 0
            return (False, None)
    return (False, None)

def register_routes(app: Flask):
    @app.context_processor
    def inject_globals():
        title = Content.query.get("site_title").value if Content.query.get("site_title") else "Company"
        return dict(site_title=title, admin=is_admin())

    # ---------- Front pages ----------
    @app.route("/")
    def index():
        hero_title = Content.query.get("home_hero_title").value if Content.query.get("home_hero_title") else ""
        hero_sub = Content.query.get("home_hero_subtitle").value if Content.query.get("home_hero_subtitle") else ""
        carousel = [Content.query.get(f"carousel_{i}").value if Content.query.get(f"carousel_{i}") else "" for i in range(1,6)]
        return render_template("index.html", hero_title=hero_title, hero_sub=hero_sub, carousel=carousel)

    @app.route("/test")
    def test():
        return "Hello Flask!"

    @app.route("/products")
    def products():
        instruments = Product.query.filter_by(category="instrument").order_by(Product.created_at.desc()).all()
        reagents = Product.query.filter_by(category="reagent").order_by(Product.created_at.desc()).all()
        return render_template("products.html", instruments=instruments, reagents=reagents)

    @app.route("/about")
    def about():
        about_text = Content.query.get("about_text").value if Content.query.get("about_text") else ""
        return render_template("about.html", about_text=about_text)

    @app.route("/contact")
    def contact():
        contact_text = Content.query.get("contact_text").value if Content.query.get("contact_text") else ""
        return render_template("contact.html", contact_text=contact_text)

    # ---------- Auth ----------
    @app.route("/login", methods=["GET", "POST"])
    def login():
        locked, remaining = login_locked()
        if request.method == "POST":
            if locked:
                mins = int(remaining.total_seconds() // 60) + 1
                flash(f"尝试次数过多，请 {mins} 分钟后再试。", "danger")
                return redirect(url_for("login"))

            password = request.form.get("password", "")
            if password == app.config["ADMIN_PASSWORD"]:
                session["is_admin"] = True
                session["login_attempts"] = 0
                session.pop("locked_until", None)
                flash("登录成功。", "success")
                return redirect(url_for("admin_dashboard"))
            else:
                attempts = session.get("login_attempts", 0) + 1
                session["login_attempts"] = attempts
                remaining = app.config["MAX_LOGIN_ATTEMPTS"] - attempts
                if attempts >= app.config["MAX_LOGIN_ATTEMPTS"]:
                    lock_minutes = app.config["LOGIN_LOCK_MINUTES"]
                    locked_until = datetime.utcnow() + timedelta(minutes=lock_minutes)
                    session["locked_until"] = locked_until.isoformat()
                    flash(f"密码错误次数过多，已锁定 {lock_minutes} 分钟。", "danger")
                else:
                    flash(f"密码错误，还可以尝试 {remaining} 次。", "warning")
                return redirect(url_for("login"))
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        flash("已退出登录。", "info")
        return redirect(url_for("index"))

    # ---------- Admin ----------
    def admin_required():
        if not is_admin():
            flash("请先登录管理员账号。", "danger")
            return False
        return True

    @app.route("/admin")
    def admin_dashboard():
        if not admin_required():
            return redirect(url_for("login"))
        return render_template("admin_dashboard.html")

    # Edit site basic texts
    @app.route("/admin/edit/home", methods=["GET", "POST"])
    def admin_edit_home():
        if not admin_required():
            return redirect(url_for("login"))
        if request.method == "POST":
            Content.query.get("home_hero_title").value = request.form.get("home_hero_title", "")
            Content.query.get("home_hero_subtitle").value = request.form.get("home_hero_subtitle", "")
            # handle carousel uploads / clear
            for i in range(1, 6):
                file = request.files.get(f"carousel_{i}")
                clear = request.form.get(f"clear_{i}")
                item = Content.query.get(f"carousel_{i}")
                if clear:
                    item.value = ""
                elif file and allowed_file(file.filename):
                    filename = secure_filename(file.filename)
                    save_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
                    file.save(save_path)
                    item.value = f"uploads/{filename}"
            db.session.commit()
            flash("首页内容已保存。", "success")
            return redirect(url_for("admin_edit_home"))
        hero_title = Content.query.get("home_hero_title").value
        hero_sub = Content.query.get("home_hero_subtitle").value
        carousel = [Content.query.get(f"carousel_{i}").value for i in range(1,6)]
        return render_template("admin_edit_home.html", hero_title=hero_title, hero_sub=hero_sub, carousel=carousel)

    @app.route("/admin/edit/about", methods=["GET", "POST"])
    def admin_edit_about():
        if not admin_required():
            return redirect(url_for("login"))
        if request.method == "POST":
            Content.query.get("about_text").value = request.form.get("about_text", "")
            db.session.commit()
            flash("公司介绍已保存。", "success")
            return redirect(url_for("admin_edit_about"))
        about_text = Content.query.get("about_text").value
        return render_template("admin_edit_about.html", about_text=about_text)

    @app.route("/admin/edit/contact", methods=["GET", "POST"])
    def admin_edit_contact():
        if not admin_required():
            return redirect(url_for("login"))
        if request.method == "POST":
            Content.query.get("contact_text").value = request.form.get("contact_text", "")
            db.session.commit()
            flash("联系信息已保存。", "success")
            return redirect(url_for("admin_edit_contact"))
        contact_text = Content.query.get("contact_text").value
        return render_template("admin_edit_contact.html", contact_text=contact_text)

    # Manage products
    @app.route("/admin/products", methods=["GET", "POST"])
    def admin_products():
        if not admin_required():
            return redirect(url_for("login"))
        if request.method == "POST":
            category = request.form.get("category", "instrument")
            title = request.form.get("title", "").strip()
            description = request.form.get("description", "").strip()
            image = request.files.get("image")
            filename = None
            if image and allowed_file(image.filename):
                filename = secure_filename(image.filename)
                image.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
            if title:
                p = Product(category=category, title=title, description=description, image_filename=(f"uploads/{filename}" if filename else None))
                db.session.add(p)
                db.session.commit()
                flash("产品已添加。", "success")
            return redirect(url_for("admin_products"))
        instruments = Product.query.filter_by(category="instrument").order_by(Product.created_at.desc()).all()
        reagents = Product.query.filter_by(category="reagent").order_by(Product.created_at.desc()).all()
        return render_template("admin_products.html", instruments=instruments, reagents=reagents)

    @app.route("/admin/products/delete/<int:pid>", methods=["POST"])
    def admin_delete_product(pid):
        if not admin_required():
            return redirect(url_for("login"))
        p = Product.query.get_or_404(pid)
        db.session.delete(p)
        db.session.commit()
        flash("已删除产品。", "info")
        return redirect(url_for("admin_products"))

# ------------------ 启动 Flask ------------------
app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True)
