const syncPreparedStartButton = (form) => {
  const button = form.querySelector('button[name="supply_mode"][value="prepared"]');
  if (!button) return;

  const preparedIds = new Set((form.dataset.preparedMercenaryIds || "")
    .split(",").filter(Boolean));
  const selectedIds = new Set(Array.from(form.querySelectorAll('input[name="mercenary_ids"]'))
    .filter((input) => input.checked || input.dataset.preparedMemberHidden === "true")
    .map((input) => String(input.value)));
  const exactTeam = preparedIds.size > 0
    && selectedIds.size === preparedIds.size
    && Array.from(preparedIds).every((id) => selectedIds.has(id));
  const preparedMembersRetained = preparedIds.size > 0
    && Array.from(preparedIds).every((id) => selectedIds.has(id));
  const teamAvailable = form.dataset.preparedTeamAvailable === "true"
    && form.dataset.preparedTeamValid === "true";
  const withoutSupplyButton = form.querySelector("[data-start-without-supply]");
  if (typeof form.dataset.preparedTeamCanStart === "undefined") {
    form.dataset.preparedTeamCanStart = String(Boolean(withoutSupplyButton && !withoutSupplyButton.disabled));
  }
  const preparedTeamCanStart = form.dataset.preparedTeamCanStart === "true";
  const preparationReady = form.dataset.preparedSupplyReady === "true";
  const teamBounds = form.querySelector("fieldset[data-min-party-size]")?.dataset || {};
  const minimumParty = Number(teamBounds.minPartySize);
  const maximumParty = Number(teamBounds.maxPartySize);
  const validPartySize = Number.isInteger(minimumParty)
    && Number.isInteger(maximumParty)
    && minimumParty >= 1
    && maximumParty >= minimumParty
    && selectedIds.size >= minimumParty
    && selectedIds.size <= maximumParty;
  button.disabled = !(preparationReady && teamAvailable && preparedTeamCanStart && exactTeam && validPartySize);
  if (withoutSupplyButton) {
    withoutSupplyButton.disabled = !(teamAvailable && preparedTeamCanStart && preparedMembersRetained && validPartySize);
  }
  button.textContent = preparationReady
    ? button.dataset.readyLabel || button.textContent
    : "Aguardando preparo";

  const status = form.querySelector("[data-prepared-team-status]");
  if (!status) return;
  if (!Number.isInteger(minimumParty) || !Number.isInteger(maximumParty) || maximumParty < minimumParty) {
    status.textContent = "O limite da equipe não está disponível. Atualize a Vigília antes de iniciar.";
  } else if (selectedIds.size < minimumParty) {
    status.textContent = `Equipe incompleta: selecione ao menos ${minimumParty} integrante(s) para iniciar.`;
  } else if (selectedIds.size > maximumParty) {
    status.textContent = `Equipe acima do limite: selecione no máximo ${maximumParty} integrante(s) para iniciar.`;
  } else if (!preparedMembersRetained) {
    status.textContent = "A equipe original do preparo deve permanecer; adicione reforços sem substituir integrantes preparados.";
  } else if (!exactTeam) {
    status.textContent = "Há reforços selecionados. O bônus preparado exige a equipe exata; use “Iniciar sem suprimento” para manter os reforços.";
  } else if (!preparedTeamCanStart) {
    status.textContent = "A equipe preparada não pode iniciar nesta oferta. Atualize a Vigília para conferir os requisitos.";
  } else if (!preparationReady) {
    status.textContent = "Equipe preparada selecionada. O bônus ficará disponível quando o preparo terminar.";
  } else {
    status.textContent = "Equipe preparada selecionada. O bônus do suprimento está pronto.";
  }
};

window.initializeRegionalSupply = (root = document) => {
  root.querySelectorAll('form[data-supply-quote-url] .supply-preparation-progress').forEach((progressBox) => {
    if (progressBox.dataset.regionalTimerInitialized === "true") return;
    progressBox.dataset.regionalTimerInitialized = "true";
    const time = progressBox.querySelector("time[data-ends-at]");
    const bar = progressBox.querySelector("progress");
    const status = progressBox.querySelector("strong");
    const form = progressBox.closest("form");
    if (form && progressBox.dataset.preparationStatusUrl) {
      form.dataset.preparationStatusUrl = progressBox.dataset.preparationStatusUrl;
    }
    const supplyLabel = form?.querySelector("[data-supply-preparation-label]");
    const supplyRow = supplyLabel?.closest(".supply-preparation");
    const parseTimestamp = window.parseUtcTimestamp || ((value) => Date.parse(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`));
    const startedAt = parseTimestamp(time?.dataset.startsAt || "");
    const endsAt = parseTimestamp(time?.dataset.endsAt || "");
    if (!time || !bar || !status || !Number.isFinite(endsAt)) return;
    let lastCheck = -Infinity;
    let checking = false;
    let checkedAfterDeadline = false;
    const reconcile = async (now) => {
      const url = form?.dataset.preparationStatusUrl;
      const afterDeadline = now >= endsAt;
      if (!url || checking || (now - lastCheck < 15000 && (!afterDeadline || checkedAfterDeadline))) return;
      lastCheck = now;
      checkedAfterDeadline = afterDeadline;
      checking = true;
      try {
        const response = await fetch(url, { cache: "no-store", credentials: "same-origin" });
        if (!response.ok) throw new Error("Preparation status unavailable");
        const state = await response.json();
        if (![state.ready, state.available, state.valid, state.can_start].every((value) => typeof value === "boolean")) {
          throw new Error("Invalid preparation status");
        }
        if (!afterDeadline && Date.now() >= endsAt) return;
        form.dataset.preparedTeamAvailable = String(state.available);
        form.dataset.preparedTeamValid = String(state.valid);
        form.dataset.preparedTeamCanStart = String(state.can_start);
        form.dataset.preparedSupplyReady = String(state.ready);
      } catch {
        form.dataset.preparedTeamCanStart = "false";
        form.dataset.preparedSupplyReady = "false";
      } finally {
        checking = false;
        if (!afterDeadline && Date.now() >= endsAt) {
          form.dataset.preparedTeamCanStart = "false";
          form.dataset.preparedSupplyReady = "false";
          void reconcile(Date.now());
        }
        if (Date.now() >= endsAt) showCompleted();
        syncPreparedStartButton(form);
      }
    };
    const showCompleted = () => {
      status.textContent = form?.dataset.preparedTeamCanStart === "true"
        && (!form.dataset.preparationStatusUrl || form.dataset.preparedSupplyReady === "true")
        ? "Preparação concluída · pronta para iniciar"
        : form?.dataset.preparedTeamAvailable === "false"
          ? "Preparação concluída · equipe indisponível"
          : "Preparação concluída · início indisponível; atualize a Vigília";
    };
    const updatePreparation = () => {
      const now = Date.now();
      const total = Number.isFinite(startedAt) ? Math.max(1, endsAt - startedAt) : 1;
      const remaining = Math.max(0, Math.ceil((endsAt - now) / 1000));
      const elapsed = Math.max(0, Math.min(total, now - (Number.isFinite(startedAt) ? startedAt : endsAt)));
      bar.value = Math.floor((elapsed / total) * 100);
      if (remaining === 0) {
        bar.value = 100;
        if (form?.dataset.preparationStatusUrl && !checkedAfterDeadline) {
          form.dataset.preparedSupplyReady = "false";
          form.dataset.preparedTeamCanStart = "false";
        }
        showCompleted();
        time.textContent = "Concluída";
        if (supplyLabel) supplyLabel.textContent = "Preparação concluída";
        supplyRow?.classList.add("is-prepared");
        if (form) {
          if (!form.dataset.preparationStatusUrl) form.dataset.preparedSupplyReady = "true";
          syncPreparedStartButton(form);
        }
        void reconcile(now);
        return Boolean(form?.dataset.preparationStatusUrl);
      }
      if (form) {
        form.dataset.preparedSupplyReady = "false";
        syncPreparedStartButton(form);
      }
      status.textContent = "Suprimento em preparo";
      const hours = Math.floor(remaining / 3600);
      const minutes = Math.floor((remaining % 3600) / 60);
      const seconds = remaining % 60;
      time.textContent = `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
      void reconcile(now);
      return true;
    };
    updatePreparation();
    const timer = window.setInterval(() => {
      if (form?.isConnected === false || !updatePreparation()) window.clearInterval(timer);
    }, 1000);
  });

  root.querySelectorAll("form[data-supply-quote-url]").forEach((form) => {
    if (form.dataset.regionalSupplyInitialized === "true") return;
    form.dataset.regionalSupplyInitialized = "true";
    const syncReinforcementBadges = () => {
      const selectedIds = new Set(Array.from(form.querySelectorAll('input[name="mercenary_ids"]'))
        .filter((input) => input.checked || input.dataset.preparedMemberHidden === "true")
        .map((input) => String(input.value)));
      form.querySelectorAll("[data-reinforcement-badge]").forEach((badge) => {
        badge.hidden = !selectedIds.has(String(badge.dataset.reinforcementBadge));
      });
    };
    form.addEventListener("change", (event) => {
      if (event.target?.matches?.('input[name="mercenary_ids"]')) syncReinforcementBadges();
    });
    syncReinforcementBadges();
    const supply = form.querySelector('input[name="supply"]');
    const summary = form.querySelector(".supply-preparation small");
    if (!supply || !summary) return;

    const preparedStartButton = form.querySelector('button[name="supply_mode"][value="prepared"]');
    let requestVersion = 0;
    let quoteState = "pending";
    form.addEventListener("click", (event) => {
      if (event.target.closest("[data-start-without-supply]")) supply.checked = false;
    });
    form.addEventListener("submit", (event) => {
      if (preparedStartButton || (
        event.submitter?.name === "supply_mode" && event.submitter.value === "prepared"
      )) return;
      // Only block a new purchase/preparation when its latest quote says the
      // selected supply is unavailable. Starting a paid snapshot never quotes
      // or competes for the inventory again.
      if (supply.checked && quoteState === "unavailable") {
        event.preventDefault();
        supply.focus();
      }
    });

    if (preparedStartButton) {
      form.querySelectorAll('input[name="mercenary_ids"]').forEach((input) => {
        input.addEventListener("change", () => syncPreparedStartButton(form));
      });
      syncPreparedStartButton(form);
      return;
    }

    const prepareButton = form.querySelector("[data-prepare-action]");
    const syncPrepareButton = () => {
      if (prepareButton) prepareButton.disabled = !supply.checked || quoteState !== "available";
    };
    const refreshQuote = async () => {
      const version = ++requestVersion;
      quoteState = "pending";
      const selected = form.querySelectorAll('input[name="mercenary_ids"]:checked').length;
      // Keep the optional checkbox interactive before and during quoting.
      // The prepare action stays gated until the server returns a valid quote.
      supply.disabled = false;
      if (!selected) {
        quoteState = "unavailable";
        syncPrepareButton();
        summary.textContent = "Escolha uma equipe para consultar a chance final e o custo do suprimento.";
        return;
      }

      // Keep the checkbox enabled while quoting. If the player submits during
      // the request, FormData must still carry their current choice; the start
      // endpoint recalculates availability and cost from server state.
      summary.textContent = "Calculando chance e custo para esta equipe…";
      const diagnosticId = window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
      try {
        const response = await fetch(form.dataset.supplyQuoteUrl, {
          method: "POST",
          body: new URLSearchParams(new FormData(form)),
          headers: {
            "X-Requested-With": "fetch",
            "X-GIM-Diagnostic-ID": diagnosticId,
          },
          credentials: "same-origin",
        });
        const quote = await response.json();
        if (version !== requestVersion) return;
        if (!response.ok || !quote.available) {
          quoteState = "unavailable";
          // Keep the control enabled so the player can clear it and start
          // without supply even when the quote is unavailable.
          summary.textContent = `${quote.reason || "Suprimento indisponível para esta equipe."}${supply.checked ? " Desmarque o suprimento para iniciar sem ele." : ""}`;
          syncPrepareButton();
          return;
        }
        quoteState = "available";
        summary.textContent = quote.cost_kits !== undefined
          ? `Chance ${quote.base_final_chance}% → ${quote.final_chance}% (+${quote.chance_bonus_pp} p.p.) · ${quote.cost_kits} kit(s) · disponíveis ${quote.available_kits}.`
          : `Chance ${quote.base_final_chance}% → ${quote.final_chance}% (+${quote.chance_bonus_pp} p.p.) · ${quote.cost_gold} ouro · retorno incremental esperado ${quote.incremental_ev_gold} ouro.`;
        syncPrepareButton();
      } catch (_error) {
        if (version !== requestVersion) return;
        window.reportGameplayClientFailure?.(form.dataset.supplyQuoteUrl, diagnosticId);
        quoteState = "unavailable";
        summary.textContent = `Não foi possível consultar a disponibilidade. Tente novamente.${supply.checked ? " Desmarque o suprimento para iniciar sem ele." : ""}`;
        syncPrepareButton();
      }
    };

    supply.addEventListener("change", syncPrepareButton);

    form.querySelectorAll('input[name="mercenary_ids"]').forEach((input) => {
      input.addEventListener("change", refreshQuote);
    });
    form.querySelectorAll('select[name="run_multiplier"]').forEach((input) => {
      input.addEventListener("change", refreshQuote);
    });
    refreshQuote();
  });
};

document.addEventListener("DOMContentLoaded", () => window.initializeRegionalSupply());
