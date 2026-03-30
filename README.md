# VoiceRAG — AI Document Voice Assistant

A production-ready Flask web application that lets you upload PDF documents and ask questions, receiving both text and voice answers powered by **Qdrant vector search**, **NVIDIA LLM**, and **Hugging Face TTS**.

![VoiceRAG Dashboard](https://img.shields.io/badge/VoiceRAG-AI%20Document%20Assistant-7c5cfc?style=for-the-badge)

---

## Features

- **PDF Upload** — Drag & drop PDF documents for instant indexing
- **Voice Responses** — Get spoken answers via TTS (Text-to-Speech)
- **Smart Search** — Semantic search powered by Qdrant vector database
- **LLM Integration** — NVIDIA NIM (Llama 3.1 8B) for intelligent responses
- **Multi-User Support** — Secure authentication with Flask-Login
- **Query History** — Track all past questions and responses
- **Production Ready** — Rate limiting, security headers, error handling

---

## Tech Stack

| Component | Technology |
|-----------|------------|
| **Backend** | Flask 3.1, SQLAlchemy |
| **Database** | SQLite (dev), Qdrant Cloud (vector) |
| **LLM** | NVIDIA NIM API (Llama 3.1 8B) |
| **Embeddings** | Sentence Transformers (all-MiniLM-L6-v2) |
| **TTS** | Hugging Face Inference API + gTTS fallback |
| **Auth** | Flask-Login with password hashing |
| **Security** | Flask-Limiter, Flask-Talisman |

---

## Quick Start

### 1. Clone & Setup

```bash
cd voice_rag_app
python -m venv venv

# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment (Optional)

```bash
# Copy example env file
cp .env.example .env

# Edit with your values (or configure via UI)
```

### 4. Run the Application

```bash
# Development
python app.py

# Production (recommended)
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

Open your browser at: **http://localhost:5000**

---

## API Configuration

### Free API Keys Setup

#### 1. Qdrant Cloud (Vector Database)
1. Sign up at [cloud.qdrant.io](https://cloud.qdrant.io)
2. Create a free cluster
3. Copy **Cluster URL** from Overview tab
4. Go to **API Keys** tab → Create API Key → Copy immediately

#### 2. NVIDIA NIM (LLM)
1. Go to [build.nvidia.com](https://build.nvidia.com)
2. Sign up for free account
3. Click any model → **Get API Key**
4. You get **1000 free credits** (~400 queries)
5. Key starts with `nvapi-`

#### 3. Hugging Face (TTS)
1. Sign up at [huggingface.co](https://huggingface.co)
2. Go to **Settings → Access Tokens**
3. Create new token with **Read** role
4. Token starts with `hf_`
5. Optional but recommended (avoids rate limits)

---

## Project Structure

```
voice_rag_app/
├── app.py              # Main Flask application & routes
├── database.py         # SQLAlchemy models (User, Document, QueryLog, Settings)
├── rag_engine.py       # RAG pipeline: PDF processing, embeddings, query
├── requirements.txt    # Python dependencies
├── .env.example        # Environment variables template
├── .gitignore
│
├── uploads/            # Uploaded PDF files
├── instance/           # SQLite database (auto-created)
│   └── voice_rag.db
│
├── templates/
│   ├── base.html       # Base layout with navbar
│   ├── index.html      # Dashboard (upload + query)
│   ├── settings.html   # API configuration
│   ├── login.html      # Login page
│   ├── register.html   # Registration page
│   ├── history.html    # Query history
│   ├── 404.html        # Error page
│   └── 500.html        # Error page
│
└── static/
    ├── css/
    │   └── style.css   # All styles (modern, responsive)
    └── js/
        ├── main.js     # Shared JS (stats, utilities)
        └── dashboard.js# Upload + query logic, toast notifications
```

---

## Usage Guide

### First-Time Setup

1. **Register** a new account or **Login**
2. Go to **Settings** page
3. Enter your API credentials
4. Click **Save Settings**

### Upload Documents

1. Go to **Dashboard**
2. Drag & drop PDF or click **browse files**
3. Wait for processing (shows chunk count)

### Ask Questions

1. Type your question in the text area
2. Click **Ask & Listen** (or press `Ctrl+Enter`)
3. Get text + voice response with source citations

---

## API Endpoints

| Endpoint | Method | Auth | Description |
|----------|--------|------|-------------|
| `/` | GET | Yes | Dashboard |
| `/register` | GET/POST | No | User registration |
| `/login` | GET/POST | No | User login |
| `/logout` | GET | Yes | User logout |
| `/settings` | GET/POST | Yes | Configure API keys |
| `/upload` | POST | Yes | Upload PDF |
| `/query` | POST | Yes | Ask question |
| `/history` | GET | Yes | Query history |
| `/api/stats` | GET | Yes | Get usage stats |
| `/api/health` | GET | No | Health check |

---

## Rate Limits

| Endpoint | Limit |
|----------|-------|
| `/upload` | 10 per minute |
| `/query` | 30 per minute |
| `/login` | 10 per minute |
| `/register` | 5 per minute |
| `/api/stats` | 60 per minute |

---

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `SECRET_KEY` | Flask session secret | Auto-generated |
| `FLASK_ENV` | Environment mode | `production` |
| `DATABASE_URL` | Database connection | SQLite (default) |

---

## Production Deployment

### Using Gunicorn

```bash
gunicorn -w 4 -b 0.0.0.0:5000 --timeout 120 app:app
```

### Using Docker (Optional)

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
EXPOSE 5000
CMD ["gunicorn", "-w", "4", "-b", "0.0.0.0:5000", "app:app"]
```

### Security Checklist

- [ ] Set strong `SECRET_KEY`
- [ ] Enable HTTPS (Flask-Talisman)
- [ ] Use environment variables for API keys
- [ ] Configure firewall rules
- [ ] Set up log monitoring
- [ ] Enable database backups

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| `ModuleNotFoundError` | Run `pip install -r requirements.txt` in venv |
| Qdrant connection error | Check URL includes `https://` and API key is valid |
| OpenAI/NVIDIA error | Verify API key has access and credits |
| Audio not playing | Check browser autoplay settings; use audio controls |
| Slow first run | Embedding model downloads (~100MB) on first use |
| TTS fails | Hugging Face model may be loading; wait 20s or check HF token |

---

## Database Schema

### Users
- `id`, `username`, `email`, `password_hash`, `created_at`

### Documents
- `id`, `user_id`, `filename`, `stored_filename`, `file_path`, `chunk_count`, `file_size`, `uploaded_at`

### QueryLogs
- `id`, `user_id`, `query_text`, `response_text`, `audio_filename`, `sources`, `created_at`

### Settings
- `id`, `user_id`, `qdrant_url`, `qdrant_api_key`, `nvidia_api_key`, `hf_token`, `updated_at`

---

## Performance Tips

1. **Use Qdrant Cloud** — Managed service with 99.9% uptime
2. **Cache embeddings** — Model loads once per session
3. **Batch uploads** — Process multiple docs in parallel
4. **Enable gzip** — Compress responses in production
5. **Use CDN** — Serve static assets from CDN

---

## License

MIT License — See LICENSE file for details.

---

## Support

For issues and feature requests, please open a GitHub issue.

**Built with** Flask, Qdrant, NVIDIA NIM, and Hugging Face.
