"use client";

// ngrok gratis membalas request dari browser dengan halaman peringatan (ERR_NGROK_6024), bukan JSON,
// kecuali ada header ngrok-skip-browser-warning. Modul lain (HRM, CRM, SCM, Finance) bisa dibuka lewat
// ngrok, jadi setiap fetch dari browser ke domain ngrok diberi header itu. Dipasang saat modul ini dimuat,
// sebelum komponen halaman sempat memanggil fetch.
const DOMAIN_NGROK = /\.ngrok(-free)?\.(app|dev|io)$/;

function urlDari(input: RequestInfo | URL): URL | null {
  try {
    const href = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    return new URL(href, window.location.href);
  } catch {
    return null;
  }
}

if (typeof window !== "undefined" && !(window as unknown as { __fetchNgrok?: boolean }).__fetchNgrok) {
  (window as unknown as { __fetchNgrok?: boolean }).__fetchNgrok = true;
  const fetchAsli = window.fetch.bind(window);
  window.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
    const url = urlDari(input);
    if (!url || !DOMAIN_NGROK.test(url.hostname)) return fetchAsli(input, init);
    const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
    headers.set("ngrok-skip-browser-warning", "1");
    return fetchAsli(input, { ...init, headers });
  }) as typeof fetch;
}

export default function NgrokFetch() {
  return null;
}
