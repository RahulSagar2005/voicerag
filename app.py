import os
import uuid
import asyncio
import tempfile
import logging
from datetime import datetime, timedelta
from functools import wraps
from flask import (Flask, render_template, request, jsonify, send_file,
                   redirect, url_for, flash, session, make_response)
from flask_login import (LoginManager, login_user, logout_user,
                         login_required, current_user)
from werkzeug.utils import secure_filename
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_talisman import Talisman

from database import db, init_db, User, Document, QueryLog, Settings
from rag_engine import RAGEngine

# ── Logging Configuration ─────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ── App setup ─────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', os.urandom(32))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///voice_rag.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max upload
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)  # FIX 1: was datetime.timedelta

# ── Security & Rate Limiting ──────────────────────────────────────────────────
# CORS for API endpoints
CORS(app, resources={r"/api/*": {"origins": "*"}})

# Rate limiting
limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=["100 per hour", "10 per minute"],
    storage_uri="memory://"
)

# Security headers (disabled for local dev, enable in production)
# tlm = Talisman(app, force_https=False, content_security_policy={
#     'default-src': "'self'",
#     'script-src': ["'self'", "'unsafe-inline'"],
#     'style-src': ["'self'", "'unsafe-inline'", "https://fonts.googleapis.com"],
#     'font-src': ["'self'", "https://fonts.gstatic.com"],
# })

ALLOWED_EXTENSIONS = {'pdf'}
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

db.init_app(app)
with app.app_context():
    init_db(app)

# ── Flask-Login ───────────────────────────────────────────────────────────────
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please log in to access VoiceRAG.'
login_manager.login_message_category = 'info'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

rag_engine = RAGEngine()


# ── Helpers ───────────────────────────────────────────────────────────────────
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_user_settings():
    """Get or create Settings row for the current user."""
    s = Settings.query.filter_by(user_id=current_user.id).first()
    if not s:
        s = Settings(user_id=current_user.id)
        db.session.add(s)
        db.session.commit()
    return s


def validate_api_key_format(key: str, prefix: str = None) -> bool:
    """Validate API key format."""
    if not key or len(key) < 10:
        return False
    if prefix and not key.startswith(prefix):
        return False
    return True


# ── Error Handlers ────────────────────────────────────────────────────────────
@app.errorhandler(404)
def not_found_error(error):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Resource not found'}), 404
    return render_template('404.html'), 404


@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Internal server error'}), 500
    return render_template('500.html'), 500


@app.errorhandler(429)
def ratelimit_handler(e):
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Rate limit exceeded. Please try again later.'}), 429
    flash('Too many requests. Please slow down.', 'error')
    return redirect(request.referrer or url_for('index'))


# ── Auth routes ───────────────────────────────────────────────────────────────
@app.route('/register', methods=['GET', 'POST'])
@limiter.limit("5 per minute")
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email    = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm  = request.form.get('confirm_password', '')

        # Validation
        if not username or not email or not password:
            flash('All fields are required.', 'error')
            return render_template('register.html')
        if len(username) < 3:
            flash('Username must be at least 3 characters.', 'error')
            return render_template('register.html')
        if len(username) > 80:
            flash('Username must be less than 80 characters.', 'error')
            return render_template('register.html')
        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'error')
            return render_template('register.html')
        if len(password) > 128:
            flash('Password must be less than 128 characters.', 'error')
            return render_template('register.html')
        if password != confirm:
            flash('Passwords do not match.', 'error')
            return render_template('register.html')
        if User.query.filter_by(username=username).first():
            flash('Username already taken.', 'error')
            return render_template('register.html')
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'error')
            return render_template('register.html')

        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        # Auto-create settings row
        db.session.add(Settings(user_id=user.id))
        db.session.commit()

        login_user(user)
        logger.info(f"New user registered: {username}")
        flash(f'Welcome, {username}! Your account is ready.', 'success')
        return redirect(url_for('index'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
@limiter.limit("10 per minute")
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip()
        password   = request.form.get('password', '')
        remember   = bool(request.form.get('remember'))

        if not identifier or not password:
            flash('Please enter both username/email and password.', 'error')
            return render_template('login.html')

        # Allow login by username OR email
        user = (User.query.filter_by(username=identifier).first() or
                User.query.filter_by(email=identifier.lower()).first())

        if user and user.check_password(password):
            login_user(user, remember=remember)
            logger.info(f"User logged in: {user.username}")
            next_page = request.args.get('next')
            flash(f'Welcome back, {user.username}!', 'success')
            return redirect(next_page or url_for('index'))
        else:
            flash('Invalid username/email or password.', 'error')
            logger.warning(f"Failed login attempt for: {identifier}")

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    username = current_user.username  # FIX 2: capture username BEFORE logout_user()
    logout_user()
    logger.info(f"User logged out: {username}")
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))


# ── Dashboard ─────────────────────────────────────────────────────────────────
@app.route('/')
@login_required
def index():
    docs           = Document.query.filter_by(user_id=current_user.id)\
                              .order_by(Document.uploaded_at.desc()).all()
    settings       = get_user_settings()
    recent_queries = QueryLog.query.filter_by(user_id=current_user.id)\
                             .order_by(QueryLog.created_at.desc()).limit(5).all()
    has_api_config = bool(settings.qdrant_url and
                          settings.qdrant_api_key and
                          settings.nvidia_api_key)
    return render_template('index.html',
                           documents=docs,
                           settings=settings,
                           recent_queries=recent_queries,
                           has_api_config=has_api_config)


# ── Settings ──────────────────────────────────────────────────────────────────
@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings_page():
    settings = get_user_settings()

    if request.method == 'POST':
        qdrant_url = request.form.get('qdrant_url', '').strip()
        qdrant_api_key = request.form.get('qdrant_api_key', '').strip()
        nvidia_api_key = request.form.get('nvidia_api_key', '').strip()
        hf_token = request.form.get('hf_token', '').strip()

        # Validate URL format
        if qdrant_url and not qdrant_url.startswith(('http://', 'https://')):
            flash('Qdrant URL must start with http:// or https://', 'error')
            return render_template('settings.html', settings=settings)

        # Validate API key formats
        if nvidia_api_key and not nvidia_api_key.startswith('nvapi-'):
            flash('NVIDIA API key should start with "nvapi-"', 'warning')

        settings.qdrant_url = qdrant_url
        settings.qdrant_api_key = qdrant_api_key
        settings.nvidia_api_key = nvidia_api_key
        settings.hf_token = hf_token
        settings.updated_at = datetime.utcnow()
        db.session.commit()

        logger.info(f"Settings updated for user {current_user.username}")
        flash('Settings saved successfully!', 'success')
        return redirect(url_for('settings_page'))

    return render_template('settings.html', settings=settings)


# ── Upload ────────────────────────────────────────────────────────────────────
@app.route('/upload', methods=['POST'])
@login_required
@limiter.limit("10 per minute")
def upload_document():
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['file']
    if not file or file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    if not allowed_file(file.filename):
        return jsonify({'error': 'Only PDF files are allowed'}), 400

    settings = get_user_settings()
    if not settings.qdrant_url:
        return jsonify({'error': 'Please configure Qdrant settings first'}), 400

    filename    = secure_filename(file.filename)
    unique_name = f"{uuid.uuid4()}_{filename}"
    file_path   = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)

    try:
        file.save(file_path)

        # Validate file after save
        if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
            return jsonify({'error': 'File upload failed'}), 500

        result = rag_engine.process_pdf(
            file_path=file_path,
            original_name=filename,
            qdrant_url=settings.qdrant_url,
            qdrant_api_key=settings.qdrant_api_key
        )

        if result['status'] == 'success':
            doc = Document(
                user_id=current_user.id,
                filename=filename,
                stored_filename=unique_name,
                file_path=file_path,
                chunk_count=result['chunk_count'],
                file_size=os.path.getsize(file_path)
            )
            db.session.add(doc)
            db.session.commit()
            logger.info(f"Document uploaded: {filename} by {current_user.username}")
            return jsonify({
                'status': 'success',
                'message': f'Processed {result["chunk_count"]} chunks from {filename}',
                'doc_id': doc.id
            })
        else:
            if os.path.exists(file_path):
                os.remove(file_path)
            logger.error(f"Processing failed: {result.get('error')}")
            return jsonify({'error': result.get('error', 'Processing failed')}), 500

    except Exception as e:
        if os.path.exists(file_path):
            os.remove(file_path)
        logger.error(f"Upload error: {str(e)}")
        return jsonify({'error': str(e)}), 500


# ── Query ─────────────────────────────────────────────────────────────────────
@app.route('/query', methods=['POST'])
@login_required
@limiter.limit("30 per minute")
def query():
    data = request.get_json()
    if not data or 'query' not in data:
        return jsonify({'error': 'No query provided'}), 400

    query_text = data['query'].strip()
    if not query_text:
        return jsonify({'error': 'Query cannot be empty'}), 400

    if len(query_text) > 2000:
        return jsonify({'error': 'Query is too long. Please keep it under 2000 characters.'}), 400

    settings = get_user_settings()
    if not settings.nvidia_api_key:
        return jsonify({'error': 'Please configure your NVIDIA API key in Settings'}), 400

    has_documents = Document.query.filter_by(user_id=current_user.id).count() > 0

    try:
        result = asyncio.run(rag_engine.process_query(
            query=query_text,
            qdrant_url=settings.qdrant_url if has_documents else '',  # FIX 3: was split across two lines
            qdrant_api_key=settings.qdrant_api_key if has_documents else '',
            nvidia_api_key=settings.nvidia_api_key,
            hf_token=settings.hf_token or '',
            has_documents=has_documents
        ))

        if result['status'] == 'success':
            audio_filename = os.path.basename(result.get('audio_path', ''))
            log = QueryLog(
                user_id=current_user.id,
                query_text=query_text,
                response_text=result['text_response'],
                audio_filename=audio_filename,
                sources=','.join(result.get('sources', []))
            )
            db.session.add(log)
            db.session.commit()

            logger.info(f"Query processed: {query_text[:50]}... by {current_user.username}")
            return jsonify({
                'status': 'success',
                'text_response': result['text_response'],
                'audio_url': f"/audio/{audio_filename}",
                'audio_format': result.get('audio_format', 'wav'),
                'sources': result['sources'],
                'log_id': log.id
            })
        else:
            logger.error(f"Query failed: {result.get('error')}")
            return jsonify({'error': result.get('error', 'Query failed')}), 500

    except Exception as e:
        logger.error(f"Query error: {str(e)}")
        return jsonify({'error': str(e)}), 500


# ── Audio ─────────────────────────────────────────────────────────────────────
@app.route('/audio/<filename>')
@login_required
def serve_audio(filename):
    filename   = os.path.basename(filename)
    audio_path = os.path.join(tempfile.gettempdir(), filename)
    if not os.path.exists(audio_path):
        return jsonify({'error': 'Audio file not found'}), 404
    mime_map = {'wav': 'audio/wav', 'mp3': 'audio/mpeg', 'flac': 'audio/flac'}
    ext  = filename.rsplit('.', 1)[-1].lower() if '.' in filename else 'wav'
    mime = mime_map.get(ext, 'audio/wav')
    response = make_response(send_file(audio_path, mimetype=mime))
    response.headers['Cache-Control'] = 'public, max-age=86400'
    return response


# ── View PDF ──────────────────────────────────────────────────────────────────
@app.route('/view_pdf/<int:doc_id>')
@login_required
def view_pdf(doc_id):
    doc = Document.query.filter_by(id=doc_id, user_id=current_user.id).first_or_404()
    if not os.path.exists(doc.file_path):
        return jsonify({'error': 'File not found'}), 404
    response = make_response(send_file(doc.file_path, mimetype='application/pdf'))
    response.headers['Content-Disposition'] = 'inline; filename="{}"'.format(doc.filename)
    response.headers['Cache-Control'] = 'public, max-age=3600'
    return response


# ── Delete Document ───────────────────────────────────────────────────────────
@app.route('/delete_document/<int:doc_id>', methods=['POST'])
@login_required
@limiter.limit("20 per minute")
def delete_document(doc_id):
    doc = Document.query.filter_by(id=doc_id, user_id=current_user.id).first_or_404()
    if os.path.exists(doc.file_path):
        os.remove(doc.file_path)
    db.session.delete(doc)
    db.session.commit()
    logger.info(f"Document deleted: {doc.filename} by {current_user.username}")
    return jsonify({'status': 'success'})


# ── History ───────────────────────────────────────────────────────────────────
@app.route('/history')
@login_required
def history():
    logs = QueryLog.query.filter_by(user_id=current_user.id)\
                   .order_by(QueryLog.created_at.desc()).all()
    return render_template('history.html', logs=logs)


@app.route('/delete_history/<int:log_id>', methods=['POST'])
@login_required
@limiter.limit("20 per minute")
def delete_history(log_id):
    log = QueryLog.query.filter_by(id=log_id, user_id=current_user.id).first_or_404()
    db.session.delete(log)
    db.session.commit()
    return jsonify({'status': 'success'})


@app.route('/delete_all_history', methods=['POST'])
@login_required
@limiter.limit("5 per minute")
def delete_all_history():
    QueryLog.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    logger.info(f"All history deleted for user {current_user.username}")
    return jsonify({'status': 'success'})


# ── Stats ─────────────────────────────────────────────────────────────────────
@app.route('/api/stats')
@login_required
@limiter.limit("60 per minute")
def api_stats():
    uid = current_user.id
    return jsonify({
        'documents': Document.query.filter_by(user_id=uid).count(),
        'queries':   QueryLog.query.filter_by(user_id=uid).count(),
        'chunks':    db.session.query(db.func.sum(Document.chunk_count))
                              .filter(Document.user_id == uid).scalar() or 0
    })


# ── Health Check ──────────────────────────────────────────────────────────────
@app.route('/api/health')
def health_check():
    return jsonify({'status': 'healthy', 'timestamp': datetime.utcnow().isoformat()})


if __name__ == '__main__':
    # For production, use: gunicorn -w 4 -b 0.0.0.0:5000 app:app
    app.run(debug=True, port=5000, host='0.0.0.0')