const isLocalHost =
  window.location.hostname === "127.0.0.1" ||
  window.location.hostname === "localhost";

window.FINTRACK_API_BASE = isLocalHost ? "" : "https://ai-fin-6pmu.onrender.com";
