/** Links to a per-run diagnostics ZIP; never build URLs from unvalidated ids. */
export const DIAGNOSTIC_ID_RE = /^[0-9a-f]{16}$/;

export function isDiagnosticId(value: unknown): value is string {
  return typeof value === "string" && DIAGNOSTIC_ID_RE.test(value);
}

/** Empty string means the row has no downloadable bundle (old records/malformed ids). */
export function diagnosticDownloadUrl(value: unknown): string {
  return isDiagnosticId(value) ? `/api/diagnostics/${value}.zip` : "";
}

export function diagnosticDownloadName(value: unknown): string {
  return isDiagnosticId(value) ? `phone-remote-diag-${value}.zip` : "";
}
