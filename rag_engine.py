import os
import uuid
import tempfile
import logging
from typing import List, Dict, Optional
from datetime import datetime

import requests
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyPDFLoader
from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.http.models import Distance, VectorParams
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

COLLECTION_NAME      = "voice-rag-agent"
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"

# NVIDIA NIM free LLM endpoint
NVIDIA_API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
NVIDIA_MODEL   = "meta/llama-3.1-8b-instruct"

# Hugging Face TTS — using espnet/kan-bayashi_ljspeech_vits (actively maintained)
# Fallback: gTTS (Google TTS, free, no key, runs locally via pip install gtts)
HF_TTS_API_URL = "https://api-inference.huggingface.co/models/espnet/kan-bayashi_ljspeech_vits"


class RAGEngine:
    """
    RAG (Retrieval-Augmented Generation) Engine for document Q&A with voice output.
    Handles PDF processing, embeddings, vector search, LLM inference, and TTS.
    """

    def __init__(self):
        self._embedding_model: Optional[SentenceTransformer] = None
        self._clients: Dict[str, QdrantClient] = {}
        self._request_timeout = 60  # seconds

    # ── Embeddings (local, fully free) ──────────────────────────────────────
    def _get_embedding_model(self) -> SentenceTransformer:
        """Lazy-load the embedding model."""
        if not self._embedding_model:
            logger.info(f"Loading embedding model: {EMBEDDING_MODEL_NAME}")
            self._embedding_model = SentenceTransformer(EMBEDDING_MODEL_NAME)
        return self._embedding_model

    def _embed(self, texts: List[str]) -> List:
        """Generate embeddings for texts."""
        model = self._get_embedding_model()
        return model.encode(texts, convert_to_numpy=True, show_progress_bar=False)

    # ── Qdrant ───────────────────────────────────────────────────────────────
    def _get_qdrant_client(self, url: str, api_key: str) -> QdrantClient:
        """Get or create a cached Qdrant client."""
        key = f"{url}:{api_key}"
        if key not in self._clients:
            logger.info(f"Creating new Qdrant client for: {url}")
            self._clients[key] = QdrantClient(url=url, api_key=api_key, timeout=self._request_timeout)
        return self._clients[key]

    def _ensure_collection(self, client: QdrantClient, embedding_dim: int):
        """Create collection if it doesn't exist."""
        try:
            client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=VectorParams(size=embedding_dim, distance=Distance.COSINE)
            )
            logger.info(f"Created collection: {COLLECTION_NAME}")
        except Exception as e:
            error_msg = str(e).lower()
            if "already exists" not in error_msg and "already exist" not in error_msg:
                raise
            logger.debug(f"Collection {COLLECTION_NAME} already exists")

    # ── PDF Processing ───────────────────────────────────────────────────────
    def process_pdf(self, file_path: str, original_name: str,
                    qdrant_url: str, qdrant_api_key: str) -> Dict:
        """
        Process a PDF file: extract text, chunk, embed, and upsert to Qdrant.

        Returns:
            Dict with status and either chunk_count (success) or error message.
        """
        try:
            logger.info(f"Processing PDF: {original_name}")

            # Load and parse PDF
            loader = PyPDFLoader(file_path)
            documents = loader.load()

            if not documents:
                return {'status': 'error', 'error': 'No content extracted from PDF'}

            # Add metadata
            for doc in documents:
                doc.metadata.update({
                    "source_type": "pdf",
                    "file_name": original_name,
                    "processed_at": datetime.utcnow().isoformat()
                })

            # Split into chunks
            splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000,
                chunk_overlap=200,
                length_function=len,
                separators=["\n\n", "\n", ". ", " ", ""]
            )
            chunks = splitter.split_documents(documents)

            if not chunks:
                return {'status': 'error', 'error': 'No chunks generated after splitting'}

            logger.info(f"Generated {len(chunks)} chunks from {original_name}")

            # Get embedding dimension
            test_emb = self._embed(["test"])[0]
            embedding_dim = len(test_emb)

            # Connect to Qdrant and ensure collection exists
            client = self._get_qdrant_client(qdrant_url, qdrant_api_key)
            self._ensure_collection(client, embedding_dim)

            # Create points for upsert
            texts = [chunk.page_content for chunk in chunks]
            embeddings = self._embed(texts)

            points = [
                models.PointStruct(
                    id=str(uuid.uuid4()),
                    vector=embeddings[i].tolist(),
                    payload={"content": chunks[i].page_content, **chunks[i].metadata}
                )
                for i in range(len(chunks))
            ]

            # Upsert in batches of 100
            batch_size = 100
            for i in range(0, len(points), batch_size):
                batch = points[i:i + batch_size]
                client.upsert(collection_name=COLLECTION_NAME, points=batch)
                logger.debug(f"Upserted batch {i//batch_size + 1}")

            logger.info(f"Successfully indexed {original_name} ({len(chunks)} chunks)")
            return {'status': 'success', 'chunk_count': len(chunks)}

        except FileNotFoundError:
            logger.error(f"PDF file not found: {file_path}")
            return {'status': 'error', 'error': 'File not found'}
        except Exception as e:
            logger.exception(f"Error processing PDF: {e}")
            return {'status': 'error', 'error': str(e)}

    # ── LLM via NVIDIA NIM (free tier) ───────────────────────────────────────
    def _call_nvidia_llm(self, context: str, nvidia_api_key: str, system_prompt: str = None) -> str:
        """Call NVIDIA NIM LLM API for text generation."""
        if system_prompt is None:
            system_prompt = (
                "You are a helpful AI assistant. "
                "Answer clearly and concisely. "
                "Keep your answer under 150 words so it is suitable for text-to-speech."
            )

        headers = {
            "Authorization": f"Bearer {nvidia_api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": NVIDIA_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": context}
            ],
            "max_tokens": 400,
            "temperature": 0.4,
            "stream": False
        }

        try:
            response = requests.post(
                NVIDIA_API_URL,
                headers=headers,
                json=payload,
                timeout=self._request_timeout
            )
            response.raise_for_status()
            result = response.json()
            content = result.get("choices", [{}])[0].get("message", {}).get("content", "").strip()

            if not content:
                logger.warning("Empty response from LLM")
                return "I couldn't generate a response. Please try rephrasing your question."

            return content

        except requests.exceptions.Timeout:
            logger.error("LLM request timed out")
            raise RuntimeError("LLM request timed out. Please try again.")
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 401:
                logger.error("Invalid NVIDIA API key")
                raise RuntimeError("Invalid NVIDIA API key")
            elif e.response.status_code == 429:
                logger.error("Rate limited by NVIDIA")
                raise RuntimeError("Rate limited. Please wait a moment and try again.")
            else:
                logger.error(f"LLM HTTP error: {e.response.status_code}")
                raise RuntimeError(f"LLM error: {e.response.status_code}")
        except Exception as e:
            logger.exception(f"LLM call failed: {e}")
            raise

    # ── TTS via Hugging Face (primary) + gTTS (fallback) ────────────────────
    def _clean_text_for_tts(self, text: str) -> str:
        """Strip markdown formatting that confuses TTS engines."""
        return (
            text.replace("**", "")
                .replace("*", "")
                .replace("#", "")
                .replace("`", "")
                .replace("###", "")
                .replace("##", "")
                .strip()
        )

    def _call_hf_tts(self, text: str, hf_token: str) -> tuple:
        """
        Generate speech from text using Hugging Face TTS.
        Returns (audio_bytes, extension).
        Falls back to gTTS on any error.
        """
        clean = self._clean_text_for_tts(text)

        if not clean:
            raise ValueError("No text to synthesize after cleaning")

        # ── Primary: Hugging Face Inference API ──────────────────────────────
        try:
            headers = {}
            if hf_token:
                headers["Authorization"] = f"Bearer {hf_token}"

            response = requests.post(
                HF_TTS_API_URL,
                headers=headers,
                json={"inputs": clean},
                timeout=self._request_timeout
            )
            response.raise_for_status()

            # HF may return wav or flac depending on the model
            content_type = response.headers.get("Content-Type", "")
            ext = "flac" if "flac" in content_type else "wav"
            return response.content, ext

        except requests.exceptions.Timeout:
            logger.warning("HF TTS request timed out, falling back to gTTS")
        except Exception as hf_err:
            logger.warning(f"HF TTS failed ({hf_err}), falling back to gTTS…")

        # ── Fallback: gTTS (Google TTS, fully free, runs locally) ────────────
        try:
            from gtts import gTTS
            import io

            tts = gTTS(text=clean, lang='en', slow=False)
            buf = io.BytesIO()
            tts.write_to_fp(buf)
            buf.seek(0)
            return buf.read(), "mp3"

        except ImportError:
            logger.error("gTTS not installed")
            raise RuntimeError(
                "TTS failed: Hugging Face model is unavailable and gTTS is not installed. "
                "Run: pip install gtts"
            )
        except Exception as gtts_err:
            logger.error(f"gTTS failed: {gtts_err}")
            raise RuntimeError(f"All TTS methods failed. gTTS error: {gtts_err}")

    # ── Main Query Pipeline ───────────────────────────────────────────────────
    async def process_query(self, query: str, qdrant_url: str, qdrant_api_key: str,
                            nvidia_api_key: str, hf_token: str,
                            voice: str = None, has_documents: bool = True) -> Dict:
        """
        Process a user query through the full RAG pipeline.

        Returns:
            Dict with status and response data (text, audio path, sources).
        """
        try:
            context = ""
            sources = []

            # 1. If documents exist, search Qdrant for relevant context
            if has_documents and qdrant_url and qdrant_api_key:
                try:
                    logger.info(f"Searching Qdrant for: {query[:50]}...")
                    query_embedding = self._embed([query])[0]
                    client = self._get_qdrant_client(qdrant_url, qdrant_api_key)

                    search_response = client.query_points(
                        collection_name=COLLECTION_NAME,
                        query=query_embedding.tolist(),
                        limit=3,
                        with_payload=True
                    )
                    search_results = search_response.points if hasattr(search_response, 'points') else []

                    if search_results:
                        context = "Context from documents:\n\n"
                        for result in search_results:
                            payload = result.payload or {}
                            content = payload.get('content', '')
                            source = payload.get('file_name', 'Unknown Source')
                            context += f"[{source}]:\n{content}\n\n"
                            if source not in sources:
                                sources.append(source)
                        context += f"\nQuestion: {query}"
                        logger.info(f"Found {len(sources)} source(s)")
                    else:
                        # Documents exist but nothing matched — fall back to general
                        logger.info("No relevant documents found, using general mode")
                        context = query
                except Exception as e:
                    logger.exception(f"Qdrant search failed: {e}")
                    # Qdrant unreachable — fall back to general answer
                    context = query
            else:
                # No documents at all — answer as a general assistant
                logger.info("No documents, using general assistant mode")
                context = query

            # 2. Build system prompt depending on whether we have doc context
            if sources:
                system_prompt = (
                    "You are a helpful documentation assistant. "
                    "Answer clearly and concisely based only on the provided document context. "
                    "Keep your answer under 150 words so it is suitable for text-to-speech."
                )
            else:
                system_prompt = (
                    "You are a helpful AI assistant. "
                    "Answer the user's question clearly and concisely. "
                    "Keep your answer under 150 words so it is suitable for text-to-speech."
                )

            # 3. Generate answer via NVIDIA LLM
            logger.info("Calling LLM for response generation")
            text_response = self._call_nvidia_llm(context, nvidia_api_key, system_prompt)

            # 4. Generate audio (HF TTS with gTTS fallback)
            logger.info("Generating TTS audio")
            audio_bytes, audio_ext = self._call_hf_tts(text_response, hf_token)

            audio_filename = f"response_{uuid.uuid4()}.{audio_ext}"
            audio_path = os.path.join(tempfile.gettempdir(), audio_filename)
            with open(audio_path, "wb") as f:
                f.write(audio_bytes)

            logger.info(f"Query processed successfully, audio: {audio_ext}")
            return {
                'status': 'success',
                'text_response': text_response,
                'audio_path': audio_path,
                'audio_format': audio_ext,
                'sources': sources
            }

        except requests.HTTPError as e:
            status_code = e.response.status_code if e.response is not None else 'unknown'
            logger.error(f"HTTP error in query: {status_code}")
            if status_code == 401:
                return {'status': 'error', 'error': 'Invalid API key. Check your NVIDIA or Hugging Face key.'}
            elif status_code == 503:
                return {'status': 'error', 'error': 'Hugging Face model is loading. Wait 20 seconds and try again.'}
            elif status_code == 429:
                return {'status': 'error', 'error': 'Rate limit exceeded. Please wait a moment and try again.'}
            else:
                return {'status': 'error', 'error': f'API error {status_code}: {str(e)}'}
        except Exception as e:
            logger.exception(f"Query processing failed: {e}")
            return {'status': 'error', 'error': str(e)}
