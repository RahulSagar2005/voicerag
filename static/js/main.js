// ─── Load stats on page load ──────────────────────────────────────────────────
if (document.getElementById('stat-queries')) {
  fetch('/api/stats')
    .then(r => r.json())
    .then(data => {
      const el = (id) => document.getElementById(id);
      if (el('stat-docs'))     el('stat-docs').textContent     = data.documents ?? '—';
      if (el('stat-queries'))  el('stat-queries').textContent  = data.queries   ?? '—';
      if (el('stat-chunks'))   el('stat-chunks').textContent   = data.chunks    ?? '—';
    })
    .catch(() => {
      // Silently fail - stats are non-essential
      console.log('Stats unavailable');
    });
}

// ─── Password visibility toggle (login / register) ────────────────────────────
function togglePassword(fieldId, btn) {
  const input = document.getElementById(fieldId);
  if (!input) return;
  if (input.type === 'password') {
    input.type = 'text';
    btn.textContent = '🙈';
    btn.setAttribute('aria-label', 'Hide password');
  } else {
    input.type = 'password';
    btn.textContent = '👁';
    btn.setAttribute('aria-label', 'Show password');
  }
}

// ─── Navbar scroll effect ────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  const navbar = document.querySelector('.navbar');
  if (navbar) {
    window.addEventListener('scroll', () => {
      if (window.scrollY > 50) {
        navbar.classList.add('scrolled');
      } else {
        navbar.classList.remove('scrolled');
      }
    });
  }

  // Auto-dismiss flash messages after 5 seconds
  document.querySelectorAll('.flash').forEach(flash => {
    setTimeout(() => {
      flash.style.animation = 'slideOutRight 0.3s ease forwards';
      setTimeout(() => flash.remove(), 300);
    }, 5000);
  });
});

// ─── Service Worker Registration (for PWA support) ───────────────────────────
if ('serviceWorker' in navigator) {
  // Register service worker for future PWA features
  // navigator.serviceWorker.register('/sw.js');
}

// ─── Keyboard Shortcuts ──────────────────────────────────────────────────────
document.addEventListener('keydown', (e) => {
  // Ctrl/Cmd + Enter to submit query on dashboard
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
    const queryInput = document.getElementById('query-input');
    if (queryInput && document.activeElement === queryInput) {
      e.preventDefault();
      const submitBtn = document.getElementById('query-btn');
      if (submitBtn && !submitBtn.disabled) {
        submitQuery();
      }
    }
  }

  // Escape to close modals
  if (e.key === 'Escape') {
    const modal = document.getElementById('pdf-modal');
    if (modal && !modal.classList.contains('hidden')) {
      closePdfViewer();
    }
  }
});

// ─── Utility: Format relative time ───────────────────────────────────────────
function timeAgo(date) {
  const now = new Date();
  const then = new Date(date);
  const seconds = Math.floor((now - then) / 1000);

  const intervals = {
    year: 31536000,
    month: 2592000,
    week: 604800,
    day: 86400,
    hour: 3600,
    minute: 60
  };

  for (const [unit, secondsInUnit] of Object.entries(intervals)) {
    const interval = Math.floor(seconds / secondsInUnit);
    if (interval >= 1) {
      return `${interval} ${unit}${interval > 1 ? 's' : ''} ago`;
    }
  }

  return 'just now';
}

// ─── Utility: Format numbers with commas ─────────────────────────────────────
function formatNumber(num) {
  return num.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

// ─── PDF Viewer Functions (global scope for inline handlers) ─────────────────
window.viewPdf = function(docId, filename) {
  const url = `/view_pdf/${docId}`;
  const modal = document.getElementById('pdf-modal');
  const titleEl = document.getElementById('pdf-modal-title');
  const iframe = document.getElementById('pdf-iframe');
  const downloadBtn = document.getElementById('pdf-download-btn');

  if (titleEl) titleEl.textContent = filename;
  if (downloadBtn) {
    downloadBtn.href = url;
    downloadBtn.download = filename;
  }
  if (iframe) iframe.src = url;
  if (modal) modal.classList.remove('hidden');
  document.body.style.overflow = 'hidden';
};

window.closePdfViewer = function() {
  const modal = document.getElementById('pdf-modal');
  const iframe = document.getElementById('pdf-iframe');
  if (iframe) iframe.src = '';
  if (modal) modal.classList.add('hidden');
  document.body.style.overflow = '';
};

window.closePdfModal = function(e) {
  if (e.target === document.getElementById('pdf-modal')) {
    closePdfViewer();
  }
};

// Escape key to close PDF modal
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    const modal = document.getElementById('pdf-modal');
    if (modal && !modal.classList.contains('hidden')) {
      closePdfViewer();
    }
  }
});
