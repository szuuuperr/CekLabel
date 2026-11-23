/*
 * CekLabel — utilitas antarmuka (vanilla JavaScript)
 * Menangani pratinjau gambar, chat AJAX, grafik Plotly, notifikasi, dan konfirmasi.
 */
(function () {
  'use strict';

  function getCsrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? (meta.getAttribute('content') || '') : '';
  }

  /* ------------------------------------------------------------------ */
  /* Pratinjau gambar pada halaman scan baru                             */
  /* ------------------------------------------------------------------ */
  function initImagePreview() {
    var input = document.getElementById('image-input');
    var preview = document.getElementById('image-preview');
    if (!input || !preview) {
      return;
    }

    var label = document.getElementById('image-preview-name');

    function clearPreview() {
      preview.classList.add('d-none');
      preview.removeAttribute('src');
      preview.alt = 'Pratinjau foto label yang dipilih';
      if (label) {
        label.textContent = '';
      }
    }

    input.addEventListener('change', function () {
      var file = input.files && input.files[0];
      if (!file) {
        clearPreview();
        return;
      }
      if (file.type && file.type.indexOf('image/') !== 0) {
        clearPreview();
        if (label) {
          label.textContent = 'Berkas harus berupa gambar.';
        }
        return;
      }

      var reader = new FileReader();
      reader.onload = function (event) {
        preview.src = event.target.result;
        preview.alt = 'Pratinjau foto label: ' + file.name;
        preview.classList.remove('d-none');
        if (label) {
          label.textContent = 'Pratinjau: ' + file.name;
        }
      };
      reader.onerror = function () {
        clearPreview();
        if (label) {
          label.textContent = 'Gagal memuat pratinjau gambar.';
        }
      };
      reader.readAsDataURL(file);
    });
  }

  /* ------------------------------------------------------------------ */
  /* Render teks chat sederhana: **tebal** -> <strong>, sisanya aman      */
  /* ------------------------------------------------------------------ */
  function renderMarkdownText(element) {
    if (!element || element.getAttribute('data-markdown-rendered') === 'true') {
      return;
    }

    var raw = element.textContent || '';
    element.textContent = '';

    raw.split(/(\*\*[^*]+\*\*)/g).forEach(function (part) {
      if (!part) {
        return;
      }
      if (part.length > 4 && part.slice(0, 2) === '**' && part.slice(-2) === '**') {
        var strong = document.createElement('strong');
        strong.textContent = part.slice(2, -2);
        element.appendChild(strong);
      } else {
        element.appendChild(document.createTextNode(part));
      }
    });

    element.setAttribute('data-markdown-rendered', 'true');
  }

  function initMarkdown() {
    var nodes = document.querySelectorAll('[data-markdown]');
    Array.prototype.forEach.call(nodes, renderMarkdownText);
  }

  /* ------------------------------------------------------------------ */
  /* Pembantu tambahan untuk pesan chat                                  */
  /* ------------------------------------------------------------------ */
  function makeMeta(author, timeText) {
    var meta = document.createElement('div');
    meta.className = 'chat-meta';

    var name = document.createElement('span');
    name.className = 'fw-semibold';
    name.textContent = author;

    var time = document.createElement('time');
    time.textContent = timeText || '';

    meta.appendChild(name);
    meta.appendChild(time);
    return meta;
  }

  function makeCitationBlock(citations) {
    var container = document.createElement('div');
    container.className = 'chat-citations mt-3';

    var heading = document.createElement('p');
    heading.className = 'small fw-bold mb-1';
    heading.textContent = 'Sumber:';
    container.appendChild(heading);

    var list = document.createElement('ul');
    list.className = 'list-unstyled small mb-0';

    citations.forEach(function (citation) {
      var item = document.createElement('li');
      item.className = 'mb-1';

      var title = citation.document_title || citation.document || 'Dokumen sumber';
      var url = citation.url || '';
      var label;
      if (/^https?:\/\//i.test(url)) {
        label = document.createElement('a');
        label.href = url;
        label.target = '_blank';
        label.rel = 'noopener noreferrer';
      } else {
        label = document.createElement('span');
      }
      label.textContent = title;
      item.appendChild(label);

      var detail = citation.section ? ' — ' + citation.section : '';
      if (citation.page) {
        detail += ' (hlm. ' + citation.page + ')';
      }
      if (detail) {
        item.appendChild(document.createTextNode(detail));
      }
      list.appendChild(item);
    });

    container.appendChild(list);
    return container;
  }

  function appendChatMessage(container, payload) {
    var row = document.createElement('div');
    row.className = 'chat-row chat-row-assistant';

    var bubble = document.createElement('div');
    bubble.className = 'chat-bubble chat-bubble-assistant';

    bubble.appendChild(makeMeta('Asisten CekLabel', new Date().toLocaleString('id-ID')));

    if (payload.refused) {
      var badge = document.createElement('span');
      badge.className = 'badge text-bg-warning mb-2';
      badge.textContent = 'Jawaban dibatasi';
      bubble.appendChild(badge);
    }

    var text = document.createElement('div');
    text.className = 'chat-text';
    text.textContent = payload.content || 'Maaf, jawaban tidak tersedia.';
    renderMarkdownText(text);
    bubble.appendChild(text);

    if (Array.isArray(payload.citations) && payload.citations.length) {
      bubble.appendChild(makeCitationBlock(payload.citations));
    }

    row.appendChild(bubble);
    container.appendChild(row);
    scrollChatToBottom(container);
  }

  function appendUserMessage(container, message) {
    var row = document.createElement('div');
    row.className = 'chat-row chat-row-user';

    var bubble = document.createElement('div');
    bubble.className = 'chat-bubble chat-bubble-user';
    bubble.appendChild(makeMeta('Kamu', new Date().toLocaleString('id-ID')));

    var text = document.createElement('div');
    text.className = 'chat-text';
    text.textContent = message;
    bubble.appendChild(text);

    row.appendChild(bubble);
    container.appendChild(row);
    scrollChatToBottom(container);
  }

  function scrollChatToBottom(container) {
    if (!container) {
      return;
    }
    container.scrollTop = container.scrollHeight;
    var last = container.lastElementChild;
    if (last && typeof last.scrollIntoView === 'function') {
      last.scrollIntoView({ block: 'nearest' });
    }
  }

  /* ------------------------------------------------------------------ */
  /* Pengiriman pesan chat melalui fetch(JSON)                           */
  /* ------------------------------------------------------------------ */
  function initChat() {
    var form = document.getElementById('chat-form');
    if (!form || !form.getAttribute('data-url')) {
      return;
    }

    var input = document.getElementById('chat-message-input');
    var container = document.getElementById('chat-messages');
    var button = document.getElementById('chat-send-button');
    var status = document.getElementById('chat-status');
    if (!input || !container) {
      return;
    }

    function setStatus(message, isError) {
      if (!status) {
        return;
      }
      status.textContent = message;
      status.classList.toggle('text-danger', Boolean(isError));
    }

    function setBusy(busy) {
      input.disabled = busy;
      if (button) {
        button.disabled = busy;
      }
    }

    form.addEventListener('submit', function (event) {
      event.preventDefault();

      var message = (input.value || '').trim();
      if (!message) {
        setStatus('Tulis pesan terlebih dahulu.', true);
        return;
      }

      var previous = message;
      input.value = '';
      setBusy(true);
      setStatus('Mengirim pesan…', false);
      appendUserMessage(container, message);

      fetch(form.getAttribute('data-url'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
          'X-CSRFToken': getCsrfToken()
        },
        credentials: 'same-origin',
        body: JSON.stringify({ message: message })
      })
        .then(function (response) {
          return response.json().catch(function () {
            return {};
          }).then(function (body) {
            if (!response.ok) {
              throw new Error(body.error || 'Pesan gagal dikirim. Silakan coba lagi.');
            }
            return body;
          });
        })
        .then(function (data) {
          appendChatMessage(container, data || {});
          setStatus('Pesan terkirim.', false);
        })
        .catch(function (error) {
          setStatus(error.message || 'Terjadi kesalahan. Silakan coba lagi.', true);
          var note = document.createElement('div');
          note.className = 'chat-error-note small text-danger';
          note.textContent = error.message || 'Terjadi kesalahan. Silakan coba lagi.';
          container.appendChild(note);
          input.value = previous;
          scrollChatToBottom(container);
        })
        .then(function () {
          setBusy(false);
          input.focus();
        });
    });

    input.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        if (typeof form.requestSubmit === 'function') {
          form.requestSubmit();
        } else {
          form.dispatchEvent(new Event('submit', { cancelable: true }));
        }
      }
    });

    scrollChatToBottom(container);
  }

  /* ------------------------------------------------------------------ */
  /* Grafik Plotly: {traces, layout, message}                             */
  /* ------------------------------------------------------------------ */
  function showChartMessage(element, message) {
    element.textContent = '';
    var paragraph = document.createElement('p');
    paragraph.className = 'chart-empty text-muted small text-center pt-5';
    paragraph.textContent = message || 'Belum ada data untuk grafik ini.';
    element.appendChild(paragraph);
  }

  window.plotChart = function plotChart(elementId, url) {
    var element = document.getElementById(elementId);
    if (!element || !url) {
      return;
    }

    if (typeof window.Plotly === 'undefined') {
      showChartMessage(element, 'Pustaka grafik tidak dapat dimuat. Periksa koneksi internet kamu.');
      return;
    }

    fetch(url, {
      method: 'GET',
      headers: { 'Accept': 'application/json' },
      credentials: 'same-origin'
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error('Data grafik tidak dapat diambil.');
        }
        return response.json();
      })
      .then(function (data) {
        if (!data || data.error) {
          showChartMessage(element, (data && data.error) || 'Data grafik tidak tersedia.');
          return;
        }
        var traces = data.traces || [];
        if (!traces.length) {
          showChartMessage(element, data.message || 'Belum ada data untuk grafik ini.');
          return;
        }
        element.textContent = '';
        window.Plotly.newPlot(element, traces, data.layout || {}, {
          responsive: true,
          displayModeBar: false
        });
      })
      .catch(function (error) {
        showChartMessage(element, error.message || 'Gagal memuat grafik.');
      });
  };

  /* ------------------------------------------------------------------ */
  /* Notifikasi otomatis & konfirmasi submit                              */
  /* ------------------------------------------------------------------ */
  function initAlerts() {
    var alerts = document.querySelectorAll('[data-auto-dismiss]');
    Array.prototype.forEach.call(alerts, function (alert) {
      window.setTimeout(function () {
        if (window.bootstrap && window.bootstrap.Alert) {
          var instance = window.bootstrap.Alert.getOrCreateInstance(alert);
          instance.close();
        } else {
          alert.style.display = 'none';
        }
      }, 6000);
    });
  }

  function initConfirmForms() {
    var forms = document.querySelectorAll('form[data-confirm]');
    Array.prototype.forEach.call(forms, function (form) {
      form.addEventListener('submit', function (event) {
        var message = form.getAttribute('data-confirm') || 'Yakin ingin melanjutkan?';
        if (!window.confirm(message)) {
          event.preventDefault();
        }
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Inisialisasi                                                         */
  /* ------------------------------------------------------------------ */
  function init() {
    initImagePreview();
    initMarkdown();
    initChat();
    initAlerts();
    initConfirmForms();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
