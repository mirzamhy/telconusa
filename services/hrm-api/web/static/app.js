// Perilaku di browser: tema, sidebar, laci HP, Ctrl K, toast, tombol sibuk.
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const simpan = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* mode privat */ } };
  const baca = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const app = $('#app');

  // ---------- Tema ----------
  const MATAHARI = '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6 6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>';
  const BULAN = '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>';
  const ikonTema = () => { const s = $('[data-aksi="tema"] svg'); if (s) s.innerHTML = document.documentElement.dataset.theme === 'dark' ? MATAHARI : BULAN; };
  function tema() {
    const r = document.documentElement;
    r.dataset.theme = r.dataset.theme === 'dark' ? '' : 'dark';
    simpan('hrm-tema', r.dataset.theme);
    ikonTema();
  }

  // ---------- Sidebar ----------
  if (app && baca('hrm-ciut') === '1') app.classList.add('ciut');
  const tertutup = new Set(JSON.parse(baca('hrm-grup-tutup') || '[]'));
  $$('.grp').forEach(g => {
    if (tertutup.has(g.dataset.grup)) { g.classList.add('tutup'); $('.grp-h', g).setAttribute('aria-expanded', 'false'); }
  });
  function ciut() { app.classList.toggle('ciut'); simpan('hrm-ciut', app.classList.contains('ciut') ? '1' : '0'); }
  function grup(btn) {
    const g = btn.closest('.grp');
    const t = g.classList.toggle('tutup');
    btn.setAttribute('aria-expanded', String(!t));
    t ? tertutup.add(g.dataset.grup) : tertutup.delete(g.dataset.grup);
    simpan('hrm-grup-tutup', JSON.stringify([...tertutup]));
  }
  const laci = buka => app && app.classList.toggle('laci', buka);

  // ---------- Toast ----------
  function toast(teks) {
    const w = $('#toasts'); if (!w) return;
    const t = document.createElement('div'); t.className = 'toast'; t.textContent = teks;
    w.append(t); setTimeout(() => t.remove(), 3500);
  }
  const flash = $('#toasts')?.dataset.flash; if (flash) toast(flash);

  // ---------- Ctrl K ----------
  const dlg = $('#cmdk'), q = $('#cmdq'), res = $('#cmdres');
  const data = JSON.parse($('#data-menu')?.textContent || '[]');
  let pil = 0, opsi = [];
  function gambar() {
    res.innerHTML = opsi.length
      ? '<h3>Halaman</h3>' + opsi.map((m, i) => `<a class="opt" role="option" href="${m.url}" aria-selected="${i === pil}" data-i="${i}">${m.ikon}${m.label}</a>`).join('')
      : '<div class="empty netral"><b>Tidak ada hasil</b><span>Coba nama halaman lain.</span></div>';
  }
  function isi() { const k = q.value.toLowerCase().trim(); opsi = data.filter(m => m.label.toLowerCase().includes(k)); pil = 0; gambar(); }
  function bukaCmd() { if (!dlg) return; q.value = ''; isi(); dlg.showModal(); q.focus(); }
  if (dlg) {
    q.addEventListener('input', isi);
    q.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown') { e.preventDefault(); pil = Math.min(pil + 1, opsi.length - 1); gambar(); }
      if (e.key === 'ArrowUp') { e.preventDefault(); pil = Math.max(pil - 1, 0); gambar(); }
      if (e.key === 'Enter' && opsi[pil]) { e.preventDefault(); location.href = opsi[pil].url; }
    });
    res.addEventListener('mousemove', e => { const a = e.target.closest('[data-i]'); if (a && +a.dataset.i !== pil) { pil = +a.dataset.i; gambar(); } });
    dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
  }

  // ---------- Klik dan keyboard ----------
  const AKSI = { tema, ciut, cari: bukaCmd, laci: () => laci(true), 'tutup-laci': () => laci(false) };
  document.addEventListener('click', e => {
    const a = e.target.closest('[data-aksi]');
    if (a) { a.dataset.aksi === 'grup' ? grup(a) : AKSI[a.dataset.aksi]?.(); }
    const d = e.target.closest('[data-isi-username]');
    if (d) {
      $('#u').value = d.dataset.isiUsername;
      if (d.dataset.isiPassword) { $('#pw').value = d.dataset.isiPassword; d.form.requestSubmit(); }
      else $('#pw').focus();
    }
  });
  document.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && dlg) { e.preventDefault(); bukaCmd(); }
    if (e.key === '[' && app && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) ciut();
  });
  document.addEventListener('submit', e => {
    if (!e.target.matches('[data-sibuk]')) return;
    const b = e.submitter || $('button:not([type=button])', e.target);
    if (b) b.setAttribute('aria-busy', 'true');
  });
  addEventListener('scroll', () => $('#top')?.classList.toggle('scrolled', scrollY > 4), { passive: true });
  ikonTema();
})();
