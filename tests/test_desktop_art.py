import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from jinja2 import Environment, FileSystemLoader


ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app" / "static"
ART_ROOT = STATIC / "assets" / "desktop"


class DesktopArtIntegrationTests(unittest.TestCase):
    def test_regional_events_template_exposes_review_revision_and_stable_summary_focus(self):
        template = (ROOT / "app" / "templates" / "regional" / "events.html").read_text(encoding="utf-8")
        self.assertIn('data-review-token="{{ regional_events_review_token }}"', template)
        self.assertIn('id="portal-next-attempt-summary"', template)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the JavaScript queue regression.")
    def test_initial_and_partial_regional_notices_are_sorted_before_opening(self):
        script = r"""
const fs = require('fs');
const source = fs.readFileSync(process.argv[1], 'utf8');
const match = source.match(/const startupModalQueue = \(\(\) => \{[\s\S]*?\n\}\)\(\);/);
if (!match) throw new Error('startupModalQueue is missing');
const opened = [];
class FakeDialog {
  constructor(id) { this.id = id; this.open = false; this.listeners = {}; }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  showModal() { this.open = true; opened.push(this.id); }
  close() { this.open = false; this.listeners.close?.(); }
}
const queue = new Function('HTMLDialogElement', `${match[0]}; return startupModalQueue;`)(FakeDialog);
const rebellion = new FakeDialog('rebellion');
const portal = new FakeDialog('portal');
queue.enqueueMany([
  {dialog: rebellion, priority: 2, deadline: 200},
  {dialog: portal, priority: 2, deadline: 100},
]);
if (opened.join(',') !== 'portal') throw new Error(`initial order: ${opened}`);
portal.close();
if (opened.join(',') !== 'portal,rebellion') throw new Error(`queued order: ${opened}`);
rebellion.close();
const earlierRebellion = new FakeDialog('earlier-rebellion');
const laterPortal = new FakeDialog('later-portal');
queue.enqueueMany([
  {dialog: earlierRebellion, priority: 2, deadline: 100},
  {dialog: laterPortal, priority: 2, deadline: 200},
]);
if (opened.at(-1) !== 'earlier-rebellion') throw new Error(`earlier-rebellion order: ${opened}`);
earlierRebellion.close();
if (opened.at(-1) !== 'later-portal') throw new Error(`later-portal order: ${opened}`);
laterPortal.close();

const oldPortal = new FakeDialog('old-portal');
const laterRebellion = new FakeDialog('later-rebellion');
queue.enqueueMany([
  {dialog: oldPortal, priority: 2, deadline: 50},
  {dialog: laterRebellion, priority: 2, deadline: 300},
]);
queue.beginBatch();
queue.remove(oldPortal);
const replacementPortal = new FakeDialog('replacement-portal');
queue.enqueue(replacementPortal, 2, 25);
queue.endBatch();
if (opened.at(-1) !== 'replacement-portal') throw new Error(`partial-navigation order: ${opened}`);
"""
        result = subprocess.run(
            [shutil.which("node"), "-e", script, str(STATIC / "js" / "main.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the JavaScript identity regression.")
    def test_regional_notice_replaces_a_different_event_of_the_same_type(self):
        script = r"""
const fs = require('fs');
const source = fs.readFileSync(process.argv[1], 'utf8');
const match = source.match(/function regionalNoticeMatches\(current, replacement\) \{[\s\S]*?\n\}/);
if (!match) throw new Error('regionalNoticeMatches helper is missing');
const matches = new Function(`${match[0]}; return regionalNoticeMatches;`)();
const first = {dataset: {eventId: 'event-a', eventDeadline: '2030-01-01T01:00:00Z'}};
const sameEvent = {dataset: {eventId: 'event-a', eventDeadline: '2030-01-01T01:00:00Z'}};
const nextEvent = {dataset: {eventId: 'event-b', eventDeadline: '2030-01-01T02:00:00Z'}};
const changedDeadline = {dataset: {eventId: 'event-a', eventDeadline: '2030-01-01T03:00:00Z'}};
if (!matches(first, sameEvent) || matches(first, nextEvent) || matches(first, changedDeadline)) process.exit(1);
"""
        result = subprocess.run(
            [shutil.which("node"), "-e", script, str(STATIC / "js" / "main.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the market estimate regression.")
    def test_market_estimates_initialize_for_replaced_game_content(self):
        main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")
        replacement = main.split("function replaceGameContent(", 1)[1].split("function regionalNoticeMatches(", 1)[0]
        self.assertLess(replacement.index("currentMain.innerHTML = incomingMain.innerHTML"), replacement.index("initializeMarketEstimates(currentMain)"))

        script = r"""
const fs = require('fs');
const source = fs.readFileSync(process.argv[1], 'utf8');
const format = source.match(/const formatMarketEstimate = \(seconds\) => \{[\s\S]*?\n\};/);
const update = source.match(/function updateMarketEstimate\(node\) \{[\s\S]*?\n\}/);
const initialize = source.match(/function initializeMarketEstimates\(root = document\) \{[\s\S]*?\n\}/);
if (!format || !update || !initialize) throw new Error('Market estimate helpers are missing');
const helpers = new Function(`${format[0]}; ${update[0]}; ${initialize[0]}; return {initializeMarketEstimates, updateMarketEstimate};`)();
const node = {dataset: {durationBase: '10', timeReduction: '20'}, textContent: '', closest: () => form};
const quantity = {value: '3', min: '1', max: '10', step: '1'};
const total = {textContent: ''};
const sellButton = {dataset: {}, disabled: false};
const form = {
  dataset: {unitPrice: '2'},
  querySelector: (selector) => selector === '[data-market-quantity]' ? quantity
    : selector === '[data-market-total]' ? total
      : selector === '.market-sell-button' ? sellButton : null,
  querySelectorAll: () => [node],
};
const replacementRoot = {querySelectorAll: (selector) => selector === '[data-market-estimate]' ? [node] : []};
helpers.initializeMarketEstimates(replacementRoot);
if (node.textContent !== 'Prazo estimado: 24 s.') throw new Error(node.textContent);
if (/Base antes da redução|redução do Mercado/.test(node.textContent)) throw new Error(node.textContent);
const equipmentNode = {dataset: {durationBase: '600', timeReduction: '25'}, textContent: '', closest: () => equipmentForm};
const equipmentForm = {dataset: {}, querySelector: () => null, querySelectorAll: () => [equipmentNode]};
helpers.updateMarketEstimate(equipmentNode);
if (equipmentNode.textContent !== 'Prazo estimado: 7 min 30 s.') throw new Error(equipmentNode.textContent);
if (/Base antes da redução|redução do Mercado/.test(equipmentNode.textContent)) throw new Error(equipmentNode.textContent);
""";
        result = subprocess.run(
            [shutil.which("node"), "-e", script, str(STATIC / "js" / "main.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_desktop_art_reapplies_to_replaced_game_content_without_duplicate_decorations(self):
        script = (STATIC / "js" / "desktop-art.js").read_text(encoding="utf-8")
        main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")

        self.assertIn("window.GIMApplyDesktopArt = applyDesktopArt", script)
        self.assertIn("async function applyDesktopArt(root = document)", script)
        self.assertIn('element.querySelector(".desktop-entity-art")', script)
        self.assertIn('element.querySelector(".desktop-resource-art")', script)
        self.assertIn('window.GIMApplyDesktopArt?.(document)', main)

    def test_regional_event_notices_use_persisted_pending_states_and_reenter_vigil(self):
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
        main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")
        dialogs = (STATIC / "js" / "evolution-dialogs.js").read_text(encoding="utf-8")
        theme = (STATIC / "css" / "desktop-evolution.css").read_text(encoding="utf-8")

        self.assertIn("request.url.path in ['/regional', '/regional/events'] and pending_rebellion_invite", base)
        self.assertIn("request.url.path in ['/regional', '/regional/events'] and pending_portal_notice", base)
        for asset in ("regional-rebellion.webp", "rebellion-shield.png", "dimensional-portal.webp", "portal-gate.png"):
            self.assertIn(asset, base)
        self.assertIn("Aceitar convite", base)
        self.assertIn("Delegar à CPU", base)
        portal_dialog = base.split('id="regional-portal-notice"', 1)[1].split("</dialog>", 1)[0]
        self.assertNotIn('name="decision"', portal_dialog)
        self.assertIn("uma entrada", portal_dialog)
        self.assertIn("syncRegionalEventNoticeDialogs(parsedDocument, Boolean(nextUrl.hash))", main)
        self.assertIn("window.GIMEnqueueRegionalNotice?.(dialog)", main)
        self.assertIn("modalQueue?.beginBatch?.()", main)
        self.assertIn("modalQueue?.endBatch?.()", main)
        self.assertIn("window.GIMEnqueueRegionalNotices(document.querySelectorAll", dialogs)
        self.assertIn("regionalNoticeMatches(current, replacement)", main)
        self.assertIn("modalQueue?.remove(current)", main)
        self.assertIn("deadline - right.deadline", main)
        self.assertIn('setInterval(() => {\n    if (!tableBody.isConnected) return;', main)
        self.assertIn('document.visibilityState === "hidden"', main)
        self.assertIn("dialog.dataset.eventDeadline", dialogs)
        self.assertIn(
            "scroll-margin-top: calc(var(--game-sticky-topbar-height, 0px) + 12px)",
            theme,
        )
        self.assertIn("getBoundingClientRect().height", main)
        self.assertIn("new ResizeObserver", main)
        self.assertIn("--regional-event-sticky-topbar-height", main)
        self.assertNotIn("@media (min-width: 1101px)", theme)
        self.assertNotIn("scroll-margin-top: 100px", theme)
        self.assertIn("@media (prefers-reduced-motion: reduce)", theme)
        self.assertIn(".regional-event-notice *", theme)

    def test_regional_events_show_authoritative_portal_attempt_breakdown(self):
        route = (ROOT / "app" / "routes" / "regional_routes.py").read_text(encoding="utf-8")
        template = (ROOT / "app" / "templates" / "regional" / "events.html").read_text(encoding="utf-8")

        self.assertIn("portal_spawn_status_for_region(", route)
        self.assertIn("portal_spawn_status.effective_chance_pp", template)
        self.assertIn("portal_spawn_status.base_chance_pp", template)
        self.assertIn("portal_spawn_status.failure_bonus_pp", template)
        self.assertIn("portal_spawn_status.explorer_bonus_pp", template)
        self.assertIn("portal_spawn_status.maximum_failure_stacks", template)
        self.assertIn("portal_spawn_status.failure_cap_reached", template)
        self.assertIn("portal_spawn_status.cooldown_until_iso", template)
        self.assertIn("portal_spawn_status.unavailable_label", template)
        self.assertIn("não garante o surgimento", template)

    def test_regional_event_action_contrast_and_notice_link_targets(self):
        css = (STATIC / "css" / "desktop-evolution.css").read_text(encoding="utf-8")

        for selector in (
            '.regional-events-page a.evolution-button--primary[href="/dungeons"]',
            '.regional-event-history a.evolution-button--primary[href="/dungeons"]',
        ):
            self.assertIn(selector, css)
        self.assertIn(".regional-events-page a.evolution-button--primary[href=\"/dungeons\"]:hover", css)
        self.assertIn(".regional-events-page a.evolution-button--primary[href=\"/dungeons\"]:focus-visible", css)
        self.assertIn(".regional-event-history a.evolution-button--primary[href=\"/dungeons\"]:hover", css)
        self.assertIn(".regional-event-history a.evolution-button--primary[href=\"/dungeons\"]:focus-visible", css)
        self.assertIn(".regional-event-notice .regional-rebellion-dialog__details", css)
        self.assertIn("display: inline-flex", css)
        self.assertIn("min-height: 40px", css)

        def luminance(color):
            channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
            linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4 for channel in channels]
            return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))

        foreground = luminance("#152025")
        for background in ("#e6b965", "#f5d798"):
            ratio = (max(foreground, luminance(background)) + 0.05) / (min(foreground, luminance(background)) + 0.05)
            self.assertGreaterEqual(ratio, 4.5, f"contrast for {background}: {ratio:.3f}:1")

    def test_portal_notice_primary_cta_overrides_global_link_color_in_all_states(self):
        css = (STATIC / "css" / "desktop-evolution.css").read_text(encoding="utf-8")
        theme = (STATIC / "css" / "desktop-theme.css").read_text(encoding="utf-8")
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")

        portal_dialog = base.split('id="regional-portal-notice"', 1)[1].split("</dialog>", 1)[0]
        self.assertIn('class="evolution-button evolution-button--primary"', portal_dialog)
        self.assertIn('href="/regional/events?section=portals#regional-event-{{ pending_portal_notice.event_id }}"', portal_dialog)
        self.assertIn("data-async-navigation data-regional-notice-close", portal_dialog)
        self.assertIn('id="regional-rebellion-notice"', base)
        self.assertIn("desktop-evolution.css') }}?v=20261209-3", base)

        self.assertIn('body[data-app-mode="desktop"] a', theme)
        self.assertLess(base.index("desktop-theme.css"), base.index("desktop-evolution.css"))
        selector = (
            r"#regional-portal-notice\s+\.regional-rebellion-dialog__actions\s*>\s*a\.evolution-button--primary\s*,"
            r"\s*#regional-portal-notice\s+\.regional-rebellion-dialog__actions\s*>\s*a\.evolution-button--primary:hover\s*,"
            r"\s*#regional-portal-notice\s+\.regional-rebellion-dialog__actions\s*>\s*a\.evolution-button--primary:focus-visible"
        )
        rule = re.search(selector + r"\s*\{(?P<body>[^}]*)\}", css)
        self.assertIsNotNone(rule)
        declarations = rule.group("body")
        self.assertIn("color: #152025", declarations)
        self.assertIn("border-color: #152025", declarations)
        self.assertGreater(rule.start(), css.index(".evolution-button--primary:hover"))
        self.assertIn(".evolution-button--primary { color: #152025; background: var(--e-gold); border-color: var(--e-gold); }", css)
        self.assertIn(".evolution-button--primary:hover { background: var(--e-gold-soft); }", css)
        self.assertIn(".regional-portal-dialog { --e-gold: #8ed9d1; --e-gold-soft: #b6eee5;", css)
        self.assertIn(".evolution-dialog :focus-visible { outline: 3px solid var(--e-gold-soft); outline-offset: 3px; }", css)

        def luminance(color):
            channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
            linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4 for channel in channels]
            return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))

        def contrast_ratio(first, second):
            first_luminance = luminance(first)
            second_luminance = luminance(second)
            return (max(first_luminance, second_luminance) + 0.05) / (min(first_luminance, second_luminance) + 0.05)

        for background in ("#8ed9d1", "#b6eee5"):
            text_contrast = contrast_ratio("#152025", background)
            border_contrast = contrast_ratio("#152025", background)
            self.assertGreaterEqual(text_contrast, 4.5, f"text on {background}: {text_contrast:.3f}:1")
            self.assertGreaterEqual(border_contrast, 3.0, f"border on {background}: {border_contrast:.3f}:1")
        focus_contrast = contrast_ratio("#b6eee5", "#17272b")
        self.assertGreaterEqual(focus_contrast, 3.0, f"focus ring against portal dialog: {focus_contrast:.3f}:1")

    def test_regional_offer_modal_keeps_compact_header_and_scrollable_offer_body(self):
        regional = (ROOT / "app" / "templates" / "regional" / "index.html").read_text(encoding="utf-8")
        events = (ROOT / "app" / "templates" / "regional" / "events.html").read_text(encoding="utf-8")
        css = (STATIC / "css" / "desktop-evolution.css").read_text(encoding="utf-8")

        modal_match = re.search(
            r'<dialog class="evolution-dialog" id="offer-.*?</dialog>', regional, re.DOTALL
        )
        self.assertIsNotNone(modal_match)
        modal = modal_match.group(0)
        header_match = re.search(
            r'<form method="dialog" class="regional-offer-dialog__header">(.*?)</form>',
            modal,
            re.DOTALL,
        )
        body_match = re.search(
            r'<div class="regional-offer-dialog__body">(.*?)</div>\s*</dialog>',
            modal,
            re.DOTALL,
        )
        self.assertIsNotNone(header_match)
        self.assertIsNotNone(body_match)
        header = header_match.group(1)
        body = body_match.group(1)

        self.assertIn('class="evolution-dialog__close" aria-label="Fechar"', header)
        self.assertIn('class="evolution-eyebrow"', header)
        self.assertIn('id="offer-{{ offer.id }}-title"', header)
        self.assertNotIn("description_snapshot", header)
        self.assertNotIn("<dl>", header)
        self.assertIn('class="regional-offer-dialog__summary"', body)
        self.assertIn("offer.description_snapshot", body)
        self.assertLess(body.index("class=\"regional-offer-dialog__summary\""), body.index("drop_preview("))
        self.assertLess(body.index("drop_preview("), body.index("offer_action_form("))
        component = (ROOT / "app" / "templates" / "components" / "regional_offer_actions.html").read_text(encoding="utf-8")
        self.assertIn('method="post" action="/regional/offers/{{ offer.id }}/start"', component)
        self.assertIn('data-supply-quote-url="/regional/offers/{{ offer.id }}/supply-quote"', component)
        self.assertIn("offer_team_fieldset(offer, available_mercenaries)", component)
        self.assertIn('name="supply_mode"', component)
        self.assertIn('formaction="/regional/offers/{{ offer.id }}/prepare"', component)

        self.assertRegex(
            css,
            r'\.evolution-dialog\[id\^="offer-"\]\[open\]\s*\{[^}]*grid-template-rows:\s*auto minmax\(0, 1fr\)[^}]*overflow:\s*hidden',
        )
        self.assertRegex(
            css,
            r'\.evolution-dialog\[id\^="offer-"\]\s*>\s*\.regional-offer-dialog__body\s*\{[^}]*overflow-y:\s*auto[^}]*scroll-padding-block:\s*12px',
        )
        self.assertNotRegex(css, r'\.evolution-dialog\[id\^="offer-"\]\s*>\s*form:first-child\s*\{[^}]*position:\s*sticky')
        self.assertIn('.evolution-dialog[id^="report-"][open]', css)
        self.assertIn("offer_action_form(offer, available_mercenaries", events)

    def test_guide_catalog_uses_a_keyboard_accessible_local_scroller_in_desktop_shell(self):
        guide = (ROOT / "app" / "templates" / "guide" / "index.html").read_text(encoding="utf-8")
        theme = (STATIC / "css" / "desktop-theme.css").read_text(encoding="utf-8")
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
        catalog_section = guide.split('id="equipamentos-materiais"', 1)[1].split("</section>", 1)[0]

        wrapper = re.search(r'<div class="guide-catalog-table-wrap"[^>]*data-guide-catalog-wrap[^>]*>', catalog_section)
        self.assertIsNotNone(wrapper)
        wrapper_markup = wrapper.group(0)
        self.assertIn('role="region"', wrapper_markup)
        self.assertIn('aria-label="Catálogo de equipamentos e materiais;', wrapper_markup)
        self.assertIn('tabindex="0"', wrapper_markup)
        self.assertIn('data-guide-catalog-rows', catalog_section)
        self.assertEqual(catalog_section.count('<th scope="col">'), 6)
        self.assertIn('class="guide-catalog-controls" data-guide-filters', catalog_section)

        rule = re.search(
            r'body\[data-app-mode="desktop"\]\s+#equipamentos-materiais\s*>\s*\.guide-catalog-table-wrap\s*\{([^}]*)\}',
            theme,
        )
        self.assertIsNotNone(rule)
        declarations = rule.group(1)
        self.assertIn("width: 100%", declarations)
        self.assertIn("min-width: 0", declarations)
        self.assertIn("max-width: 100%", declarations)
        self.assertIn("overflow-x: auto", declarations)
        self.assertIn("overscroll-behavior-x: contain", declarations)
        self.assertRegex(theme, r'body\[data-app-mode="desktop"\]\s+#equipamentos-materiais\s*>\s*\.guide-catalog-table-wrap:focus-visible\s*\{[^}]*outline: 3px solid var\(--gold-2\)[^}]*outline-offset: 3px')
        self.assertIn("desktop-theme.css') }}?v=20261209-3", base)

    def test_desktop_ui_asset_references_resolve_through_the_art_manifest(self):
        manifest = json.loads((ART_ROOT / "manifest.json").read_text(encoding="utf-8"))
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
        navigation_routes = re.findall(r'<a href="(/[^"#]+)"[^>]*>.*?<span class="nav-icon">', base)

        self.assertEqual(len(navigation_routes), 23)
        self.assertEqual(set(navigation_routes), set(manifest["navigation"]))
        for route in navigation_routes:
            sprite_key = manifest["navigation"][route]
            with self.subTest(route=route, sprite=sprite_key):
                self.assertIn(sprite_key, manifest["sprites"])
                paths = manifest["sprites"][sprite_key]["paths"]
                sprite_path = paths.get("64") or paths.get("128")
                self.assertIsNotNone(sprite_path)
                self.assertTrue((ART_ROOT / sprite_path).is_file())

        for illustration_key in ("guild_hall", "tavern", "dungeon"):
            with self.subTest(illustration=illustration_key):
                self.assertTrue((ART_ROOT / manifest["assets"][illustration_key]["path"]).is_file())

    def test_desktop_art_only_loads_from_desktop_views(self):
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
        campaigns = (ROOT / "app" / "templates" / "desktop" / "campaigns.html").read_text(encoding="utf-8")

        self.assertIn("request.app.state.app_mode == 'desktop'", base)
        self.assertIn("/css/desktop-art.css", base)
        self.assertIn("/js/desktop-art.js", base)
        self.assertIn('data-app-mode="desktop"', campaigns)
        self.assertIn("/js/desktop-art.js", campaigns)

    def test_new_visual_system_and_operation_hierarchy_are_desktop_scoped(self):
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
        theme = (STATIC / "css" / "desktop-theme.css").read_text(encoding="utf-8")
        dashboard = (ROOT / "app" / "templates" / "dashboard.html").read_text(encoding="utf-8")
        missions = (ROOT / "app" / "templates" / "missions" / "index.html").read_text(encoding="utf-8")
        dungeons = (ROOT / "app" / "templates" / "dungeons" / "index.html").read_text(encoding="utf-8")

        self.assertIn("request.app.state.app_mode == 'desktop'", base)
        self.assertIn("/css/desktop-theme.css", base)
        self.assertIn('body[data-app-mode="desktop"]', theme)
        self.assertIn('font-family: "Segoe UI", Tahoma, sans-serif', theme)
        self.assertIn("--teal: #68c3b5", theme)
        self.assertIn("--gold: #e6b965", theme)
        self.assertIn("Gravada a cada ação concluída", base)
        self.assertNotIn('class="desktop-save-state" role="status"', base)
        self.assertIn("desktop-resource-row", dashboard)
        self.assertLess(dashboard.index("desktop-operations-band"), dashboard.index("Fundação da guilda"))
        self.assertIn("desktop-operations-intro", missions)
        self.assertIn("desktop-operations-intro", dungeons)

    def test_tavern_special_offer_badge_keeps_mercenary_rarity_color_in_desktop_theme(self):
        template = (ROOT / "app" / "templates" / "tavern" / "index.html").read_text(encoding="utf-8")
        main_css = (STATIC / "css" / "main.css").read_text(encoding="utf-8")
        desktop_theme = (STATIC / "css" / "desktop-theme.css").read_text(encoding="utf-8")

        self.assertIn(
            '<span class="rarity-badge rarity-{{ active_offer.rarity }}">{{ active_offer.rarity_label }}</span>',
            template,
        )
        self.assertIn(
            ".rarity-rare { --rarity-color: #5d9ed6; border-color: var(--rarity-color); color: #b9ddff; }",
            main_css,
        )
        desktop_badge = re.search(
            r'body\[data-app-mode="desktop"\]\s+\.rarity-badge\s*\{([^}]*)\}', desktop_theme,
        )
        self.assertIsNotNone(desktop_badge)
        self.assertIn("background: #1d3034", desktop_badge.group(1))
        self.assertNotIn("border-color:", desktop_badge.group(1))
        self.assertNotIn("color:", desktop_badge.group(1))

    def test_gathering_screen_uses_local_evolution_art_and_navigation(self):
        script = (STATIC / "js" / "desktop-art.js").read_text(encoding="utf-8")
        manifest = json.loads((ART_ROOT / "manifest.json").read_text(encoding="utf-8"))
        template = (ROOT / "app" / "templates" / "gathering" / "index.html").read_text(encoding="utf-8")
        self.assertIn('const navigationArt = manifest.navigation || {}', script)
        self.assertEqual(manifest["navigation"]["/gathering"], "nav-gathering")
        self.assertEqual(manifest["navigation"]["/regional"], "nav-regional")
        self.assertIn("evolution/illustrations/gathering-worksite.webp", template)
        self.assertIn("evolution/sprites/ui_64/gathering-kit.png", template)
        self.assertTrue((ART_ROOT / "evolution" / "illustrations" / "gathering-worksite.webp").is_file())
        self.assertTrue((ART_ROOT / "evolution" / "sprites" / "ui_64" / "gathering-kit.png").is_file())

    def test_narrow_desktop_shell_keeps_gameplay_navigation_reachable(self):
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
        theme = (STATIC / "css" / "desktop-theme.css").read_text(encoding="utf-8")

        self.assertIn('<details class="compact-navigation" open>', base)
        self.assertIn('<summary aria-label="Abrir navegação principal">', base)
        for route in ("/gathering", "/regional#events-title", "/codex"):
            with self.subTest(route=route):
                self.assertIn(f'href="{route}"', base)
        self.assertIn("@media (max-width: 980px)", theme)
        self.assertIn('.compact-navigation .sidebar-nav {', theme)
        self.assertIn('.compact-navigation[open] .sidebar-nav { display: grid; }', theme)
        self.assertIn('body[data-app-mode="desktop"] :focus-visible', theme)

    def test_desktop_sidebar_fills_available_height_and_keeps_long_navigation_scrollable(self):
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
        layout = (STATIC / "css" / "desktop-sidebar-layout.css").read_text(encoding="utf-8")
        theme = (STATIC / "css" / "desktop-theme.css").read_text(encoding="utf-8")
        art = (STATIC / "js" / "desktop-art.js").read_text(encoding="utf-8")
        art_css = (STATIC / "css" / "desktop-art.css").read_text(encoding="utf-8")

        self.assertIn("/css/desktop-sidebar-layout.css", base)
        self.assertIn("height: 100dvh", layout)
        self.assertIn("min-height: 0", layout)
        self.assertIn("body[data-app-mode=\"desktop\"] .sidebar {", layout)
        self.assertIn("overflow-y: auto", layout)
        self.assertIn("sidebar::-webkit-scrollbar-thumb", layout)
        self.assertIn("flex: 0 0 auto", layout)
        self.assertIn("overflow: visible", layout)
        self.assertIn("overscroll-behavior: contain", layout)
        self.assertIn("scrollbar-color: #607f80 #101a1d", layout)
        self.assertIn("compact-navigation .sidebar-nav {", layout)
        self.assertIn("@media (max-width: 980px)", layout)
        self.assertIn("max-height: min(68vh, 440px)", theme)
        self.assertIn("overflow-y: auto", theme)
        self.assertIn("flex: 0 0 28px", art_css)
        self.assertIn("color: transparent", art_css)
        self.assertIn("body[data-app-mode=\"desktop\"] :focus-visible", theme)
        self.assertIn('body.dataset.desktopArtStatus = "error"', art)
        self.assertIn("desktop-nav-icon--fallback", art_css)
        self.assertNotIn("navigationArt = new Map", art)
        self.assertIn("manifest.navigation", art)

    def test_desktop_navigation_color_contrast_and_keyboard_focus(self):
        theme = (STATIC / "css" / "desktop-theme.css").read_text(encoding="utf-8")
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn("color: #c2cfcd", theme)
        self.assertIn("background: #17272b", theme)
        self.assertIn("outline: 3px solid var(--gold-2)", theme)
        self.assertIn("<nav class=\"sidebar-nav\"", base)
        self.assertIn('aria-label="Navegação principal"', base)

        def luminance(color):
            channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
            linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
                      for channel in channels]
            return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))

        def contrast(foreground, background):
            high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
            return (high + 0.05) / (low + 0.05)

        self.assertGreaterEqual(contrast("#c2cfcd", "#17272b"), 4.5)
        self.assertGreaterEqual(contrast("#f5d798", "#1d3538"), 4.5)
        self.assertGreaterEqual(contrast("#f5d798", "#101a1d"), 4.5)

    def test_short_height_and_200_percent_zoom_leave_a_scroll_window(self):
        theme = (STATIC / "css" / "desktop-theme.css").read_text(encoding="utf-8")
        layout = (STATIC / "css" / "desktop-sidebar-layout.css").read_text(encoding="utf-8")
        self.assertIn("height: 100dvh", layout)
        self.assertIn("max-height: min(68vh, 440px)", theme)
        self.assertIn("overflow-y: auto", theme)

        # At 200% browser zoom, a 420 physical-pixel window has about 210 CSS px.
        for css_viewport_height in (420, 210):
            with self.subTest(css_viewport_height=css_viewport_height):
                menu_height = min(css_viewport_height * 0.68, 440)
                self.assertGreater(menu_height, 0)
                self.assertLess(menu_height, css_viewport_height)

    def test_regional_menu_navigation_resets_scroll_after_swap_and_page_restore(self):
        base = (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
        main = (STATIC / "js" / "main.js").read_text(encoding="utf-8")

        regional_link = re.search(r'<a href="/regional"[^>]*data-scroll-top[^>]*>', base)
        self.assertIsNotNone(regional_link)
        self.assertIn("data-async-navigation", regional_link.group(0))
        self.assertIn('link.hasAttribute("data-scroll-top")', main)
        self.assertIn("const targetScroll = scrollToTop ? 0", main)
        self.assertIn("if (scrollToTop) window.scrollTo({ top: 0", main)
        self.assertIn("document.body.dataset.route = nextUrl.pathname", main)
        self.assertIn('window.addEventListener("pageshow"', main)
        self.assertIn('!new Set(["/regional", "/regional/events"]).has(document.body.dataset.route)', main)
        self.assertIn("window.location.hash", main)
        self.assertIn('window.scrollTo({ top: 0, behavior: "auto" })', main)
        self.assertIn("url_for('static', path='/js/main.js') }}?v=", base)

    def test_desktop_button_hover_and_focus_keep_secondary_and_danger_roles(self):
        theme = (STATIC / "css" / "desktop-theme.css").read_text(encoding="utf-8")

        primary_states = re.search(
            r'body\[data-app-mode="desktop"\] button:not\(\.secondary-button\):not\(\.danger-button\):not\(\.topbar-back-button\):not\(\.text-button\):hover:not\(:disabled\),'
            r'\s*body\[data-app-mode="desktop"\] button:not\(\.secondary-button\):not\(\.danger-button\):not\(\.topbar-back-button\):not\(\.text-button\):focus-visible,',
            theme,
        )
        self.assertIsNotNone(primary_states)
        for selector in (
            '.button-link.secondary:hover',
            '.button-link.secondary:focus-visible',
            '.secondary-button:hover:not(:disabled)',
            '.secondary-button:focus-visible',
            '.danger-button:hover:not(:disabled)',
            '.danger-button:focus-visible',
            '.topbar-back-button:hover',
            '.topbar-back-button:focus-visible',
            'button.text-button:hover:not(:disabled)',
            'button.text-button:focus-visible',
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, theme)
        self.assertIn('background: #21383b; color: var(--text); filter: none;', theme)
        self.assertIn('background: #653a35; color: #fff0e9; filter: none;', theme)
        self.assertIn('outline-color: var(--teal, #68c3b5)', theme)
        self.assertIn('outline-color: #d17669', theme)
        tutorial = (ROOT / "app" / "templates" / "tutorial" / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="text-button"', tutorial)

    def test_visual_markup_preserves_web_dashboard_order_and_hides_desktop_panels(self):
        dashboard = (ROOT / "app" / "templates" / "dashboard.html").read_text(encoding="utf-8")
        missions = (ROOT / "app" / "templates" / "missions" / "index.html").read_text(encoding="utf-8")
        dungeons = (ROOT / "app" / "templates" / "dungeons" / "index.html").read_text(encoding="utf-8")

        self.assertIn("{% if desktop_mode %}\n    <section class=\"desktop-resource-row\"", dashboard)
        self.assertIn("{% if not desktop_mode %}{{ operation_band() }}{% endif %}", dashboard)
        self.assertLess(dashboard.index("<section class=\"dashboard-band\"><h2>Fundação"), dashboard.index("{% if not desktop_mode %}{{ operation_band() }}"))
        self.assertLess(missions.index("{% if request.app.state.app_mode == 'desktop' %}"), missions.index('class="desktop-operations-intro desktop-page-hero"'))
        self.assertIn("{% if request.app.state.app_mode == 'desktop' %}", dungeons)
        self.assertLess(dungeons.index("{% if request.app.state.app_mode == 'desktop' %}"), dungeons.index('class="desktop-operations-intro desktop-page-hero"'))

    def test_web_dashboard_render_keeps_original_hierarchy_without_desktop_shell_theme(self):
        environment = Environment(loader=FileSystemLoader(ROOT / "app" / "templates"), autoescape=True)
        environment.globals["url_for"] = lambda endpoint, **kwargs: "/static/" + str(kwargs.get("path", ""))
        request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(app_mode="web")),
            url=SimpleNamespace(path="/dashboard"),
            scope={},
            state=SimpleNamespace(_state={}),
        )
        current_user = SimpleNamespace(
            username="Web QA", is_admin=False, confirmation_preferences="{}", tutorial_status="complete"
        )
        context = {
            "request": request,
            "current_user": current_user,
            "guild": SimpleNamespace(name="Guild Web", level=1, xp=0, reputation=0),
            "resources": SimpleNamespace(gold=100, wood=3, ore=2, crystals=1),
            "mission_summary": SimpleNamespace(in_progress=0, awaiting_loot=0, completed=0),
            "dungeon_summary": SimpleNamespace(in_progress=0, awaiting_loot=0, completed=0),
            "building_summary": SimpleNamespace(owned=0, total=9, max_mission_party_size=1, max_run_multiplier=1, mercenary_limit=0),
            "inventory_summary": SimpleNamespace(equipment_count=0, distinct_items=0, total_quantity=0),
            "tavern_summary": SimpleNamespace(is_built=False, special_offer_active=False, apprentice_cost=10),
            "mercenary_summary": SimpleNamespace(total=0, available=0, busy=0),
        }
        markup = environment.get_template("dashboard.html").render(context)

        self.assertNotIn("/css/desktop-theme.css", markup)
        self.assertNotIn('class="desktop-resource-row"', markup)
        self.assertNotIn('class="desktop-operations-band"', markup)
        self.assertLess(markup.index("Fundação da guilda"), markup.index("Expedições"))
        self.assertIn("Madeira 3 · Minério 2 · Cristais 1", markup)

    def test_semantic_entity_maps_have_matching_art_and_keep_names_in_templates(self):
        manifest = json.loads((ART_ROOT / "manifest.json").read_text(encoding="utf-8"))
        script = (STATIC / "js" / "desktop-art.js").read_text(encoding="utf-8")
        required_keys = {
            "class-warrior", "class-archer", "class-rogue", "class-mage", "class-cleric",
            "building-housing", "building-tavern", "building-blacksmith", "building-market", "building-docks",
            "item-sword", "item-shield", "item-ring", "material-wood", "material-ore", "resource-gold",
            "resource-crystal", "status-ready", "status-progress", "status-locked", "status-failed",
        }
        self.assertTrue(required_keys.issubset(manifest["sprites"]))
        for marker in ("data-desktop-class", "data-desktop-building", "data-desktop-item-group", "data-desktop-item-slot", "data-desktop-resource", ".status-badge"):
            self.assertIn(marker, script)

        template_requirements = {
            "mercenaries/index.html": ("data-desktop-class=", "{{ mercenary.class_label }}"),
            "mercenaries/detail.html": ("data-desktop-class=", "{{ mercenary.name }}"),
            "classes/index.html": ("data-desktop-class=", "{{ card.class.view_label }}"),
            "buildings/index.html": ("data-desktop-building=", "{{ building.building_template.name }}"),
            "inventory/index.html": ("data-desktop-item-group=", "{{ inventory_item.display_name }}"),
            "market/index.html": ("data-desktop-item-group=", "{{ item.item_template.name }}"),
        }
        for relative_path, markers in template_requirements.items():
            with self.subTest(template=relative_path):
                source = (ROOT / "app" / "templates" / relative_path).read_text(encoding="utf-8")
                for marker in markers:
                    self.assertIn(marker, source)

    def test_item_semantics_follow_manifest_priority_and_resolve_groups_without_fallback_data(self):
        manifest = json.loads((ART_ROOT / "manifest.json").read_text(encoding="utf-8"))
        script = (STATIC / "js" / "desktop-art.js").read_text(encoding="utf-8")
        maps = manifest["icon_maps"]

        expected_groups = {
            "heavy_armor": "item-chest",
            "ancient_relic": "material-relic",
            "dungeon_key": "resource-dungeon-key",
        }
        for group, sprite in expected_groups.items():
            with self.subTest(group=group):
                self.assertEqual(maps["item_icon_groups"][group], sprite)
                self.assertIn(sprite, manifest["sprites"])

        self.assertEqual(maps["equipment_slots"]["off_hand"], "item-dagger")
        self.assertIn("iconMaps.item_icon_groups?.[group]", script)
        self.assertIn("iconMaps.material_families?.[family]", script)
        self.assertIn("iconMaps.equipment_slots?.[slot]", script)
        group_lookup = script.index("iconMaps.item_icon_groups?.[group]")
        family_lookup = script.index("iconMaps.material_families?.[family]")
        slot_lookup = script.index("iconMaps.equipment_slots?.[slot]")
        self.assertLess(group_lookup, family_lookup)
        self.assertLess(family_lookup, slot_lookup)
        self.assertNotIn("const itemAliases", script)
        self.assertNotIn("const slotAliases", script)

        # A group-only item resolves from the manifest's first candidate; empty family and slot
        # values leave the map lookup intact and require no JS-side group alias.
        group_only_candidates = [maps["item_icon_groups"].get("heavy_armor"), None, None]
        self.assertEqual(next((key for key in group_only_candidates if key), None), "item-chest")

    def test_meat_and_supply_kit_icons_resolve_for_inventory_market_and_loot(self):
        manifest = json.loads((ART_ROOT / "manifest.json").read_text(encoding="utf-8"))
        maps = manifest["icon_maps"]
        cases = (
            ("material_meat_1_001", "meat", "meat", "material-meat"),
            ("supply_kit", "resource-provisions", "supply_kit", "item-supply-kit"),
        )
        for slug, group, family, sprite_key in cases:
            with self.subTest(slug=slug):
                mapping = maps["item_icon_groups"] if slug == "supply_kit" else maps["material_families"]
                map_key = group.replace("-", "_") if slug == "supply_kit" else family
                self.assertEqual(mapping[map_key], sprite_key)
                for size, relative_path in manifest["sprites"][sprite_key]["paths"].items():
                    self.assertTrue((ART_ROOT / relative_path).is_file())
                    self.assertEqual(Path(relative_path).name, f"{sprite_key}.png")
                    self.assertIn(int(size), (64, 128, 512))
        self.assertEqual(maps["item_icon_groups"]["meat"], "material-meat")

        with patch.dict(os.environ, {"APP_MODE": "desktop", "DATABASE_URL": "sqlite:///:memory:"}):
            from app.services import icon_service
        from app.services.drop_preview_service import build_drop_preview

        for slug, group, family, sprite_key in cases:
            item = SimpleNamespace(
                slug=slug, name=slug, item_type="material", icon_group=group,
                material_family=family, equipment_slot=None, rarity="common", is_active=True,
            )
            with self.subTest(resolver=slug), patch(
                "app.services.icon_service.settings", SimpleNamespace(app_mode="desktop"),
            ):
                icon_path = icon_service.get_item_icon_path(item)
                expected_path = manifest["sprites"][sprite_key]["paths"]["64"]
                self.assertEqual(icon_path, f"/assets/desktop/{expected_path}")
                self.assertTrue((ART_ROOT / expected_path).is_file())

                preview = build_drop_preview([SimpleNamespace(
                    is_active=True, item_template=item, drop_chance=25,
                    min_quantity=1, max_quantity=2,
                )])
                self.assertTrue(preview["available"])
                self.assertEqual(preview["drops"][0]["icon_path"], icon_path)

        context_sources = {
            "inventory": ROOT / "app" / "routes" / "inventory_routes.py",
            "market": ROOT / "app" / "routes" / "market_routes.py",
        }
        for context, path in context_sources.items():
            with self.subTest(context=context):
                self.assertIn("get_item_icon_path", path.read_text(encoding="utf-8"))
        for template in (
            "inventory/index.html", "market/index.html", "missions/index.html", "dungeons/index.html",
        ):
            source = (ROOT / "app" / "templates" / template).read_text(encoding="utf-8")
            with self.subTest(template=template):
                self.assertIn("icon_path", source)
        for template in ("missions/index.html", "dungeons/index.html"):
            source = (ROOT / "app" / "templates" / template).read_text(encoding="utf-8")
            with self.subTest(drop_preview_template=template):
                self.assertIn('from "components/drop_preview.html" import drop_preview', source)
        component = (ROOT / "app" / "templates" / "components" / "drop_preview.html").read_text(encoding="utf-8")
        self.assertIn("drop.icon_path", component)

    def test_server_side_desktop_icons_use_new_manifest_and_web_icons_remain_legacy(self):
        with patch.dict(os.environ, {"APP_MODE": "desktop", "DATABASE_URL": "sqlite:///:memory:"}):
            from app.services import icon_service

        cases = (
            ("heavy_armor", None, None, "item-chest"),
            ("ancient_relic", None, None, "material-relic"),
            ("dungeon_key", None, None, "resource-dungeon-key"),
            (None, "relic", None, "material-relic"),
            (None, None, "off_hand", "item-dagger"),
        )
        with patch("app.services.icon_service.settings", SimpleNamespace(app_mode="desktop")):
            for group, family, slot, sprite_key in cases:
                item = SimpleNamespace(
                    name="fixture",
                    item_type="misc",
                    icon_group=group,
                    material_family=family,
                    equipment_slot=slot,
                )
                with self.subTest(group=group, family=family, slot=slot):
                    icon_path = icon_service.get_item_icon_path(item)
                    self.assertIsNotNone(icon_path)
                    self.assertIn("/assets/desktop/", icon_path)
                    self.assertTrue((ART_ROOT / icon_path.split("/assets/desktop/", 1)[1]).is_file())
                    sprite_paths = json.loads((ART_ROOT / "manifest.json").read_text(encoding="utf-8"))
                    expected_relative = sprite_paths["sprites"][sprite_key]["paths"].get("64") or sprite_paths["sprites"][sprite_key]["paths"]["128"]
                    self.assertEqual(icon_path, f"/assets/desktop/{expected_relative}")

            self.assertEqual(
                icon_service.get_class_icon_path(SimpleNamespace(code="warrior", display_name="Guerreiro", name="Guerreiro")),
                f"/assets/desktop/{sprite_paths['sprites']['class-warrior']['paths']['64']}",
            )
            self.assertEqual(
                icon_service.get_building_icon_path(SimpleNamespace(effect_type="tavern", name="Taverna")),
                f"/assets/desktop/{sprite_paths['sprites']['building-tavern']['paths']['64']}",
            )
            self.assertIsNone(icon_service.get_building_icon_path(SimpleNamespace(effect_type="future_building", name="Nova Construção")))

            for class_code, sprite_key in sprite_paths["icon_maps"]["classes"].items():
                with self.subTest(class_code=class_code):
                    class_path = icon_service.get_class_icon_path(SimpleNamespace(code=class_code))
                    sprite_relative = sprite_paths["sprites"][sprite_key]["paths"].get("64") or sprite_paths["sprites"][sprite_key]["paths"]["128"]
                    self.assertEqual(class_path, f"/assets/desktop/{sprite_relative}")

        fixture = SimpleNamespace(
            name="espada_de_ferro",
            item_type="weapon",
            icon_group="sword",
            material_family=None,
            equipment_slot="main_hand",
        )
        with patch("app.services.icon_service.settings", SimpleNamespace(app_mode="web")):
            legacy_path = icon_service.get_item_icon_path(fixture)
        self.assertTrue(legacy_path and "/assets/desktop/" not in legacy_path)


if __name__ == "__main__":
    unittest.main()
