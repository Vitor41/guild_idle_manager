import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const main = await readFile(new URL("../../app/static/js/main.js", import.meta.url), "utf8");
const statusFunction = main.match(/^async function refreshNavigationWorkIndicators\([\s\S]*?^\}/m)?.[0];
assert.ok(statusFunction, "navigation status refresh function is present");

function makeLink(menu = "regional_events") {
  let indicator = {
    dataset: { state: "ready" },
    remove() { indicator = null; },
  };
  const attributes = new Map([["aria-label", "Old stale ready status"]]);
  return {
    dataset: { navWorkMenu: menu, navWorkLabel: menu === "regional" ? "Vigília Regional" : "Eventos Regionais", workState: "ready" },
    title: "Old stale ready status",
    querySelector(selector) { return selector === ".nav-work-indicator" ? indicator : null; },
    append(node) { indicator = node; },
    removeAttribute(name) {
      if (name === "data-work-state") delete this.dataset.workState;
      else attributes.delete(name);
      if (name === "title") this.title = "";
    },
    setAttribute(name, value) { attributes.set(name, value); },
    getAttribute(name) { return attributes.get(name) ?? null; },
    get indicator() { return indicator; },
  };
}

function setup(response, { workActive, workReady, workBlocked, workReviewToken, path = "/updates", menu = "regional_events", onRefresh = () => {} } = {}) {
  const link = makeLink(menu);
  if (workActive !== undefined) link.dataset.workActive = String(workActive);
  if (workReady !== undefined) link.dataset.workReady = String(workReady);
  if (workBlocked !== undefined) link.dataset.workBlocked = String(workBlocked);
  if (workReviewToken !== undefined) link.dataset.workReviewToken = workReviewToken;
  const context = vm.createContext({
    AbortController,
    Number,
    document: {
      body: { dataset: { route: path } },
      querySelector: () => null,
      querySelectorAll: () => [link],
      createElement: () => ({ dataset: {}, setAttribute(name, value) { this[name] = value; }, remove() {} }),
    },
    fetch: async () => response,
    window: {
      location: { pathname: path },
      refreshRegionalEventsPageFromServer: onRefresh,
    },
    navigationWorkStatusRequest: null,
    navigationWorkStatusController: null,
  });
  vm.runInContext(statusFunction, context, { filename: "navigation-work-status.js" });
  return { context, link };
}

test("failed or incomplete polling clears stale green and reports unavailable status", async () => {
  for (const response of [
    { ok: false },
    { ok: true, json: async () => ({ menus: {} }) },
    { ok: true, json: async () => ({ menus: { regional_events: { active: 0, ready: 0 } } }) },
  ]) {
    const { context, link } = setup(response);
    await context.refreshNavigationWorkIndicators();
    assert.equal(link.dataset.workState, "unknown");
    assert.equal(link.indicator?.dataset.state, "unknown");
    assert.equal(link.getAttribute("aria-label"), "Eventos Regionais: status indisponível");
    assert.equal(link.title, "Eventos Regionais: status indisponível");
  }
});

test("a confirmed portal status transition refreshes the visible central event cards", async () => {
  let refreshes = 0;
  const { context, link } = setup({
    ok: true,
    json: async () => ({ menus: { regional_events: { active: 0, ready: 1, state: "ready", label: "Eventos Regionais: 1 evento pronto para ação", review_token: "rev-1" } } }),
  }, { workActive: 1, workReady: 0, path: "/regional/events", onRefresh() {
    refreshes += 1;
    return Promise.resolve(true);
  } });

  await context.refreshNavigationWorkIndicators();
  await Promise.resolve();

  assert.equal(link.dataset.workActive, "0");
  assert.equal(link.dataset.workReady, "1");
  assert.equal(refreshes, 1);
});

test("a failed status request does not refresh cards or infer a completed result", async () => {
  let refreshes = 0;
  const { context, link } = setup({ ok: false }, {
    workActive: 1, workReady: 0, path: "/regional/events", onRefresh() { refreshes += 1; },
  });

  await context.refreshNavigationWorkIndicators();

  assert.equal(refreshes, 0);
  assert.equal(link.dataset.workState, "unknown");
  assert.equal(link.dataset.workReady, "0");
});

test("a failed page refresh keeps counts eligible for retry on the next poll", async () => {
  const { context, link } = setup({
    ok: true,
    json: async () => ({ menus: { regional_events: { active: 0, ready: 1, state: "ready", label: "Eventos Regionais: 1 evento pronto para ação", review_token: "rev-1" } } }),
  }, { workActive: 1, workReady: 0, path: "/regional/events", onRefresh() { return Promise.resolve(false); } });

  await context.refreshNavigationWorkIndicators();
  await Promise.resolve();

  assert.equal(link.dataset.workActive, "1");
  assert.equal(link.dataset.workReady, "0");
});

test("a complete zero result clears the unavailable marker instead of treating absent data as zero", async () => {
  const { context, link } = setup({
    ok: true,
    json: async () => ({ menus: { regional_events: { active: 0, ready: 0, state: "none", label: "Eventos Regionais", review_token: "rev-1" } } }),
  });
  await context.refreshNavigationWorkIndicators();
  assert.equal(link.dataset.workState, undefined);
  assert.equal(link.indicator, null);
  assert.equal(link.getAttribute("aria-label"), null);
  assert.equal(link.title, "");
});

test("an event review-token change refreshes the central even when counts stay equal", async () => {
  let refreshes = 0;
  const { context, link } = setup({
    ok: true,
    json: async () => ({ menus: { regional_events: {
      active: 0, ready: 0, state: "none", label: "Eventos Regionais", review_token: "rev-2",
    } } }),
  }, { workActive: 0, workReady: 0, workReviewToken: "rev-1", path: "/regional/events", onRefresh() {
    refreshes += 1;
    return Promise.resolve(true);
  } });

  await context.refreshNavigationWorkIndicators();
  await Promise.resolve();

  assert.equal(refreshes, 1);
  assert.equal(link.dataset.workReviewToken, "rev-2");
});

test("an unchanged event review-token does not request another page", async () => {
  let refreshes = 0;
  const { context } = setup({
    ok: true,
    json: async () => ({ menus: { regional_events: {
      active: 0, ready: 0, state: "none", label: "Eventos Regionais", review_token: "rev-1",
    } } }),
  }, { workActive: 0, workReady: 0, workReviewToken: "rev-1", path: "/regional/events", onRefresh() {
    refreshes += 1;
    return Promise.resolve(true);
  } });

  await context.refreshNavigationWorkIndicators();

  assert.equal(refreshes, 0);
});

test("a failed event-page refresh rolls back the token for retry on the next poll", async () => {
  let attempts = 0;
  const response = {
    ok: true,
    json: async () => ({ menus: { regional_events: {
      active: 0, ready: 0, state: "none", label: "Eventos Regionais", review_token: "rev-2",
    } } }),
  };
  const { context, link } = setup(response, {
    workActive: 0, workReady: 0, workReviewToken: "rev-1", path: "/regional/events", onRefresh() {
      attempts += 1;
      return Promise.resolve(false);
    },
  });

  await context.refreshNavigationWorkIndicators();
  await Promise.resolve();
  assert.equal(link.dataset.workReviewToken, "rev-1");
  await context.refreshNavigationWorkIndicators();
  await Promise.resolve();

  assert.equal(attempts, 2);
  assert.equal(link.dataset.workReviewToken, "rev-1");
});

test("completed preparation with an unavailable team is reported as blocked, not ready", async () => {
  const { context, link } = setup({
    ok: true,
    json: async () => ({ menus: { regional: {
      active: 0, ready: 0, blocked: 1, state: "blocked",
      label: "Vigília Regional: 1 preparo concluído; início indisponível",
    } } }),
  }, { menu: "regional" });

  await context.refreshNavigationWorkIndicators();

  assert.equal(link.dataset.workState, "blocked");
  assert.equal(link.indicator.dataset.state, "blocked");
  assert.equal(link.getAttribute("aria-label"), "Vigília Regional: 1 preparo concluído; início indisponível");
});
