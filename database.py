from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

db = SQLAlchemy()


def init_db(app):
    with app.app_context():
        db.create_all()


# ── User ──────────────────────────────────────────────────────────────────────
class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id            = db.Column(db.Integer, primary_key=True)
    username      = db.Column(db.String(80),  unique=True, nullable=False, index=True)
    email         = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(512), nullable=False)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    is_active     = db.Column(db.Boolean, default=True)

    documents  = db.relationship('Document', backref='owner', lazy=True, cascade='all, delete-orphan')
    query_logs = db.relationship('QueryLog', backref='owner', lazy=True, cascade='all, delete-orphan')
    settings   = db.relationship('Settings', backref='owner', uselist=False, lazy=True, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password, method='pbkdf2:sha256')

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'


# ── Document ──────────────────────────────────────────────────────────────────
class Document(db.Model):
    __tablename__ = 'documents'

    id              = db.Column(db.Integer, primary_key=True)
    user_id         = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    filename        = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    file_path       = db.Column(db.String(500), nullable=False)
    chunk_count     = db.Column(db.Integer, default=0)
    file_size       = db.Column(db.Integer, default=0)
    uploaded_at     = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def file_size_display(self):
        size = self.file_size
        if size < 1024:
            return f"{size} B"
        elif size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        else:
            return f"{size / (1024 * 1024):.1f} MB"

    def __repr__(self):
        return f'<Document {self.filename}>'


# ── QueryLog ──────────────────────────────────────────────────────────────────
class QueryLog(db.Model):
    __tablename__ = 'query_logs'

    id             = db.Column(db.Integer, primary_key=True)
    user_id        = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    query_text     = db.Column(db.Text, nullable=False)
    response_text  = db.Column(db.Text)
    audio_filename = db.Column(db.String(255))
    sources        = db.Column(db.Text)
    created_at     = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    tokens_used    = db.Column(db.Integer, default=0)  # For future usage tracking

    def sources_list(self):
        if self.sources:
            return [s.strip() for s in self.sources.split(',') if s.strip()]
        return []

    def __repr__(self):
        return f'<QueryLog {self.query_text[:30]}...>'


# ── Settings (one per user) ───────────────────────────────────────────────────
class Settings(db.Model):
    __tablename__ = 'settings'

    id              = db.Column(db.Integer, primary_key=True)
    user_id         = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True, index=True)
    qdrant_url      = db.Column(db.String(500), default='')
    qdrant_api_key  = db.Column(db.String(500), default='')
    nvidia_api_key  = db.Column(db.String(500), default='')
    hf_token        = db.Column(db.String(500), default='')
    selected_voice  = db.Column(db.String(50), default='default')  # For future TTS voice selection
    updated_at      = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, index=True)

    def __repr__(self):
        return f'<Settings for user {self.user_id}>'
