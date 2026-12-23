import test from "node:test";
import assert from "node:assert/strict";
import { diagnosticDownloadName, diagnosticDownloadUrl, isDiagnosticId } from "../src/lib/diagnostics.ts";

test("well-formed diagnostics ids get a same-origin download URL and filename", () => {
  const id = "0123456789abcdef";
  assert.equal(isDiagnosticId(id), true);
  assert.equal(diagnosticDownloadUrl(id), "/api/diagnostics/0123456789abcdef.zip");
  assert.equal(diagnosticDownloadName(id), "phone-remote-diag-0123456789abcdef.zip");
});

test("old records without an id render no download link", () => {
  for (const id of [undefined, null, "", "not-a-bundle"]) {
    assert.equal(isDiagnosticId(id), false);
    assert.equal(diagnosticDownloadUrl(id), "");
    assert.equal(diagnosticDownloadName(id), "");
  }
});

test("malformed ids never reach the href or download attribute", () => {
  for (const id of [
    "0123456789ABCDEF", "0123456789abcde", "0123456789abcdef0",
    "../0123456789abcdef", "0123456789abcdef/../../x", "0123456789abcdef%2F",
    " 0123456789abcdef", "0123456789abcdef ", "0123456789abcdeg", 123, {}, ["0123456789abcdef"],
  ]) {
    assert.equal(isDiagnosticId(id), false);
    assert.equal(diagnosticDownloadUrl(id), "");
    assert.equal(diagnosticDownloadName(id), "");
  }
});
