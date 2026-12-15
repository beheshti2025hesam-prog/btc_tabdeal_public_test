import test from "node:test";
import assert from "node:assert/strict";
import { normalizeApprovedServerOrigin } from "./url-policy.mjs";

const host = "hes-app.tail27d155.ts.net";

test("accepts the approved host on standard HTTPS", () => {
  assert.equal(normalizeApprovedServerOrigin("https://" + host), "https://" + host);
  assert.equal(normalizeApprovedServerOrigin("https://" + host + ":443/"), "https://" + host);
});

test("accepts the approved Funnel HTTPS port", () => {
  assert.equal(normalizeApprovedServerOrigin("https://" + host + ":8443"), "https://" + host + ":8443");
});

test("rejects unapproved hosts and DNS aliases", () => {
  for (const value of [
    "https://attacker.example",
    "https://hes-app.tail27d155.ts.net.evil.example",
    "https://hes-app.tail27d155.ts.net.",
  ]) assert.throws(() => normalizeApprovedServerOrigin(value));
});

test("rejects unsafe schemes, ports, credentials and URL components", () => {
  for (const value of [
    "http://" + host,
    "https://" + host + ":9443",
    "https://user:pass@" + host,
    "https://" + host + "/dashboard",
    "https://" + host + "/?token=secret",
    "https://" + host + "/#fragment",
  ]) assert.throws(() => normalizeApprovedServerOrigin(value));
});
