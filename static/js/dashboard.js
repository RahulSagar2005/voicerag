// ─── Toast Notification System ──────────────────────────────────────────────
class Toast {
  static show(message, type = 'info', duration = 3000) {
    let container = document.querySelector('.toast-container');
    if (!container) {
      container = document.createElement('div');
      container.className = 'toast-container';
      document.body.appendChild(container);
    }

    const icons = {
      success: '✓',
      error: '⚠',
      warning: '⚡',
      info: 'ℹ'
    };

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.innerHTML = `
      <span class="toast-icon">${icons[type]}</span>
      <span class="toast-message">${message}</span>
      <button class="toast-close" onclick="this.parentElement.remove()">×</button>
      <div class="toast-progress"><div class="toast-progress-bar"></div></div>
    `;

    container.appendChild(toast);

    setTimeout(() => {
      toast.style.animation = 'slideOutRight 0.3s ease forwards';
      setTimeout(() => toast.remove(), 300);
    }, duration);
  }
}

// ─── Drag & Drop Upload ──────────────────────────────────────────────────────
const dropZone   = document.getElementById('drop-zone');
const fileInput  = document.getElementById('file-input');
const progressEl = document.getElementById('upload-progress');
const progressBar= document.getElementById('progress-bar');
const progressLbl= document.getElementById('progress-label');
const docList    = document.getElementById('doc-list');

if (dropZone && fileInput) {
  dropZone.addEventListener('dragover', e => {
    e.preventDefault();
    dropZone.classList.add('drag-over');
  });

  dropZone.addEventListener('dragleave', () => {
    dropZone.classList.remove('drag-over');
  });

  dropZone.addEventListener('drop', e => {
    e.preventDefault();
    dropZone.classList.remove('drag-over');
    const file = e.dataTransfer.files[0];
    if (file) uploadFile(file);
  });

  fileInput.addEventListener('change', () => {
    if (fileInput.files[0]) uploadFile(fileInput.files[0]);
  });
}

function uploadFile(file) {
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    Toast.show('Only PDF files are accepted.', 'error');
    return;
  }

  // Validate file size (50MB limit)
  const maxSize = 50 * 1024 * 1024;
  if (file.size > maxSize) {
    Toast.show(`File is too large. Max size is 50MB.`, 'error');
    return;
  }

  const formData = new FormData();
  formData.append('file', file);

  progressEl.classList.remove('hidden');
  progressBar.style.width = '15%';
  progressLbl.textContent = 'Uploading…';
  progressLbl.style.color = '';

  let prog = 15;
  const interval = setInterval(() => {
    prog = Math.min(prog + 8, 80);
    progressBar.style.width = prog + '%';
  }, 400);

  fetch('/upload', { method: 'POST', body: formData })
    .then(r => r.json())
    .then(data => {
      clearInterval(interval);
      progressBar.style.width = '100%';
      if (data.status === 'success') {
        progressLbl.textContent = '✓ ' + data.message;
        progressLbl.style.color = '#3dfaaf';
        appendDocItem(data.doc_id, file.name, data.message);
        updateStat('stat-docs', 1);
        Toast.show(data.message, 'success');
        setTimeout(() => {
          progressEl.classList.add('hidden');
          progressBar.style.width = '0';
          progressLbl.style.color = '';
        }, 2500);
      } else {
        progressLbl.textContent = '✗ ' + (data.error || 'Upload failed');
        progressLbl.style.color = '#ff5e5e';
        Toast.show(data.error || 'Upload failed', 'error');
        setTimeout(() => {
          progressEl.classList.add('hidden');
          progressBar.style.width = '0';
          progressLbl.style.color = '';
        }, 3000);
      }
    })
    .catch(err => {
      clearInterval(interval);
      progressLbl.textContent = '✗ Network error';
      progressLbl.style.color = '#ff5e5e';
      Toast.show('Network error. Please try again.', 'error');
      setTimeout(() => {
        progressEl.classList.add('hidden');
        progressBar.style.width = '0';
        progressLbl.style.color = '';
      }, 3000);
    });
}

function appendDocItem(docId, filename, meta) {
  const emptyEl = docList?.querySelector('.empty-state');
  if (emptyEl) emptyEl.remove();

  if (!docList) return;

  const item = document.createElement('div');
  item.className = 'doc-item';
  item.id = `doc-${docId}`;
  item.innerHTML = `
    <div class="doc-icon">PDF</div>
    <div class="doc-info">
      <span class="doc-name" title="${escapeHtml(filename)}">${escapeHtml(filename)}</span>
      <span class="doc-meta">${escapeHtml(meta)}</span>
    </div>
    <div class="doc-actions">
      <button class="doc-view-btn" onclick="viewPdf(${docId}, '${escapeHtml(filename)}')" title="View PDF">👁</button>
      <button class="doc-delete" onclick="deleteDoc(${docId})" title="Delete">✕</button>
    </div>
  `;
  docList.prepend(item);
}

function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

// ─── Delete Document ─────────────────────────────────────────────────────────
function deleteDoc(docId) {
  if (!confirm('Are you sure you want to delete this document?')) return;

  fetch(`/delete_document/${docId}`, { method: 'POST' })
    .then(r => r.json())
    .then(data => {
      if (data.status === 'success') {
        const el = document.getElementById(`doc-${docId}`);
        if (el) {
          el.style.opacity = '0';
          el.style.transition = 'opacity .3s';
          setTimeout(() => {
            el.remove();
            if (!docList?.querySelector('.doc-item')) {
              docList.innerHTML = '<p class="empty-state">No documents uploaded yet</p>';
            }
          }, 300);
        }
        updateStat('stat-docs', -1);
        Toast.show('Document deleted successfully', 'success');
      } else {
      Toast.show('Failed to delete document', 'error');
      }
    })
    .catch(() => Toast.show('Failed to delete document', 'error'));
}

// ─── Query ────────────────────────────────────────────────────────────────────
const queryInput    = document.getElementById('query-input');
const queryBtn      = document.getElementById('query-btn');
const queryBtnText  = document.getElementById('query-btn-text');
const querySpinner  = document.getElementById('query-spinner');
const queryLoading  = document.getElementById('query-loading');
const loadingStep   = document.getElementById('loading-step');
const resultBox     = document.getElementById('result-box');
const resultText    = document.getElementById('result-text');
const errorBox      = document.getElementById('error-box');
const errorText     = document.getElementById('error-text');
const audioSection  = document.getElementById('audio-section');
const audioPlayer   = document.getElementById('audio-player');
const audioDownload = document.getElementById('audio-download');
const sourcesSection= document.getElementById('sources-section');
const sourcesList   = document.getElementById('sources-list');

const loadingMessages = [
  '🔍 Searching documents…',
  '🧠 Analysing context…',
  '✍️ Generating response…',
  '🎤 Synthesising audio…',
];
let loadingTimer = null;

function startLoadingCycle() {
  let i = 0;
  loadingStep.textContent = loadingMessages[0];
  loadingTimer = setInterval(() => {
    i = (i + 1) % loadingMessages.length;
    loadingStep.textContent = loadingMessages[i];
  }, 2500);
}

function stopLoadingCycle() {
  clearInterval(loadingTimer);
}

if (queryInput) {
  queryInput.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      submitQuery();
    }
  });

  // Auto-resize textarea
  queryInput.addEventListener('input', function() {
    this.style.height = 'auto';
    this.style.height = Math.min(this.scrollHeight, 200) + 'px';
  });
}

function submitQuery() {
  const query = queryInput?.value.trim();
  if (!query) {
    Toast.show('Please enter a question', 'warning');
    return;
  }

  resultBox?.classList.add('hidden');
  errorBox?.classList.add('hidden');
  queryLoading?.classList.remove('hidden');
  if (queryBtn) {
    queryBtn.disabled = true;
    queryBtnText.textContent = 'Processing…';
    querySpinner?.classList.remove('hidden');
  }
  startLoadingCycle();

  fetch('/query', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query })
  })
    .then(r => r.json())
    .then(data => {
      stopLoadingCycle();
      queryLoading?.classList.add('hidden');
      if (queryBtn) {
        queryBtn.disabled = false;
        queryBtnText.textContent = 'Ask & Listen';
        querySpinner?.classList.add('hidden');
      }

      if (data.status === 'success') {
        if (resultText) resultText.textContent = data.text_response;
        resultBox?.classList.remove('hidden');

        if (data.audio_url) {
          if (audioPlayer) {
            audioPlayer.src = data.audio_url;
            audioPlayer.play().catch(() => {}); // Auto-play with graceful failure
          }
          if (audioDownload) audioDownload.href = data.audio_url;
          audioSection?.classList.remove('hidden');
        } else {
          audioSection?.classList.add('hidden');
        }

        if (data.sources && data.sources.length) {
          if (sourcesList) {
            sourcesList.innerHTML = data.sources
              .map(s => `<span class="source-tag">${escapeHtml(s)}</span>`).join('');
          }
          sourcesSection?.classList.remove('hidden');
        } else {
          sourcesSection?.classList.add('hidden');
        }

        updateStat('stat-queries', 1);
        Toast.show('Response generated successfully!', 'success', 2000);

        // Clear input after successful query
        if (queryInput) queryInput.value = '';

      } else {
        showError(data.error || 'Query failed. Please try again.');
      }
    })
    .catch(err => {
      stopLoadingCycle();
      queryLoading?.classList.add('hidden');
      if (queryBtn) {
        queryBtn.disabled = false;
        queryBtnText.textContent = 'Ask & Listen';
        querySpinner?.classList.add('hidden');
      }
      showError('Network error. Please check your connection.');
    });
}

function showError(msg) {
  if (errorText) errorText.textContent = msg;
  errorBox?.classList.remove('hidden');
  resultBox?.classList.add('hidden');
  Toast.show(msg, 'error', 5000);
}

function copyResponse() {
  if (!resultText) return;
  navigator.clipboard.writeText(resultText.textContent)
    .then(() => {
      const btn = document.getElementById('copy-btn');
      if (btn) {
        btn.textContent = '✓';
        setTimeout(() => { btn.textContent = '⎘'; }, 1500);
      }
      Toast.show('Copied to clipboard!', 'success', 1500);
    })
    .catch(() => Toast.show('Failed to copy', 'error'));
}

function setQuery(btn) {
  if (!queryInput) return;
  queryInput.value = btn.textContent.replace('…', '').trim();
  queryInput.focus();
}

// ─── Stats Helper ───────────────────────────────────────────────────────────
function updateStat(statId, delta) {
  const el = document.getElementById(statId);
  if (!el) return;
  const current = parseInt(el.textContent) || 0;
  const newValue = Math.max(0, current + delta);
  el.textContent = newValue;

  // Animate the change
  el.style.transition = 'transform 0.2s';
  el.style.transform = 'scale(1.2)';
  setTimeout(() => { el.style.transform = 'scale(1)'; }, 200);
}

// ─── Navbar Scroll Effect ───────────────────────────────────────────────────
window.addEventListener('scroll', () => {
  const navbar = document.querySelector('.navbar');
  if (navbar) {
    if (window.scrollY > 50) {
      navbar.classList.add('scrolled');
    } else {
      navbar.classList.remove('scrolled');
    }
  }
});

// ─── Mobile Nav Toggle ──────────────────────────────────────────────────────
function toggleMobileNav() {
  const navLinks = document.querySelector('.nav-links');
  if (navLinks) {
    navLinks.classList.toggle('active');
  }
}
