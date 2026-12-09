from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class Stage5UiContractTests(unittest.TestCase):
    def read(self, path: str) -> str:
        return (ROOT / path).read_text(encoding="utf-8-sig")

    def test_startup_modals_queue_regional_notices_by_priority_and_deadline(self):
        main = self.read("app/static/js/main.js")
        evolution = self.read("app/static/js/evolution-dialogs.js")
        self.assertIn("window.GIMStartupModalQueue = startupModalQueue", main)
        self.assertIn("startupModalQueue.enqueue(offlineDialog, 0)", main)
        self.assertIn("startupModalQueue.enqueue(tutorialInvite, 1)", main)
        self.assertIn("regionalNoticeQueueEntry(dialog)", evolution)
        self.assertIn("window.GIMStartupModalQueue?.enqueue(entry.dialog, entry.priority, entry.deadline)", evolution)
        self.assertIn("window.GIMStartupModalQueue?.enqueueMany(entries)", evolution)
        self.assertIn("modalQueue?.beginBatch?.()", main)
        self.assertIn("modalQueue?.endBatch?.()", main)
        self.assertIn('next.addEventListener("close"', main)
        self.assertIn("pending.sort((left, right) => left.priority - right.priority", main)
        regional_enqueuing = evolution.split("window.GIMEnqueueRegionalNotice =", 1)[1]
        self.assertNotIn("dialog.showModal()", regional_enqueuing)

    def test_offline_dialog_scrolls_body_and_keeps_acknowledgement_reachable(self):
        css = self.read("app/static/css/main.css")
        dialog = css.split(".offline-dialog {", 1)[1].split("}", 1)[0]
        body = css.split(".offline-dialog > .offline-summary {", 1)[1].split("}", 1)[0]
        self.assertIn("max-height: calc(100dvh - 24px)", dialog)
        self.assertNotIn("display:", dialog)
        self.assertIn(".offline-dialog:not([open]) { display: none; }", css)
        self.assertIn(".offline-dialog[open] {\n  display: flex;", css)
        self.assertIn("overflow-y: auto", body)
        self.assertIn("min-height: 0", body)
        self.assertIn("flex: 0 0 auto", css.split(".offline-dialog > .confirmation-dialog__header,", 1)[1].split("}", 1)[0])
        self.assertIn(".offline-dialog > .confirmation-dialog__actions { padding-bottom:", css)

    def test_codex_detail_destination_and_filters_keep_both_selections(self):
        template = self.read("app/templates/codex/index.html")
        route = self.read("app/routes/codex_routes.py")
        self.assertIn("&amp;trail={{ selected_trail }}", template)
        self.assertIn("&amp;category={{ selected_category }}", template)
        self.assertIn("&amp;entry={{ entry.id }}#codex-entry-detail", template)
        self.assertIn('id="codex-entry-detail"', template)
        self.assertIn("request.query_params.get(\"category\", \"all\")", route)
        self.assertIn("request.query_params.get(\"trail\", \"all\")", route)
        self.assertIn("selected_codex_entry", route)

    def test_codex_detail_localizes_mythic_and_hides_internal_entry_key(self):
        template = self.read("app/templates/codex/index.html")
        detail = template.split('{% if selected_codex_entry %}', 1)[1].split('{% endif %}', 1)[0]
        self.assertIn("'mythic':'Mítico'", detail)
        self.assertIn("<dt>Categoria</dt>", detail)
        self.assertIn("<dt>Raridade</dt>", detail)
        self.assertNotIn("Identificação", detail)
        self.assertNotIn("selected_codex_entry.key", detail)

    def test_user_facing_labels_do_not_leak_internal_terms(self):
        campaigns = self.read("app/templates/desktop/campaigns.html")
        codex = self.read("app/templates/codex/index.html")
        regional = self.read("app/templates/regional/index.html")
        base = self.read("app/templates/base.html")
        self.assertIsNone(re.search(r"\bsave\b", campaigns, re.IGNORECASE))
        self.assertNotIn("criterion_type", codex)
        self.assertIn("card.criterion_label", codex)
        self.assertNotIn("{{ card.event.status }}", regional)
        self.assertNotIn("{{ card.summary.reason|replace", regional)
        self.assertIn("card.status_label", regional)
        self.assertIn("card.reason_label", regional)

    def test_codex_visual_hierarchy_exposes_campaign_progress_and_discovery_count(self):
        template = self.read("app/templates/codex/index.html")
        css = self.read("app/static/css/main.css")
        self.assertIn('class="dashboard codex-page"', template)
        self.assertIn('class="codex-page-heading"', template)
        self.assertIn("achievement-reliquary.webp", template)
        self.assertIn("achievement-medal.png", template)
        self.assertIn('class="codex-discovery-count"', template)
        self.assertIn('class="codex-achievement-state', template)
        self.assertIn(".codex-page-heading h1", css)
        self.assertIn(".codex-discovery-count", css)
        self.assertIn(".codex-achievement-state", css)

    def test_codex_art_legendary_rewards_and_responsive_http_structure(self):
        template = self.read("app/templates/codex/index.html")
        service = self.read("app/services/achievement_service.py")
        route = self.read("app/routes/codex_routes.py")
        css = self.read("app/static/css/main.css")
        self.assertIn('href="#codex-legendary"', template)
        self.assertIn('id="codex-legendary"', template)
        self.assertIn("legendary_achievement_cards", template)
        self.assertIn('entry.icon_path', template)
        self.assertIn('aria-valuenow="{{ achievement.progress }}"', template)
        self.assertIn('aria-label="Filtrar Códex"', template)
        self.assertIn("'legendary':'Lendário'", template)
        self.assertIn('"item_rarity_label": rarity_label(item_template.rarity)', service)
        self.assertIn("reward.get('item_rarity_label')", route)
        self.assertIn('"legendary_achievement_cards": legendary_achievement_cards', service)
        self.assertIn('assets/desktop/sprites/64/dungeon-gate.png', service)
        self.assertTrue((ROOT / "app/static/assets/desktop/sprites/64/dungeon-gate.png").is_file())
        self.assertIn(".codex-legendary-card.is-ready", css)
        self.assertIn(".codex-page-heading__art", css)
        self.assertIn("@media (max-width: 640px)", css)
        reduced_motion = css.split("@media (prefers-reduced-motion: reduce)", 1)[1].split("\n}", 1)[0]
        self.assertIn(".codex-anchor-tabs { scroll-behavior: auto;", reduced_motion)
        self.assertIn("html { scroll-behavior: auto !important; }", reduced_motion)

    def test_offline_report_names_processed_vigils(self):
        template = self.read("app/templates/base.html")
        clock_guard_test = self.read("tests/test_clock_guard.py")
        self.assertIn("{{ offline.regional_context.cycles_processed }} Vigília{% if offline.regional_context.cycles_processed != 1 %}s", template)
        self.assertIn('report["regional_context"]["cycles_processed"], 2', clock_guard_test)

    def test_legacy_cpu_report_labels_unmeasured_activity_stages(self):
        regional = self.read("app/templates/regional/index.html")
        self.assertIn("report.has_unmeasured_cpu_activity", regional)
        self.assertIn("Estágios de atividade deste ciclo antigo não foram registrados", regional)
        self.assertIn("activity.planned if activity.planned is not none else 'não registrado'", regional)
        self.assertIn("activity.resolved if activity.resolved is not none else 'não registrado'", regional)

    def test_group_supply_appears_in_contract_dungeon_and_portal_preparation_only(self):
        mission = self.read("app/templates/missions/index.html")
        dungeon = self.read("app/templates/dungeons/index.html")
        regional = self.read("app/templates/regional/index.html")
        base = self.read("app/templates/base.html")
        mission_service = self.read("app/services/mission_service.py")
        self.assertNotIn('class="supply-preparation"', mission)
        self.assertNotIn('name="supply"', mission)
        self.assertIn('class="supply-preparation"', dungeon)
        self.assertIn('class="supply-preparation"', regional)
        self.assertIn("card.supply_quote.cost_gold", regional)
        self.assertIn("custo em ouro confirmados ao enviar o portal", regional)
        self.assertIn('data-supply-quote-url="/dungeons/supply-quote"', dungeon)
        self.assertNotIn("dungeon.supply_quotes.items()", dungeon)
        self.assertIn('path=\'/js/regional-supply.js\'', base)
        self.assertIn("selected_start_mercenary_ids", regional)
        self.assertIn("selected_start_supply", regional)
        self.assertIn("data-supply-quote-url", regional)
        self.assertIn("/offers/{offer_id}/supply-quote", self.read("app/routes/regional_routes.py"))
        dungeon_routes = self.read("app/routes/dungeon_routes.py")
        self.assertIn('@router.post("/supply-quote")', dungeon_routes)
        regional_supply_script = self.read("app/static/js/regional-supply.js")
        self.assertIn('method: "POST"', regional_supply_script)
        self.assertIn('select[name="run_multiplier"]', regional_supply_script)
        self.assertIn("allow_regional_supply: bool = False", mission_service)
        self.assertIn("not allow_regional_supply", mission_service)
        self.assertIn('{"gathering", "long_idle"}', mission_service)

    def test_legacy_header_counters_are_removed_and_contextual_actions_remain(self):
        missions = self.read("app/templates/missions/index.html")
        dungeons = self.read("app/templates/dungeons/index.html")
        theme = self.read("app/static/css/desktop-theme.css")

        for template in (missions, dungeons):
            self.assertNotIn("desktop-operations-intro__counts", template)
            self.assertNotIn("<dt>Aguardando coleta</dt>", template)
        self.assertNotIn("<dt>Opções nesta faixa</dt>", missions)
        self.assertNotIn("<dt>Desafios nesta faixa</dt>", dungeons)
        self.assertNotIn("{{ total_templates }} opções nesta faixa", missions)
        self.assertNotIn("{{ total_templates }} opções nesta faixa", dungeons)

        self.assertIn('id="missions-title"', missions)
        self.assertIn("Decida, prepare e colete.", missions)
        self.assertIn('href="/regional"', missions)
        self.assertNotIn('href="#available-missions-title"', missions)
        self.assertIn('href="/regional#regional-board"', missions)
        self.assertIn('id="dungeons-title"', dungeons)
        self.assertIn("Prepare a companhia para a incursão.", dungeons)
        self.assertIn('href="/regional#regional-board"', dungeons)

        self.assertIn("Receber todos os loots ({{ awaiting_loot_count }})", missions)
        self.assertIn("Receber todos os loots ({{ awaiting_loot_count }})", dungeons)
        self.assertIn("Você possui {{ awaiting_loot_count }} recompensa(s) aguardando coleta.", missions)
        self.assertIn("Você possui {{ awaiting_loot_count }} recompensa(s) aguardando coleta.", dungeons)

        intro_rule = theme.split('body[data-app-mode="desktop"] .desktop-operations-intro {', 1)[1].split('}', 1)[0]
        self.assertIn("grid-template-columns: minmax(0, 1fr);", intro_rule)
        self.assertNotIn("auto;", intro_rule)
        self.assertNotIn("desktop-operations-intro__counts", theme)

    def test_selected_supply_is_preserved_during_quote_and_server_revalidates_submit(self):
        script = self.read("app/static/js/regional-supply.js")
        pending = script.split("const refreshQuote = async () => {", 1)[1].split("try {", 1)[0]
        pending_with_team = pending.split("return;", 1)[1]
        self.assertIn("supply.disabled = false", pending)
        self.assertNotIn("supply.disabled = true", script)
        self.assertNotIn("supply.checked = false", pending)

        unavailable = script.split('if (!response.ok || !quote.available) {', 1)[1].split("return;", 1)[0]
        self.assertIn('quoteState = "unavailable"', unavailable)
        self.assertNotIn("supply.disabled", unavailable)
        self.assertNotIn("supply.checked = false", unavailable)
        self.assertIn('quoteState = "available"', script)
        self.assertNotIn("supply.checked = wanted", script)

        submit_guard = script.split('form.addEventListener("submit",', 1)[1].split("});", 1)[0]
        self.assertIn('supply.checked && quoteState === "unavailable"', submit_guard)
        self.assertIn("event.preventDefault()", submit_guard)
        self.assertIn('supply.addEventListener("change"', script)
        self.assertIn("prepare_supply_snapshot(", self.read("app/services/dungeon_service.py"))
        self.assertIn('supply_selected=(form.get("supply") or [""])[0] == "1"', self.read("app/routes/dungeon_routes.py"))

    def test_async_navigation_rebinds_regional_actions_and_surfaces_request_failures(self):
        main = self.read("app/static/js/main.js")
        supply = self.read("app/static/js/regional-supply.js")
        base = self.read("app/templates/base.html")
        self.assertIn("window.initializeRegionalSupply?.(currentMain)", main)
        self.assertLess(main.index("restoreGameFormState(formState);"), main.index("window.initializeRegionalSupply?.(currentMain)"))
        self.assertIn('window.initializeRegionalSupply = (root = document) =>', supply)
        self.assertIn('form.dataset.regionalSupplyInitialized === "true"', supply)
        self.assertIn('document.addEventListener("DOMContentLoaded", () => window.initializeRegionalSupply())', supply)
        self.assertIn('event.target.closest("[data-start-without-supply]")', supply)
        self.assertIn('supply.checked = false', supply)
        self.assertIn('function getFormSubmitAction(form, submitter)', main)
        self.assertIn('submitter && submitter.hasAttribute("formaction")', main)
        self.assertNotIn('submitter?.formAction || form.action', main)
        self.assertIn('"X-GIM-Diagnostic-ID": diagnosticId', main)
        self.assertIn('data-client-action-error', main)
        self.assertIn('window.reportGameplayClientFailure?.(getFormSubmitAction(form, submitter), diagnosticId)', main)
        self.assertIn('/desktop/api/diagnostics/client-error', main)
        self.assertIn('/desktop/api/diagnostics/client-event', main)
        self.assertIn('"submit_started"', main)
        self.assertIn('"click_received"', main)
        self.assertIn('form.dataset.gimDiagnosticId = diagnosticId', main)
        self.assertIn('form.dataset.gimDiagnosticId || createGameplayDiagnosticId()', main)
        self.assertIn('window.reportGameplayClientFailure?.(form.dataset.supplyQuoteUrl, diagnosticId)', supply)
        self.assertNotIn('await window.reportGameplayClientFailure?.(getFormSubmitAction(form, submitter), diagnosticId, "submit_started")', main)
        self.assertIn("signal: controller.signal", main)
        self.assertIn("controller.abort(), 750", main)
        submit_catch = main.split('} catch (error) {', 1)[1].split('\n  }\n});', 1)[0]
        self.assertNotIn('form.submit()', submit_catch)
        self.assertRegex(base, r"main\.css.*?\?v=20\d{6}-\d+")
        self.assertRegex(base, r"/js/main\.js.*?\?v=20261209-4")
        self.assertIn("/js/equipment-details.js') }}?v=20261209-4", base)

    def test_gathering_assignment_feedback_and_accessible_offline_and_class_guides(self):
        gathering = self.read("app/templates/gathering/index.html")
        route = self.read("app/routes/gathering_routes.py")
        self.assertIn('action="/gathering/assign"', gathering)
        self.assertIn('name="mercenary_id"', gathering)
        self.assertIn('name="resource_family"', gathering)
        self.assertIn('message=Designa%C3%A7%C3%A3o+iniciada.', route)
        self.assertIn("assign_worker(db, guild", route)

        base = self.read("app/templates/base.html")
        self.assertIn("Estamina {{ stamina_label }} / 8h", base)
        self.assertIn("2h de estamina por 1h online", base)
        self.assertIn("Próxima recarga de 2h em", base)
        self.assertIn('aria-describedby="offline-stamina-description"', base)
        offline_css = self.read("app/static/css/main.css")
        self.assertIn(".offline-help[open] .offline-help__popover", offline_css)
        self.assertNotIn(".offline-action:hover .offline-help__popover", offline_css)
        self.assertNotIn(".offline-action:focus-within .offline-help__popover", offline_css)
        self.assertIn("offline-help__popover", offline_css)

        classes = self.read("app/templates/classes/index.html")
        self.assertIn('class="guide-index classes-guide-index"', classes)
        for anchor in ("classes", "habilidades", "atributos", "combinacoes", "coleta", "dungeons"):
            self.assertIn(f'id="guia-{anchor}"', classes)
        class_guide_js = self.read("app/static/js/main.js")
        self.assertIn("aria-current", class_guide_js)
        self.assertIn("nav.scrollTo({ left: nav.scrollLeft", class_guide_js)
        self.assertNotIn("link.scrollIntoView", class_guide_js)
        self.assertIn("dismissHeaderPopoverOnEscape", self.read("app/static/js/main.js"))
        self.assertIn("initializeHeaderPopovers(currentTopbar)", self.read("app/static/js/main.js"))
        self.assertIn("prefers-reduced-motion: reduce", self.read("app/static/css/main.css"))

    def test_gathering_live_status_polls_and_updates_counts_without_a_reload(self):
        gathering = self.read("app/templates/gathering/index.html")
        script = self.read("app/static/js/gathering-cycle.js")
        self.assertIn('data-gathering-status-url="/gathering/status"', gathering)
        self.assertIn('data-gathering-family-count="{{ family }}"', gathering)
        self.assertIn('fetch(page.dataset.gatheringStatusUrl', script)
        self.assertIn('const page = document.querySelector("[data-gathering-status-url]");', script)
        self.assertIn('if (!page.isConnected || document.querySelector("[data-gathering-status-url]") !== page) return;', script)
        self.assertIn('window.setInterval(refreshGatheringStatus, 15000)', script)
        self.assertIn('counter.textContent = String(quantity)', script)
        self.assertIn('Object.prototype.hasOwnProperty.call(state.inventory_by_family, family)', script)
        self.assertIn('const displayedUsed = Math.min(used, capacity)', script)
        self.assertIn('typeof value === "number" && Number.isFinite(value)', script)
        self.assertIn('typeof assignment.capacity_paused !== "boolean"', script)
        self.assertIn('cycleUpdaters.get(cycle)?.(assignment.progress_seconds)', script)
        evolution_css = self.read("app/static/css/desktop-evolution.css")
        self.assertIn('.evolution-status[hidden] { display: none !important; }', evolution_css)
        self.assertIn('color: var(--e-blue, var(--blue))', evolution_css)

    def test_naive_sqlite_utc_timestamps_are_parsed_as_utc(self):
        main = self.read("app/static/js/main.js")
        regional = self.read("app/static/js/evolution-dialogs.js")
        supply = self.read("app/static/js/regional-supply.js")
        self.assertIn("`${raw}Z`", main)
        self.assertIn("window.parseUtcTimestamp", regional)
        self.assertIn("window.parseUtcTimestamp", supply)
        self.assertIn('utc_iso(cycle.ends_at_utc)', self.read("app/templates/regional/index.html"))
        regional_actions = self.read("app/templates/components/regional_offer_actions.html")
        self.assertIn('utc_iso(offer.supply_preparation_started_at_utc)', regional_actions)
        self.assertIn("as_utc(event.priority_ends_at_utc).isoformat()", self.read("app/core/dependencies.py"))

    def test_offline_stamina_status_polls_live_preview_without_refresh(self):
        base = self.read("app/templates/base.html")
        script = self.read("app/static/js/offline-stamina.js")
        route = self.read("app/desktop/routes.py")
        clock = self.read("app/desktop/clock_guard.py")
        self.assertIn('data-offline-stamina-value', base)
        self.assertIn('data-offline-stamina-next', base)
        self.assertIn('window.setInterval(refresh, 15000)', script)
        self.assertIn('fetch("/desktop/api/stamina-status"', script)
        self.assertIn('@router.get("/api/stamina-status")', route)
        self.assertIn("preview_active_stamina", clock)
        self.assertIn("project_stamina_after_active_seconds", clock)

    def test_blacksmith_shows_effective_craft_cost_and_explains_when_it_changes(self):
        blacksmith = self.read("app/templates/blacksmith/index.html")
        guide = self.read("app/templates/guide/index.html")
        service = self.read("app/services/crafting_service.py")
        css = self.read("app/static/css/main.css")
        self.assertIn("Total ao fabricar: <strong>{{ recipe.effective_gold_cost }} ouro</strong>", blacksmith)
        self.assertIn("o valor da receita é sempre o exato débito", blacksmith)
        self.assertIn('class="blacksmith-craft-action"', blacksmith)
        self.assertIn("availability.materials_ready", blacksmith)
        self.assertIn('class="blacksmith-cost-details"', blacksmith)
        self.assertIn('class="salvage-history-list"', blacksmith)
        self.assertIn('class="salvage-item-return"', blacksmith)
        locked_slot = css.split(".salvage-slot-card.is-locked {", 1)[1].split("}", 1)[0]
        self.assertIn("min-height: 0", locked_slot)
        self.assertNotIn("opacity:", locked_slot)
        self.assertIn("total de ouro de cada receita aparece na oficina", guide)
        self.assertIn("recipe.effective_gold_cost = _effective_recipe_gold_cost", service)
        self.assertIn("resources.gold -= gold_cost", service)

    def test_workshop_presentation_uses_service_requirements_and_distinguishes_capacity(self):
        workshop = self.read("app/templates/workshops/index.html")
        service = self.read("app/services/workshop_service.py")
        css = self.read("app/static/css/main.css")

        self.assertIn("{{ requirements.meat }} Carnes + {{ requirements.herb }} Ervas", workshop)
        self.assertIn("data-meat-per-kit=\"{{ requirements.meat }}\"", workshop)
        self.assertIn("data-herbs-per-kit=\"{{ requirements.herb }}\"", workshop)
        self.assertIn("{{ material_shortfalls.meat }}", workshop)
        self.assertIn("{{ warehouse_usage }}/{{ warehouse_capacity }}", workshop)
        self.assertIn('class="evolution-status evolution-status--paused"', workshop)
        self.assertIn('class="workshop-batch-form"', workshop)
        self.assertIn('"warehouse_limited": warehouse_limited', service)
        self.assertIn(".workshop-blocked-reason", css)

    def test_market_max_explains_stock_and_slots_without_a_rolling_quota(self):
        template = self.read("app/templates/market/index.html")
        guide = self.read("app/templates/guide/index.html")
        admin = self.read("app/templates/admin/index.html")
        css = self.read("app/static/css/main.css")
        service = self.read("app/services/market_service.py")
        self.assertIn("estoque disponível e os espaços livres do Mercado", template)
        self.assertIn("todos os espaços de venda estão ocupados", template)
        self.assertIn("considerando o estoque disponível", template)
        self.assertIn("Sem cota por período", admin)
        self.assertNotIn("material_sale_quota", template + service)
        self.assertNotIn("24 horas", guide)
        self.assertIn("overflow-wrap: anywhere", css)


if __name__ == "__main__":
    unittest.main()
