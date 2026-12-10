import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.routes.mercenary_routes import _preserved_equipment_selection


ROOT = Path(__file__).resolve().parents[1]


class Dev012PresentationContractTests(unittest.TestCase):
    def test_dock_heading_and_equipment_details_have_local_spacing(self):
        template = (ROOT / "app/templates/docks/index.html").read_text(encoding="utf-8")
        css = (ROOT / "app/static/css/main.css").read_text(encoding="utf-8")
        heading = template.split('<header class="dock-merchant-heading">', 1)[1].split("</header>", 1)[0]
        self.assertIn("Tempo restante da rotação:", heading)
        self.assertNotIn("card-icon", heading)
        self.assertRegex(css, r"\.dock-summary \+ \.merchant-grid\s*\{[^}]*margin-block-start:")
        self.assertRegex(css, r"\.dock-merchant-heading\s*\{[^}]*text-align:\s*left")

    def test_equipment_card_prioritizes_refinement_level_attributes_and_comparison(self):
        template = (ROOT / "app/templates/mercenaries/detail.html").read_text(encoding="utf-8")
        card = template.split('<span class="equipment-picker-option__content">', 1)[1].split("</label>", 1)[0]
        self.assertIn("<strong>{{ item.display_name }} +{{ item.upgrade_level }}</strong>", card)
        self.assertIn("<small>Nível mínimo {{ item.required_level }}</small>", card)
        self.assertIn('class="equipment-picker-option__attributes">Atributos:', card)
        self.assertIn("<strong>Comparação:", card)
        self.assertNotIn("class_restriction_label", card)

    def test_market_material_estimates_precede_the_sale_controls_and_preserve_unavailable_state(self):
        template = (ROOT / "app/templates/market/index.html").read_text(encoding="utf-8")
        css = (ROOT / "app/static/css/desktop-theme.css").read_text(encoding="utf-8")
        material_form = template.split('class="market-material-form"', 1)[1].split("</form>", 1)[0]

        self.assertLess(material_form.index("market-sell-summary"), material_form.index("market-quantity-label"))
        self.assertLess(material_form.index("market-sell-summary"), material_form.index("market-sell-button"))
        self.assertIn("Preço por unidade", material_form)
        self.assertIn("Total para a quantidade atual", material_form)
        self.assertIn("Prazo estimado", material_form)
        self.assertIn("Indisponível", material_form)
        self.assertRegex(material_form, r"item\.market_unit_value is none.*?disabled")
        self.assertIn("container-type: inline-size", css)
        self.assertIn(".market-material-form .market-sell-summary", css)

    def test_dock_offer_grid_uses_useful_width_and_places_total_before_purchase(self):
        template = (ROOT / "app/templates/docks/index.html").read_text(encoding="utf-8")
        css = (ROOT / "app/static/css/desktop-theme.css").read_text(encoding="utf-8")
        offer = template.split("data-dock-offer", 1)[1].split("</article>", 1)[0]
        buy_form = offer.split('class="buy-form"', 1)[1].split("</form>", 1)[0]

        self.assertLess(buy_form.index("data-dock-total"), buy_form.index('<button type="submit" data-dock-buy '))
        self.assertIn("Preço por unidade", offer)
        self.assertIn("Tempo restante da rotação:", template)
        self.assertIn('.merchant-card { container-type: inline-size; container-name: dock-merchant; }', css)
        self.assertIn("@container dock-merchant (min-width: 640px)", css)
        self.assertIn("repeat(2, minmax(312px, 1fr))", css)
        self.assertIn("@container dock-merchant (max-width: 420px)", css)

    def test_building_costs_end_before_the_current_and_next_effects(self):
        template = (ROOT / "app/templates/buildings/index.html").read_text(encoding="utf-8")
        css = (ROOT / "app/static/css/desktop-theme.css").read_text(encoding="utf-8")
        housing = template.split('class="panel building-card" data-building-effect=', 1)[1].split("</article>", 1)[0]

        costs = housing.index('aria-label="Custo para o próximo nível"')
        benefit = housing.index("Benefício atual")
        next_effect = housing.index("Próximo marco")
        self.assertLess(costs, benefit)
        self.assertLess(benefit, next_effect)
        self.assertIn("data-building-effect", template)
        card_css = re.search(r"\.building-card\[data-building-effect\] \.building-body \.form-stack \{([^}]*)\}", css)
        self.assertIsNotNone(card_css)
        self.assertIn("12px", card_css.group(1))

    def test_vigil_team_keeps_rarity_and_status_distinct_and_groups_existing_actions(self):
        component = (ROOT / "app/templates/components/regional_offer_actions.html").read_text(encoding="utf-8")
        regional_supply = (ROOT / "app/static/js/regional-supply.js").read_text(encoding="utf-8")
        navigation = (ROOT / "app/services/navigation_work_status_service.py").read_text(encoding="utf-8")
        css = (ROOT / "app/static/css/desktop-evolution.css").read_text(encoding="utf-8")
        main_css = (ROOT / "app/static/css/main.css").read_text(encoding="utf-8")
        vigil = (ROOT / "app/templates/regional/index.html").read_text(encoding="utf-8")

        self.assertGreaterEqual(component.count('data-rarity="{{ mercenary.rarity or \'\' }}"'), 3)
        self.assertIn('class="regional-team-unavailable" data-rarity=', component)
        self.assertIn('class="regional-supply-actions"', component)
        self.assertIn('value="prepared"', component)
        self.assertIn('value="none"', component)
        self.assertIn("offer.prepared_team_can_start", component)
        self.assertIn("Preparação concluída · equipe indisponível", component)
        self.assertIn("Preparação concluída · equipe indisponível", regional_supply)
        self.assertIn('"blocked": blocked_count', navigation)
        self.assertIn('.nav-work-indicator[data-state="blocked"]', main_css)
        self.assertIn("solid var(--team-rarity-border,", css)
        self.assertIn("dashed var(--team-rarity-border,", css)
        for rarity in ("common", "uncommon", "rare", "epic", "legendary", "mythic"):
            self.assertRegex(css, rf'\.regional-team-member\[data-rarity="{rarity}"\][^{{]*{{\s*--team-rarity-border:')
        self.assertIn(".regional-team-member:focus-within { outline: 3px solid var(--e-gold-soft); outline-offset: 3px; }", css)
        self.assertIn("gap: 8px", css)
        self.assertIn('href="/guide#vigilia-regional"', vigil)

    def test_portal_cooldown_countdown_is_labeled_as_remaining_time(self):
        events = (ROOT / "app/templates/regional/events.html").read_text(encoding="utf-8")
        self.assertIn("Tempo restante do cooldown:", events)
        self.assertIn('data-evolution-countdown="{{ portal_spawn_status.cooldown_until_iso }}"', events)
        self.assertNotIn("<p>Cooldown até", events)

    def test_guide_portal_rules_have_a_stable_index_anchor_and_are_the_markdown_source(self):
        guide = (ROOT / "app/templates/guide/index.html").read_text(encoding="utf-8")
        events = (ROOT / "app/templates/regional/events.html").read_text(encoding="utf-8")
        markdown_export = (ROOT / "app/routes/guide_routes.py").read_text(encoding="utf-8")
        section = guide.split('id="portal-proxima-tentativa"', 1)[1].split("</article>", 1)[0]

        self.assertIn('href="#portal-proxima-tentativa"', guide)
        self.assertIn('href="/guide#portal-proxima-tentativa"', events)
        self.assertIn("portal_spawn_rules.base_chance_pp", section)
        self.assertIn("portal_spawn_rules.failure_increment_pp", section)
        self.assertIn("portal_spawn_rules.total_chance_cap_pp", section)
        self.assertIn("portal_spawn_rules.cooldown_hours", section)
        self.assertIn("portal_spawn_rules.entry_window_hours", section)
        self.assertIn('name="guide/index.html"', markdown_export)
        self.assertIn("_GuideMarkdownParser", markdown_export)

    def test_equipment_dialog_has_one_authoritative_post_and_the_service_exposes_real_instances(self):
        template = (ROOT / "app/templates/mercenaries/detail.html").read_text(encoding="utf-8")
        script = (ROOT / "app/static/js/equipment-details.js").read_text(encoding="utf-8")
        main = (ROOT / "app/static/js/main.js").read_text(encoding="utf-8")
        service = (ROOT / "app/services/equipment_service.py").read_text(encoding="utf-8")
        detail = template.split('data-equipment-picker>', 1)[1].split("</dialog>", 1)[0]

        self.assertEqual(detail.count('method="post"'), 1)
        self.assertIn('name="item_instance_id"', detail)
        self.assertIn('type="radio"', detail)
        self.assertIn('name="replacement_item_instance_id"', detail)
        self.assertIn('data-equipment-picker-review-button', detail)
        self.assertIn('data-equipment-picker-confirm', detail)
        self.assertIn("item.equipment_bonus_groups_view", detail)
        self.assertIn("bonus.total_value", detail)
        self.assertIn('data-equipment-action-result', template)
        self.assertIn('event.submitter !== confirmButton', script)
        self.assertIn("window.initializeEquipmentPicker?.(currentMain);", main)
        self.assertIn("window.initializeEquipmentPicker = initializeEquipmentPicker;", script)
        self.assertIn("can_use_off_hand_weapon(mercenary)", service)
        self.assertIn("can_use_shield(mercenary)", service)
        self.assertIn("replacement_candidate_ids", service)

    def test_equipment_instance_labels_only_disambiguate_duplicate_name_and_refinement(self):
        from app.services.mercenary_service import annotate_duplicate_equipment

        items = [
            SimpleNamespace(id=1, display_name="Anel", upgrade_level=0),
            SimpleNamespace(id=2, display_name="Anel", upgrade_level=0),
            SimpleNamespace(id=3, display_name="Anel", upgrade_level=1),
            SimpleNamespace(id=4, display_name="Espada", upgrade_level=0),
        ]
        annotate_duplicate_equipment(items)
        self.assertEqual([item.needs_instance_label for item in items], [True, True, False, False])
        from jinja2 import Template
        source = (ROOT / "app/templates/mercenaries/detail.html").read_text(encoding="utf-8")
        line = next(line for line in source.splitlines() if "item.needs_instance_label" in line)
        rendered = [Template(line).render(item=item).strip() for item in items]
        self.assertIn("Instância #1", rendered[0])
        self.assertIn("Instância #2", rendered[1])
        self.assertEqual(rendered[2:], ["", ""])

    def test_equipment_error_preserves_only_still_available_item_and_valid_replacement(self):
        context = {"available_equipment": [
            SimpleNamespace(id=44, replacement_required=True, replacement_candidate_ids=[12, 13]),
            SimpleNamespace(id=45, replacement_required=False, replacement_candidate_ids=[]),
        ]}

        self.assertEqual(_preserved_equipment_selection(context, "44", "13"), (44, 13))
        self.assertEqual(_preserved_equipment_selection(context, "44", "999"), (44, None))
        self.assertEqual(_preserved_equipment_selection(context, "45", "12"), (45, None))
        self.assertEqual(_preserved_equipment_selection(context, "999", "13"), (None, None))


if __name__ == "__main__":
    unittest.main()
