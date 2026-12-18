import assert from "node:assert/strict";
import test from "node:test";

async function language(search, consent, stored) {
  globalThis.location = { search };
  globalThis.localStorage = {
    getItem(key) {
      if (key === "investment.cookieConsent") return consent;
      return key === "investment.language" ? stored : null;
    },
  };
  const key = new URLSearchParams({ search, consent, stored });
  return import("../static/language.js?" + key);
}

test("English is the default and necessary cookies leave preferences unused", async () => {
  const ui = await language("", "necessary", "zh");
  assert.equal(ui.locale, "en-GB");
  assert.equal(ui.uiText("Sign in"), "Sign in");
  assert.match(ui.languageButton(), /中文/);
});

test("explicit language wins over saved settings", async () => {
  assert.equal((await language("", "all", "zh")).locale, "zh-CN");
  assert.equal((await language("?lang=en", "all", "zh")).locale, "en-GB");
  const ui = await language("?lang=zh", "necessary", null);
  assert.equal(ui.locale, "zh-CN");
  assert.equal(ui.uiText("Skip to main content"), "跳至主要内容");
  assert.match(ui.languageButton(), /English/);
  assert.equal(ui.uiText("unknown raw label"), "unknown raw label");
});
