// Backend origin for the API. Empty in local dev (Vite proxies /api to the backend).
// On Vercel set VITE_API_BASE to the public HTTPS URL of the backend, for example https://api.example.com
// (no trailing slash). The backend must list the Vercel origin in CORS_ORIGINS.
export const API_BASE: string = (import.meta.env.VITE_API_BASE ?? "").replace(/\/+$/, "");
