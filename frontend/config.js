const host = window.location.hostname || "";
const isStaticVercelHost = host.endsWith(".vercel.app");

// On static Vercel hosting, forward API calls to the Render backend;
// on localhost or self-hosted EC2 (same-origin SPA + FastAPI), use "".
window.FINTRACK_API_BASE = isStaticVercelHost ? "https://ai-fin-6pmu.onrender.com" : "";
