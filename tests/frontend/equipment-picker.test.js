import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const pickerSource = await readFile(new URL("../../app/static/js/equipment-details.js", import.meta.url), "utf8");
const mainSource = await readFile(new URL("../../app/static/js/main.js", import.meta.url), "utf8");

function mountPicker({ requiresReplacement = true } = {}) {
  const makeElement = (name, attributes = []) => {
    const listeners = new Map();
    const attributesMap = new Map(attributes);
    return {
      name,
      id: "",
      dataset: {},
      listeners,
      attributes: attributesMap,
      options: [],
      hidden: false,
      disabled: false,
      required: false,
      checked: false,
      value: "",
      textContent: "",
      open: false,
      children: [],
      addEventListener(type, handler) {
        const callbacks = listeners.get(type) || [];
        callbacks.push(handler);
        listeners.set(type, callbacks);
      },
      dispatch(type, event = {}) {
        const dispatched = {
          target: this,
          currentTarget: this,
          defaultPrevented: false,
          preventDefault() { this.defaultPrevented = true; },
          ...event,
        };
        for (const handler of listeners.get(type) || []) handler(dispatched);
        return dispatched;
      },
      matches(selector) {
        if (selector === "[data-equipment-picker]") return this.dataset.equipmentPicker === "true";
        if (selector === "[data-equipment-item]") return this.dataset.equipmentItem === "true";
        return false;
      },
      focus() { document.activeElement = this; },
      setAttribute(name, value) { attributesMap.set(name, value); },
      getAttribute(name) { return attributesMap.get(name) ?? null; },
      removeAttribute(name) { attributesMap.delete(name); },
      replaceChildren(...children) { this.children = children; },
      querySelector(selector) {
        return selector === "a[href]" ? this.children.find((child) => child.href) || null : null;
      },
    };
  };

  const document = {
    activeElement: null,
    createElement(tagName) {
      return { tagName: tagName.toUpperCase(), focus() { document.activeElement = this; } };
    },
    createTextNode(textContent) { return { textContent }; },
  };
  const opener = makeElement("opener");
  const dialog = makeElement("dialog");
  dialog.id = "equipment-picker-mercenary-7";
  dialog.dataset.equipmentPicker = "true";
  dialog.showModal = function showModal() { this.open = true; this.showCount = (this.showCount || 0) + 1; };
  dialog.close = function close() { this.open = false; this.dispatch("close"); };
  const form = makeElement("form");
  const pickerBody = makeElement("picker-body");
  const options = makeElement("options");
  const review = makeElement("review");
  const reviewTitle = makeElement("review-title");
  const reviewButton = makeElement("review-button");
  reviewButton.dataset.reviewButton = "true";
  const backButton = makeElement("back-button");
  const confirmButton = makeElement("confirm-button");
  const replacementField = makeElement("replacement-field");
  const replacementSelect = makeElement("replacement-select");
  const itemOutput = makeElement("item-output");
  const slotOutput = makeElement("slot-output");
  const autoReplacement = makeElement("auto-replacement");
  const oldItemOutput = makeElement("old-item-output");
  const note = makeElement("note");
  [pickerBody].forEach((element) => { element.parentElement = dialog; });
  [options, review, note].forEach((element) => { element.parentElement = pickerBody; });
  const radio = makeElement("radio");
  radio.value = "44";
  radio.checked = true;
  radio.dataset.equipmentItem = "true";
  radio.dataset.instanceName = "Anel reforçado +2";
  radio.dataset.slotLabel = "Anel";
  radio.dataset.rarityLabel = "Raro";
  radio.dataset.requiredLevel = "7";
  radio.dataset.occupiedCount = "2";
  radio.dataset.slotCapacity = "2";
  radio.dataset.replacementRequired = String(requiresReplacement);
  radio.dataset.replacementCandidateIds = requiresReplacement ? "[12,13]" : "[]";
  radio.dataset.autoReplacementItemId = "";
  const alternateRadio = makeElement("alternate-radio");
  alternateRadio.value = "45";
  alternateRadio.dataset.equipmentItem = "true";
  alternateRadio.dataset.instanceName = "Espada reforçada";
  alternateRadio.dataset.slotLabel = "Mão principal";
  alternateRadio.dataset.rarityLabel = "Épico";
  alternateRadio.dataset.requiredLevel = "8";
  alternateRadio.dataset.occupiedCount = "0";
  alternateRadio.dataset.slotCapacity = "1";
  alternateRadio.dataset.replacementRequired = "false";
  alternateRadio.dataset.replacementCandidateIds = "[]";
  alternateRadio.dataset.autoReplacementItemId = "";
  const closeButtonA = makeElement("close-a");
  const closeButtonB = makeElement("close-b");
  const placeholder = { value: "", hidden: false, disabled: false };
  const candidateA = { value: "12", hidden: false, disabled: false };
  const candidateB = { value: "13", hidden: false, disabled: false };
  replacementSelect.options = [placeholder, candidateA, candidateB];
  replacementSelect.value = "";

  const formSelectors = new Map([
    ["[data-equipment-picker-options]", options],
    ["[data-equipment-picker-review]", review],
    ["[data-equipment-picker-review-button]", reviewButton],
    ["[data-equipment-picker-back]", backButton],
    ["[data-equipment-picker-confirm]", confirmButton],
    ["[data-equipment-replacement-field]", replacementField],
    ["[data-equipment-swap-replacement]", replacementSelect],
    ["[data-equipment-review-item]", itemOutput],
    ["[data-equipment-review-slot]", slotOutput],
    ["[data-equipment-auto-replacement]", autoReplacement],
    ["[data-equipment-review-old]", oldItemOutput],
    ["[data-equipment-picker-note]", note],
  ]);
  review.querySelector = (selector) => selector === "h3" ? reviewTitle : null;
  form.querySelector = (selector) => selector === "[data-equipment-picker-form]" ? null : formSelectors.get(selector) || null;
  form.querySelectorAll = (selector) => {
    if (selector === "[data-equipment-item]") return [radio, alternateRadio];
    if (selector === "[data-equipment-picker-close]") return [closeButtonA, closeButtonB];
    return [];
  };
  dialog.querySelector = (selector) => selector === "[data-equipment-picker-form]" ? form : null;
  document.querySelector = (selector) => selector === `[aria-controls="${dialog.id}"][data-equipment-picker-open]` ? opener : null;
  document.querySelectorAll = (selector) => selector === "[data-equipment-picker]" ? [dialog] : [];

  const window = {
    innerWidth: 1200,
    innerHeight: 900,
    addEventListener() {},
    setTimeout(callback) { callback(); return 1; },
    clearTimeout() {},
    matchMedia() { return { matches: false }; },
  };
  vm.runInNewContext(pickerSource, { document, window });
  return {
    document, window, opener, dialog, form, options, review, reviewTitle, reviewButton,
    pickerBody, backButton, confirmButton, replacementField, replacementSelect, note, radio,
    alternateRadio, candidateA, candidateB, closeButtonA, closeButtonB,
    isVisible(element) {
      if (!dialog.open) return false;
      for (let current = element; current; current = current.parentElement) {
        if (current.hidden) return false;
      }
      return true;
    },
  };
}

test("equipment choice requires a review and explicit double-slot replacement before one POST", () => {
  const ui = mountPicker();

  ui.opener.dispatch("click");
  assert.equal(ui.dialog.open, true);
  assert.equal(ui.dialog.showCount, 1);
  assert.equal(ui.document.activeElement, ui.radio);

  const earlySubmit = ui.form.dispatch("submit");
  assert.equal(earlySubmit.defaultPrevented, true);
  assert.equal(ui.confirmButton.disabled, true);

  ui.reviewButton.dispatch("click");
  assert.equal(ui.options.hidden, false);
  assert.equal(ui.review.hidden, false);
  assert.equal(ui.form.dataset.reviewing, "true");
  assert.match(ui.form.querySelector("[data-equipment-review-slot]").textContent, /ocupação 2\/2/);
  assert.equal(ui.reviewButton.hidden, true);
  assert.equal(ui.confirmButton.hidden, false);
  assert.equal(ui.replacementField.hidden, false);
  assert.equal(ui.replacementSelect.required, true);
  assert.equal(ui.confirmButton.disabled, true);
  assert.equal(ui.candidateA.disabled, false);
  assert.equal(ui.candidateB.disabled, false);

  ui.replacementSelect.value = "12";
  ui.replacementSelect.dispatch("change");
  assert.equal(ui.confirmButton.disabled, false);
  assert.match(ui.confirmButton.textContent, /Substituir/);

  const implicitSubmit = ui.form.dispatch("submit", { submitter: null });
  assert.equal(implicitSubmit.defaultPrevented, true);

  const submitted = ui.form.dispatch("submit", { submitter: ui.confirmButton });
  assert.equal(submitted.defaultPrevented, false);
  assert.equal(ui.confirmButton.disabled, true);
  assert.equal(ui.confirmButton.textContent, "Substituindo…");
  const duplicate = ui.form.dispatch("submit", { submitter: ui.confirmButton });
  assert.equal(duplicate.defaultPrevented, true);
});

test("partial initialization is idempotent and cancel restores the opener without submitting", () => {
  const ui = mountPicker({ requiresReplacement: false });
  ui.window.initializeEquipmentPicker({ querySelectorAll: () => [ui.dialog] });
  ui.window.initializeEquipmentPicker({ querySelectorAll: () => [ui.dialog] });
  assert.equal(ui.opener.listeners.get("click").length, 1);

  ui.opener.dispatch("click");
  assert.equal(ui.dialog.showCount, 1);
  ui.reviewButton.dispatch("click");
  assert.equal(ui.confirmButton.disabled, false);
  ui.closeButtonA.dispatch("click");
  assert.equal(ui.dialog.open, false);
  assert.equal(ui.document.activeElement, ui.opener);
  assert.equal(ui.form.listeners.get("submit").length, 1);

  assert.match(mainSource, /window\.initializeEquipmentPicker\?\.\(currentMain\);/);
});

test("successful equipment result receives focus once after direct or partial navigation", () => {
  const ui = mountPicker();
  let focusCount = 0;
  const result = { focus(options) { assert.equal(options.preventScroll, true); focusCount += 1; } };
  const root = {
    querySelector(selector) { return selector === "[data-equipment-action-result]" ? result : null; },
    querySelectorAll() { return []; },
  };

  ui.window.initializeEquipmentPicker(root);
  ui.window.initializeEquipmentPicker(root);
  assert.equal(focusCount, 1);
});

test("uncertain equipment recovery link survives selection changes and closing/reopening the picker", () => {
  const ui = mountPicker();
  const lockFunction = mainSource.match(/^function lockEquipmentPickerUntilReload\([\s\S]*?^\}/m)?.[0];
  assert.ok(lockFunction, "main.js recovery lock helper is present");

  ui.opener.dispatch("click");
  ui.reviewButton.dispatch("click");
  ui.replacementSelect.value = "12";
  ui.replacementSelect.dispatch("change");
  const firstSubmit = ui.form.dispatch("submit", { submitter: ui.confirmButton });
  assert.equal(firstSubmit.defaultPrevented, false);
  assert.equal(ui.confirmButton.disabled, true);

  const recoveryContext = vm.createContext({
    URL,
    window: { location: { origin: "http://localhost" } },
    document: ui.document,
  });
  vm.runInContext(lockFunction, recoveryContext, { filename: "equipment-lock.js" });
  recoveryContext.lockEquipmentPickerUntilReload(ui.form, "http://localhost/mercenaries/77");
  const recoveryLink = ui.note.querySelector("a[href]");
  assert.ok(recoveryLink);
  assert.equal(ui.note.parentElement, ui.pickerBody);
  assert.equal(ui.form.dataset.equipmentSyncRequired, "true");
  assert.equal(recoveryLink.href, "http://localhost/mercenaries/77?equipment_sync=1");
  assert.equal(ui.isVisible(ui.note), true);

  ui.backButton.dispatch("click");
  assert.equal(ui.review.hidden, true);
  assert.equal(ui.isVisible(ui.note), true);

  ui.radio.checked = false;
  ui.alternateRadio.checked = true;
  ui.alternateRadio.dispatch("change");
  assert.equal(ui.note.hidden, false);
  assert.equal(ui.note.getAttribute("role"), "alert");
  assert.equal(ui.note.querySelector("a[href]"), recoveryLink);
  assert.equal(ui.isVisible(ui.note), true);
  assert.equal(ui.confirmButton.disabled, true);
  assert.equal(ui.confirmButton.textContent, "Atualize o estado antes de confirmar");
  assert.equal(ui.form.dispatch("submit", { submitter: ui.confirmButton }).defaultPrevented, true);

  ui.reviewButton.dispatch("click");
  assert.equal(ui.review.hidden, false);
  assert.equal(ui.isVisible(ui.note), true);

  ui.closeButtonA.dispatch("click");
  assert.equal(ui.dialog.open, false);
  assert.equal(ui.document.activeElement, ui.opener);
  ui.opener.dispatch("click");
  assert.equal(ui.dialog.open, true);
  assert.equal(ui.document.activeElement, ui.alternateRadio);
  assert.equal(ui.isVisible(ui.note), true);
  assert.equal(ui.note.querySelector("a[href]"), recoveryLink);
  assert.equal(ui.confirmButton.disabled, true);
  assert.equal(ui.confirmButton.textContent, "Atualize o estado antes de confirmar");

  recoveryLink.focus();
  assert.equal(ui.document.activeElement, recoveryLink);
});
