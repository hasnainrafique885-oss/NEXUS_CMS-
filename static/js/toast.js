/* ================================================================
   toast.js  —  NEXus Solution CMS
   Modern Toast Notification System
   ================================================================
   API:
     toast(message, type, duration)
       type    : 'success' | 'error' | 'warning' | 'info'
       duration: ms before auto-dismiss (default 3500, 0 = sticky)

   Shortcuts:
     toast.success(msg, duration?)
     toast.error(msg, duration?)
     toast.warning(msg, duration?)
     toast.info(msg, duration?)

   Confirm dialog:
     toast.confirm(msg, onYes, onNo?, options?)
       options.confirmText  : button label  (default auto-detected)
       options.cancelText   : button label  (default 'Cancel')
       options.danger       : bool          (default auto-detected)

   Replaces all native alert() / confirm() calls project-wide.
   ================================================================ */

(function () {

  // ── Container ─────────────────────────────────────────────────
  function _getContainer() {
    let c = document.getElementById('_toast_container');
    if (!c) {
      c = document.createElement('div');
      c.id = '_toast_container';
      c.style.cssText = [
        'position:fixed',
        'bottom:28px',
        'right:28px',
        'z-index:99999',
        'display:flex',
        'flex-direction:column-reverse',
        'gap:10px',
        'pointer-events:none',
        'max-width:380px',
        'width:calc(100% - 56px)',
      ].join(';');
      document.body.appendChild(c);
    }
    return c;
  }

  // ── Config per type ───────────────────────────────────────────
  const TYPES = {
    success: {
      icon  : `<svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                 <circle cx="10" cy="10" r="9" fill="#059669"/>
                 <path d="M6 10.5l2.8 2.8 5.2-5.6" stroke="#fff" stroke-width="1.8"
                       stroke-linecap="round" stroke-linejoin="round"/>
               </svg>`,
      bar   : '#059669',
      bg    : '#f0fdf4',
      border: '#bbf7d0',
      title : 'Success',
      tcolor: '#065f46',
      mcolor: '#374151',
    },
    error: {
      icon  : `<svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                 <circle cx="10" cy="10" r="9" fill="#dc2626"/>
                 <path d="M7 7l6 6M13 7l-6 6" stroke="#fff" stroke-width="1.8"
                       stroke-linecap="round"/>
               </svg>`,
      bar   : '#dc2626',
      bg    : '#fef2f2',
      border: '#fecaca',
      title : 'Error',
      tcolor: '#991b1b',
      mcolor: '#374151',
    },
    warning: {
      icon  : `<svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                 <circle cx="10" cy="10" r="9" fill="#d97706"/>
                 <path d="M10 6v5" stroke="#fff" stroke-width="2" stroke-linecap="round"/>
                 <circle cx="10" cy="14" r="1" fill="#fff"/>
               </svg>`,
      bar   : '#d97706',
      bg    : '#fffbeb',
      border: '#fde68a',
      title : 'Warning',
      tcolor: '#92400e',
      mcolor: '#374151',
    },
    info: {
      icon  : `<svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                 <circle cx="10" cy="10" r="9" fill="#2563eb"/>
                 <path d="M10 9v5" stroke="#fff" stroke-width="2" stroke-linecap="round"/>
                 <circle cx="10" cy="6.5" r="1" fill="#fff"/>
               </svg>`,
      bar   : '#2563eb',
      bg    : '#eff6ff',
      border: '#bfdbfe',
      title : 'Info',
      tcolor: '#1e40af',
      mcolor: '#374151',
    },
  };

  // ── Keyframe injection (once) ─────────────────────────────────
  function _injectStyles() {
    if (document.getElementById('_toast_styles')) return;
    const s = document.createElement('style');
    s.id = '_toast_styles';
    s.textContent = `
      @keyframes _toastIn {
        from { opacity:0; transform:translateX(32px) scale(.96); }
        to   { opacity:1; transform:translateX(0)    scale(1);   }
      }
      @keyframes _toastOut {
        from { opacity:1; transform:translateX(0)  scale(1);    max-height:160px; margin-bottom:0; }
        to   { opacity:0; transform:translateX(32px) scale(.96); max-height:0;    margin-bottom:-10px; }
      }
      @keyframes _toastBar {
        from { width:100%; }
        to   { width:0%;   }
      }
      @keyframes _confirmIn {
        from { opacity:0; transform:translateX(32px) scale(.94); }
        to   { opacity:1; transform:translateX(0)    scale(1);   }
      }
      ._toast-card {
        pointer-events:all;
        animation: _toastIn .28s cubic-bezier(.16,1,.3,1) forwards;
        font-family:'Plus Jakarta Sans','Segoe UI',sans-serif;
      }
      ._toast-card._toast-hiding {
        animation: _toastOut .25s ease forwards;
      }
      ._toast-confirm-card {
        pointer-events:all;
        animation: _confirmIn .3s cubic-bezier(.16,1,.3,1) forwards;
        font-family:'Plus Jakarta Sans','Segoe UI',sans-serif;
      }
      ._toast-confirm-card._toast-hiding {
        animation: _toastOut .25s ease forwards;
      }
      ._tc-btn {
        border:none;
        cursor:pointer;
        font-family:'Plus Jakarta Sans','Segoe UI',sans-serif;
        font-size:13px;
        font-weight:700;
        padding:9px 20px;
        border-radius:10px;
        letter-spacing:.02em;
        transition:opacity .15s, transform .1s;
      }
      ._tc-btn:hover  { opacity:.88; transform:translateY(-1px); }
      ._tc-btn:active { opacity:1;   transform:translateY(0);    }
    `;
    document.head.appendChild(s);
  }

  // ── Main show function ────────────────────────────────────────
  function showToast(message, type, duration) {
    _injectStyles();
    type     = TYPES[type] ? type : 'info';
    duration = (duration === undefined || duration === null) ? 3500 : duration;

    const cfg  = TYPES[type];
    const card = document.createElement('div');
    card.className = '_toast-card';

    const lines = String(message).split('\n');
    const title = lines[0].replace(/^[✅❌⚠️ℹ️🎉🗑️]+\s*/, '').trim() || cfg.title;
    const extra = lines.slice(1).filter(Boolean);

    const extraHtml = extra.length
      ? `<div style="margin-top:8px;background:#fff;border-radius:8px;padding:8px 10px;
                     border:1px solid ${cfg.border};display:flex;flex-direction:column;gap:4px">
           ${extra.map(l => {
             const [k, ...v] = l.split(':');
             return v.length
               ? `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
                    <span style="font-size:11px;color:#6b7280;font-weight:600">${k.trim()}</span>
                    <span style="font-size:12px;color:#111827;font-weight:700;
                                 background:${cfg.bg};border-radius:5px;padding:1px 8px;
                                 border:1px solid ${cfg.border}">${v.join(':').trim()}</span>
                  </div>`
               : `<div style="font-size:12px;color:#374151">${l}</div>`;
           }).join('')}
         </div>`
      : '';

    card.style.cssText = `
      background     : ${cfg.bg};
      border         : 1.5px solid ${cfg.border};
      border-radius  : 14px;
      padding        : 14px 16px 14px 14px;
      box-shadow     : 0 4px 24px rgba(0,0,0,.10), 0 1px 4px rgba(0,0,0,.06);
      position       : relative;
      overflow       : hidden;
      min-width      : 280px;
    `;

    card.innerHTML = `
      <div style="position:absolute;left:0;top:0;bottom:0;width:4px;
                  background:${cfg.bar};border-radius:14px 0 0 14px"></div>
      <div style="display:flex;align-items:flex-start;gap:12px;padding-left:6px">
        <div style="flex-shrink:0;margin-top:1px">${cfg.icon}</div>
        <div style="flex:1;min-width:0">
          <div style="font-size:13px;font-weight:800;color:${cfg.tcolor};
                      margin-bottom:3px;line-height:1.3">${title}</div>
          ${extra.length === 0 ? '' : extraHtml}
        </div>
        <button onclick="this.parentElement.parentElement._toastDismiss()"
          style="flex-shrink:0;background:none;border:none;cursor:pointer;
                 padding:0;line-height:1;color:#9ca3af;font-size:20px;
                 font-weight:300;margin-top:-2px;font-family:sans-serif"
          aria-label="Dismiss">×</button>
      </div>
      ${duration > 0
        ? `<div style="position:absolute;bottom:0;left:0;height:3px;background:${cfg.bar};
                       opacity:.35;border-radius:0 0 14px 14px;
                       animation:_toastBar ${duration}ms linear forwards;
                       animation-delay:120ms"></div>`
        : ''}
    `;

    let dismissed = false;
    card._toastDismiss = function () {
      if (dismissed) return;
      dismissed = true;
      card.classList.add('_toast-hiding');
      setTimeout(() => card.remove(), 260);
    };

    _getContainer().appendChild(card);
    if (duration > 0) setTimeout(card._toastDismiss, duration);
    return card;
  }

  // ── Public API ────────────────────────────────────────────────
  window.toast = function (msg, type, duration) {
    return showToast(msg, type || 'info', duration);
  };
  window.toast.success = (m, d) => showToast(m, 'success', d);
  window.toast.error   = (m, d) => showToast(m, 'error',   d);
  window.toast.warning = (m, d) => showToast(m, 'warning', d);
  window.toast.info    = (m, d) => showToast(m, 'info',    d);

  // ── Override native alert() globally ─────────────────────────
  window.alert = function (msg) {
    const s = String(msg || '');
    let type = 'info';
    if (/^✅|success|added|updated|created|submitted|scheduled|deleted|done/i.test(s))
      type = 'success';
    else if (/^❌|error|fail|invalid|denied|wrong|cannot|could not/i.test(s))
      type = 'error';
    else if (/^⚠️|warning|warn|please|select|enter|fill|required/i.test(s))
      type = 'warning';
    showToast(s, type);
  };

  // ================================================================
  //  toast.confirm — Modern Confirm Notification Card
  // ================================================================
  //
  //  Usage:
  //    toast.confirm('Delete this student?', () => doDelete());
  //    toast.confirm('Remove plan?', onYes, onNo);
  //    toast.confirm('Are you sure?', onYes, null, { confirmText:'Yes, Remove', danger:true });
  //
  //  Auto-detects danger (red) vs warning (orange) from message keywords.
  //  Auto-picks confirm button label from message keywords.
  // ================================================================
  window.toast.confirm = function (msg, onConfirm, onCancel, options) {
    _injectStyles();

    options = options || {};

    // ── Auto-detect danger vs warning ───────────────────────────
    const msgLow = String(msg).toLowerCase();
    const isDanger = options.danger !== undefined
      ? options.danger
      : /delete|remove|delet|erase|drop|destroy|revoke|revert|wipe/i.test(msgLow);

    // ── Auto-pick confirm button label ───────────────────────────
    let confirmText = options.confirmText;
    if (!confirmText) {
      if (/delete|delet/i.test(msgLow))       confirmText = '🗑️ Yes, Delete';
      else if (/remove/i.test(msgLow))         confirmText = '🗑️ Yes, Remove';
      else if (/revoke/i.test(msgLow))         confirmText = '🔒 Yes, Revoke';
      else if (/revert/i.test(msgLow))         confirmText = '↩️ Yes, Revert';
      else if (/logout|log out/i.test(msgLow)) confirmText = '👋 Yes, Logout';
      else if (/clear/i.test(msgLow))          confirmText = '🧹 Yes, Clear';
      else if (/reset/i.test(msgLow))          confirmText = '🔄 Yes, Reset';
      else if (/submit|confirm/i.test(msgLow)) confirmText = '✅ Yes, Confirm';
      else                                      confirmText = '✅ Yes';
    }

    const cancelText = options.cancelText || 'Cancel';

    // ── Colors ───────────────────────────────────────────────────
    const accentColor  = isDanger ? '#dc2626' : '#d97706';
    const accentLight  = isDanger ? '#fef2f2' : '#fffbeb';
    const accentBorder = isDanger ? '#fecaca' : '#fde68a';
    const accentDark   = isDanger ? '#991b1b' : '#92400e';

    // ── Icon ─────────────────────────────────────────────────────
    const icon = isDanger
      ? `<div style="width:42px;height:42px;border-radius:12px;background:#fef2f2;
                     border:1.5px solid #fecaca;display:flex;align-items:center;
                     justify-content:center;flex-shrink:0;font-size:20px">🗑️</div>`
      : `<div style="width:42px;height:42px;border-radius:12px;background:#fffbeb;
                     border:1.5px solid #fde68a;display:flex;align-items:center;
                     justify-content:center;flex-shrink:0;font-size:20px">⚠️</div>`;

    // ── Card ─────────────────────────────────────────────────────
    const card = document.createElement('div');
    card.className = '_toast-confirm-card';
    card.style.cssText = `
      background   : #ffffff;
      border       : 1.5px solid ${accentBorder};
      border-radius: 16px;
      padding      : 18px 18px 16px;
      box-shadow   : 0 8px 32px rgba(0,0,0,.13), 0 1px 4px rgba(0,0,0,.07);
      position     : relative;
      overflow     : hidden;
      min-width    : 290px;
    `;

    card.innerHTML = `
      <!-- left accent bar -->
      <div style="position:absolute;left:0;top:0;bottom:0;width:4px;
                  background:${accentColor};border-radius:16px 0 0 16px"></div>

      <!-- header row -->
      <div style="display:flex;align-items:flex-start;gap:13px;padding-left:6px;margin-bottom:16px">
        ${icon}
        <div style="flex:1;min-width:0">
          <div style="font-size:11px;font-weight:800;color:${accentDark};
                      text-transform:uppercase;letter-spacing:.07em;margin-bottom:5px">
            ${isDanger ? 'Confirm Action' : 'Are you sure?'}
          </div>
          <div style="font-size:13px;font-weight:700;color:#111827;line-height:1.55">
            ${msg}
          </div>
        </div>
      </div>

      <!-- divider -->
      <div style="height:1px;background:${accentBorder};margin:0 0 14px;border-radius:99px"></div>

      <!-- action buttons -->
      <div style="display:flex;justify-content:flex-end;gap:9px;padding-left:6px">
        <button class="_tc-btn" id="_tc_cancel"
          style="background:#f3f4f6;color:#374151;border:1.5px solid #e5e7eb">
          ${cancelText}
        </button>
        <button class="_tc-btn" id="_tc_confirm"
          style="background:${accentColor};color:#fff;
                 box-shadow:0 2px 8px ${accentColor}55">
          ${confirmText}
        </button>
      </div>
    `;

    let dismissed = false;
    function _close() {
      if (dismissed) return;
      dismissed = true;
      card.classList.add('_toast-hiding');
      setTimeout(() => card.remove(), 260);
    }

    card.querySelector('#_tc_cancel').onclick  = () => { _close(); if (onCancel)  onCancel();  };
    card.querySelector('#_tc_confirm').onclick = () => { _close(); if (onConfirm) onConfirm(); };

    _getContainer().appendChild(card);
    return card;
  };

  // ── Override native confirm() ─────────────────────────────────
  // Callers that use the modern UI should call: toast.confirm(msg, cb)
  // Remaining synchronous confirm() calls fall back to native.
  window._nativeConfirm = window.confirm;
  window.confirm = function (msg) {
    return window._nativeConfirm(msg);
  };

})();