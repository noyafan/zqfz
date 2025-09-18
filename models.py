from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class Content(db.Model):
    __tablename__ = "content"
    key = db.Column(db.String(64), primary_key=True)
    value = db.Column(db.Text, nullable=True)

class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(32), nullable=False)  # "instrument" or "reagent"
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)
    image_filename = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
