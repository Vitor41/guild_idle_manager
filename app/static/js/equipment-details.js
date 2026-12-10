(() => {
  const initializedTriggers = new WeakSet();

  const panelForTrigger = (trigger) => {
    const controlledId = trigger.getAttribute?.("aria-controls");
    const controlledPanel = controlledId ? document.getElementById?.(controlledId) : null;
    return controlledPanel || trigger.closest(".equipment-slot")?.querySelector("[data-equipment-details]") || null;
  };

  const closePanel = (trigger, panel, { restoreFocus = false } = {}) => {
    trigger.setAttribute("aria-expanded", "false");
    panel.hidden = true;
    panel.classList.remove("is-open", "is-pinned");
    panel.style.removeProperty("left");
    panel.style.removeProperty("top");
    panel.style.removeProperty("max-height");
    if (restoreFocus) {
      trigger.dataset.suppressDetailsFocus = "true";
      trigger.focus();
      delete trigger.dataset.suppressDetailsFocus;
    }
  };

  const positionPanel = (trigger, panel) => {
    const rect = trigger.getBoundingClientRect();
    const margin = 12;
    const viewportWidth = window.visualViewport?.width || window.innerWidth;
    const viewportHeight = window.visualViewport?.height || window.innerHeight;
    const width = Math.max(0, Math.min(360, viewportWidth - margin * 2));
    const estimatedHeight = Math.min(panel.scrollHeight || 300, viewportHeight - margin * 2);
    const narrow = window.matchMedia("(max-width: 760px)").matches;
    const rightSpace = viewportWidth - rect.right;
    const left = narrow
      ? Math.max(margin, (viewportWidth - width) / 2)
      : rightSpace >= width + margin
        ? rect.right + margin
        : Math.max(margin, rect.left - width - margin);
    const belowTop = (rect.bottom ?? rect.top) + margin;
    const topCandidate = narrow && belowTop + estimatedHeight > viewportHeight - margin
      ? rect.top - estimatedHeight - margin
      : narrow ? belowTop : rect.top;
    const top = Math.max(margin, Math.min(topCandidate, viewportHeight - estimatedHeight - margin));
    panel.style.left = `${left}px`;
    panel.style.top = `${top}px`;
    panel.style.maxHeight = `${viewportHeight - margin * 2}px`;
  };

  const positionVisiblePanels = () => {
    document.querySelectorAll("[data-equipment-details-trigger][aria-expanded='true']").forEach((trigger) => {
      const panel = panelForTrigger(trigger);
      if (panel && !panel.hidden) positionPanel(trigger, panel);
    });
  };
  window.addEventListener("resize", positionVisiblePanels);
  window.addEventListener("scroll", positionVisiblePanels, true);

  const initializeEquipmentDetails = (root = document) => {
    const triggers = root.querySelectorAll?.("[data-equipment-details-trigger]") ?? [];
    for (const trigger of triggers) {
      if (initializedTriggers.has(trigger)) continue;
      const panel = panelForTrigger(trigger);
      if (!panel) continue;

      let pinned = false;
      let closeTimer = 0;
      const openPanel = () => {
        window.clearTimeout(closeTimer);
        panel.hidden = false;
        panel.classList.add("is-open");
        panel.classList.toggle("is-pinned", pinned);
        trigger.setAttribute("aria-expanded", "true");
        positionPanel(trigger, panel);
      };
      const scheduleClose = () => {
        window.clearTimeout(closeTimer);
        closeTimer = window.setTimeout(() => {
          if (pinned || trigger.matches(":hover") || panel.matches(":hover") || trigger.contains(document.activeElement) || panel.contains(document.activeElement)) return;
          closePanel(trigger, panel);
        }, 160);
      };

      trigger.addEventListener("pointerenter", (event) => {
        if (event.pointerType === "mouse") openPanel();
      });
      trigger.addEventListener("pointerleave", (event) => {
        if (event.pointerType === "mouse") scheduleClose();
      });
      trigger.addEventListener("focus", () => {
        if (trigger.dataset.suppressDetailsFocus !== "true") openPanel();
      });
      trigger.addEventListener("blur", scheduleClose);
      trigger.addEventListener("click", () => {
        pinned = !pinned;
        if (pinned) openPanel();
        else if (!trigger.matches(":hover") && !panel.matches(":hover")) closePanel(trigger, panel);
        else panel.classList.remove("is-pinned");
      });
      panel.addEventListener("pointerenter", (event) => {
        if (event.pointerType === "mouse") window.clearTimeout(closeTimer);
      });
      panel.addEventListener("pointerleave", (event) => {
        if (event.pointerType === "mouse") scheduleClose();
      });
      panel.addEventListener("focusin", () => window.clearTimeout(closeTimer));
      panel.addEventListener("focusout", scheduleClose);
      panel.querySelector("[data-equipment-details-close]")?.addEventListener("click", () => {
        pinned = false;
        closePanel(trigger, panel, { restoreFocus: true });
      });
      trigger.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && !panel.hidden) {
          event.preventDefault();
          pinned = false;
          closePanel(trigger, panel, { restoreFocus: true });
        }
      });
      panel.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          pinned = false;
          closePanel(trigger, panel, { restoreFocus: true });
        }
      });
      initializedTriggers.add(trigger);
    }
  }

  const initializeEquipmentSwap = (root = document) => {
    root.querySelectorAll("[data-equipment-swap]").forEach((form) => {
      const itemSelect = form.querySelector("[data-equipment-swap-item]");
      const replacementField = form.querySelector("[data-equipment-replacement-field]");
      const replacementSelect = form.querySelector("[data-equipment-swap-replacement]");
      if (!itemSelect || !replacementField || !replacementSelect) return;

      const updateReplacementOptions = () => {
        const selectedItem = itemSelect.selectedOptions[0];
        let candidateIds = [];
        try {
          candidateIds = JSON.parse(selectedItem?.dataset.replacementCandidateIds || "[]");
        } catch (_error) {
          candidateIds = [];
        }
        const required = selectedItem?.dataset.replacementRequired === "true";
        replacementField.hidden = !required;
        replacementSelect.required = required;

        Array.from(replacementSelect.options).slice(1).forEach((option) => {
          const allowed = required && candidateIds.includes(Number(option.value));
          option.hidden = !allowed;
          option.disabled = !allowed;
        });
        if (!candidateIds.includes(Number(replacementSelect.value))) {
          replacementSelect.value = "";
        }
      };

      itemSelect.addEventListener("change", updateReplacementOptions);
      updateReplacementOptions();
    });
  };

  const initializedPickers = new WeakSet();
  const focusedActionResults = new WeakSet();
  const initializeEquipmentPicker = (root = document) => {
    const actionResult = root.querySelector?.("[data-equipment-action-result]");
    if (actionResult && !focusedActionResults.has(actionResult)) {
      focusedActionResults.add(actionResult);
      actionResult.focus?.({ preventScroll: true });
    }
    const dialogs = root.querySelectorAll?.("[data-equipment-picker]") ?? [];
    for (const dialog of dialogs) {
      if (typeof dialog.matches === "function" && !dialog.matches("[data-equipment-picker]")) continue;
      const form = dialog.querySelector?.("[data-equipment-picker-form]");
      const opener = document.querySelector?.(`[aria-controls="${dialog.id}"][data-equipment-picker-open]`);
      const options = form?.querySelector?.("[data-equipment-picker-options]");
      const review = form?.querySelector?.("[data-equipment-picker-review]");
      const reviewTitle = review?.querySelector?.("h3");
      const actualReviewButton = form?.querySelector?.("[data-equipment-picker-review-button]");
      const backButton = form?.querySelector?.("[data-equipment-picker-back]");
      const confirmButton = form?.querySelector?.("[data-equipment-picker-confirm]");
      const replacementField = form?.querySelector?.("[data-equipment-replacement-field]");
      const replacementSelect = form?.querySelector?.("[data-equipment-swap-replacement]");
      const itemOutput = form?.querySelector?.("[data-equipment-review-item]");
      const slotOutput = form?.querySelector?.("[data-equipment-review-slot]");
      const autoReplacement = form?.querySelector?.("[data-equipment-auto-replacement]");
      const oldItemOutput = form?.querySelector?.("[data-equipment-review-old]");
      const note = form?.querySelector?.("[data-equipment-picker-note]");
      const radios = Array.from(form?.querySelectorAll?.("[data-equipment-item]") ?? []);
      const closeButtons = Array.from(form?.querySelectorAll?.("[data-equipment-picker-close]") ?? []);
      if (!form || !opener || !options || !review || !confirmButton || !replacementField || !replacementSelect || !radios.length) continue;
      if (initializedPickers.has(dialog)) continue;

      let reviewing = false;
      let submitting = false;
      let preserveSelectionOnFirstOpen = false;
      const selectedItem = () => radios.find((radio) => radio.checked) || null;
      const setReviewing = (value) => {
        reviewing = value;
        options.hidden = false;
        review.hidden = !value;
        form.dataset.reviewing = String(value);
        if (actualReviewButton) actualReviewButton.hidden = value;
        if (backButton) backButton.hidden = !value;
        confirmButton.hidden = !value;
        if (note && form.dataset.equipmentSyncRequired !== "true") {
          const item = selectedItem();
          const hasAutoReplacement = Boolean(item?.dataset.autoReplacementItemId);
          note.hidden = !value || (item?.dataset.replacementRequired !== "true" && !hasAutoReplacement);
        } else if (note) {
          note.hidden = false;
        }
      };
      const updateConfirmState = () => {
        if (form.dataset.equipmentSyncRequired === "true") {
          confirmButton.disabled = true;
          confirmButton.textContent = "Atualize o estado antes de confirmar";
          return;
        }
        const item = selectedItem();
        const requiresReplacement = item?.dataset.replacementRequired === "true";
        confirmButton.disabled = !reviewing || !item || (requiresReplacement && !replacementSelect.value) || submitting;
        if (item) confirmButton.textContent = requiresReplacement || item.dataset.autoReplacementItemId
          ? "Substituir equipamento"
          : `Equipar ${item.dataset.instanceName || "item selecionado"}`;
      };
      const updateSelection = ({ resetReplacement = true } = {}) => {
        const item = selectedItem();
        const required = item?.dataset.replacementRequired === "true";
        let candidateIds = [];
        try { candidateIds = JSON.parse(item?.dataset.replacementCandidateIds || "[]"); }
        catch (_error) { candidateIds = []; }
        replacementField.hidden = !required;
        replacementSelect.required = required;
        if (resetReplacement) replacementSelect.value = "";
        Array.from(replacementSelect.options || []).slice(1).forEach((option) => {
          const allowed = required && candidateIds.includes(Number(option.value));
          option.hidden = !allowed;
          option.disabled = !allowed;
        });
        if (replacementSelect.value && !candidateIds.includes(Number(replacementSelect.value))) {
          replacementSelect.value = "";
        }
        if (actualReviewButton) actualReviewButton.disabled = !item;
        if (itemOutput) itemOutput.textContent = item ? `${item.dataset.instanceName || "Equipamento"} · instância #${item.value}` : "";
        if (slotOutput) slotOutput.textContent = item
          ? `${item.dataset.slotLabel || "Espaço"} · ocupação ${item.dataset.occupiedCount || "indisponível"}/${item.dataset.slotCapacity || "indisponível"} · ${item.dataset.rarityLabel || "Raridade indisponível"} · nível mínimo ${item.dataset.requiredLevel || "indisponível"}`
          : "";
        const hasAutoReplacement = Boolean(item?.dataset.autoReplacementItemId);
        if (autoReplacement) autoReplacement.hidden = !hasAutoReplacement;
        if (oldItemOutput) oldItemOutput.textContent = hasAutoReplacement
          ? `${item.dataset.autoReplacementSlot || "Espaço"}: ${item.dataset.autoReplacementName} · instância #${item.dataset.autoReplacementItemId}`
          : "";
        if (note) {
          if (form.dataset.equipmentSyncRequired === "true") {
            // Keep the recovery link visible until the authoritative state is reloaded.
            note.hidden = false;
          } else {
            note.hidden = !reviewing || (!required && !hasAutoReplacement);
            note.textContent = required
              ? "Escolha uma instância ocupada. A troca e a devolução ao inventário acontecem juntas após confirmar."
              : hasAutoReplacement
                ? "O equipamento atual volta ao inventário na mesma ação que equipa o novo item."
                : "A confirmação envia uma única ação de equipamento.";
          }
        }
        updateConfirmState();
      };
      const closeDialog = () => {
        if (dialog.open) dialog.close();
      };

      opener.addEventListener("click", () => {
        setReviewing(false);
        updateSelection({ resetReplacement: !preserveSelectionOnFirstOpen });
        preserveSelectionOnFirstOpen = false;
        dialog.showModal();
        (selectedItem() || radios[0] || reviewTitle)?.focus?.({ preventScroll: true });
      });
      closeButtons.forEach((button) => button.addEventListener("click", closeDialog));
      dialog.addEventListener("close", () => opener.focus?.({ preventScroll: true }));
      radios.forEach((radio) => radio.addEventListener("change", () => updateSelection()));
      actualReviewButton?.addEventListener("click", () => {
        if (!selectedItem()) return;
        updateSelection();
        setReviewing(true);
        updateConfirmState();
        reviewTitle?.focus?.({ preventScroll: true });
      });
      backButton?.addEventListener("click", () => {
        setReviewing(false);
        (selectedItem() || radios[0])?.focus?.({ preventScroll: true });
      });
      replacementSelect.addEventListener("change", updateConfirmState);
      form.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && event.target?.matches?.("[data-equipment-item]")) {
          event.preventDefault();
          actualReviewButton?.click();
        }
      });
      form.addEventListener("submit", (event) => {
        const item = selectedItem();
        if (event.submitter !== confirmButton || !reviewing || !item || (item.dataset.replacementRequired === "true" && !replacementSelect.value) || submitting) {
          event.preventDefault();
          updateConfirmState();
          return;
        }
        submitting = true;
        confirmButton.disabled = true;
        confirmButton.textContent = item.dataset.replacementRequired === "true" || item.dataset.autoReplacementItemId
          ? "Substituindo…"
          : "Equipando…";
      });
      initializedPickers.add(dialog);
      setReviewing(false);
      updateSelection({ resetReplacement: false });
      preserveSelectionOnFirstOpen = Boolean(selectedItem());
    }
  };

  window.initializeEquipmentDetails = initializeEquipmentDetails;
  initializeEquipmentDetails(document);
  window.initializeEquipmentSwap = initializeEquipmentSwap;
  initializeEquipmentSwap(document);
  window.initializeEquipmentPicker = initializeEquipmentPicker;
  initializeEquipmentPicker(document);
})();
