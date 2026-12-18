export const APPROVED_HES_HOST = "hes-app.tail27d155.ts.net";

export function normalizeApprovedServerOrigin(raw) {
  let parsed;
  try {
    parsed = new URL(String(raw).trim());
  } catch {
    throw new Error("Enter a valid HES HTTPS address.");
  }
  if (
    parsed.protocol !== "https:" ||
    parsed.hostname.toLowerCase() !== APPROVED_HES_HOST ||
    parsed.username ||
    parsed.password ||
    parsed.search ||
    parsed.hash ||
    (parsed.pathname !== "/" && parsed.pathname !== "") ||
    (parsed.port && parsed.port !== "8443")
  ) {
    throw new Error("Use only the approved HES HTTPS origin on port 443 or 8443, without credentials, path or query.");
  }
  return parsed.origin;
}
