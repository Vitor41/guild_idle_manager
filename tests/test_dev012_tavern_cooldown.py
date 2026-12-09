import gc
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from sqlalchemy import select

from app.core.game_balance import OFFLINE_CAP_SECONDS
from app.database.connection import SessionLocal, configure_database
from app.desktop.clock_guard import ClockGuard, MemoryAnchorStore
from app.desktop.lifecycle import close_campaign, open_campaign, suspend_campaign
from app.models.campaign import CampaignMetadata
from app.models.guild import Guild, GuildResources
from app.models.regional import RegionalCycle
from app.services.building_service import ensure_guild_buildings, get_guild_building_by_effect
from app.services.campaign_service import CampaignService
from app.services.regional_cycle_service import CYCLE_SECONDS, advance_regional_world
from app.services.tavern_service import (
    get_or_create_tavern_config,
    get_or_create_tavern_state,
    get_tavern_page_context,
)


class FakeClock:
    def __init__(self, now: datetime):
        self.now = now
        self.monotonic = 10.0

    def wall(self) -> datetime:
        return self.now

    def tick(self, hours: int) -> None:
        seconds = hours * 60 * 60
        self.now += timedelta(seconds=seconds)
        self.monotonic += seconds


class Dev012TavernCooldownInvestigationTests(unittest.TestCase):
    def test_clockguard_suspension_preserves_tavern_deadline_and_six_hour_vigilia_cycles(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            campaigns = CampaignService(Path(temp_dir) / "saves")
            campaign = campaigns.create_campaign("Investigação descartável 0.12", "Guilda Temporária")
            start = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
            absent_at = start + timedelta(hours=8)
            due_at = start + timedelta(hours=12)
            tavern_deadline = due_at
            fake = FakeClock(start)
            clock_guard = ClockGuard(MemoryAnchorStore(), fake.wall, lambda: fake.monotonic)
            app = FastAPI()
            app.state.active_campaign = None
            app.state.suspended_campaigns = set()
            try:
                opened, summary = open_campaign(app, campaigns, clock_guard, campaign.campaign_id)
                self.assertEqual(opened.campaign_id, campaign.campaign_id)
                self.assertIsNone(summary)

                with SessionLocal() as db:
                    metadata = db.get(CampaignMetadata, campaign.campaign_id)
                    guild = db.scalar(select(Guild).where(Guild.campaign_id == campaign.campaign_id))
                    resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild.id))
                    self.assertIsNotNone(metadata)
                    self.assertIsNotNone(guild)
                    ensure_guild_buildings(db, guild.id)
                    tavern_building = get_guild_building_by_effect(db, guild.id, "tavern")
                    tavern_building.level = 1
                    metadata.created_at_utc = start
                    config = get_or_create_tavern_config(db)
                    config.special_spawn_cooldown_hours = 12
                    config.special_spawn_chance = 0
                    state = get_or_create_tavern_state(db, guild.id, config)
                    state.next_special_check_at = tavern_deadline
                    cycle = advance_regional_world(db, metadata, guild, now=start)
                    db.commit()
                    self.assertEqual(CYCLE_SECONDS, 6 * 60 * 60)
                    self.assertEqual(cycle.cycle_number, 0)

                suspend_campaign(app, campaigns, clock_guard)
                fake.tick(8)
                opened, offline_summary = open_campaign(app, campaigns, clock_guard, campaign.campaign_id)
                self.assertEqual(opened.campaign_id, campaign.campaign_id)
                self.assertEqual(offline_summary["elapsed_seconds"], 8 * 60 * 60)
                self.assertEqual(offline_summary["credited_seconds"], OFFLINE_CAP_SECONDS)
                self.assertEqual(offline_summary["regional_context"]["cycles_processed"], 1)

                with SessionLocal() as db, patch(
                    "app.services.tavern_service.utc_now", return_value=absent_at,
                ), patch("app.services.tavern_service.randint") as roll:
                    metadata = db.get(CampaignMetadata, campaign.campaign_id)
                    guild = db.scalar(select(Guild).where(Guild.campaign_id == campaign.campaign_id))
                    resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild.id))
                    context = get_tavern_page_context(db, guild, resources)
                    state = get_or_create_tavern_state(db, guild.id, context["config"])
                    cycles = list(db.scalars(select(RegionalCycle).where(
                        RegionalCycle.campaign_id == campaign.campaign_id,
                    ).order_by(RegionalCycle.cycle_number)))
                    self.assertEqual(context["next_special_check_at_iso"], tavern_deadline.isoformat())
                    self.assertEqual(state.next_special_check_at.replace(tzinfo=timezone.utc), tavern_deadline)
                    self.assertEqual([row.cycle_number for row in cycles], [0, 1])
                    self.assertEqual(cycles[1].starts_at_utc.replace(tzinfo=timezone.utc), start + timedelta(hours=6))
                    self.assertEqual(cycles[1].ends_at_utc.replace(tzinfo=timezone.utc), due_at)
                    self.assertEqual(metadata.created_at_utc.replace(tzinfo=timezone.utc), start)
                    roll.assert_not_called()

                self.assertEqual(offline_summary["elapsed_seconds"], OFFLINE_CAP_SECONDS)
                self.assertTrue(clock_guard.acknowledge_offline_report(
                    campaign.campaign_id, str(offline_summary["report_id"]),
                ))

                # Reopening without advancing the clock must not move the
                # persisted T+12 deadline or roll the offer again.
                suspend_campaign(app, campaigns, clock_guard)
                reopened, immediate_summary = open_campaign(app, campaigns, clock_guard, campaign.campaign_id)
                self.assertEqual(reopened.campaign_id, campaign.campaign_id)
                self.assertIsNone(immediate_summary)
                with SessionLocal() as db, patch(
                    "app.services.tavern_service.utc_now", return_value=absent_at,
                ), patch("app.services.tavern_service.randint") as roll:
                    guild = db.scalar(select(Guild).where(Guild.campaign_id == campaign.campaign_id))
                    resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild.id))
                    context = get_tavern_page_context(db, guild, resources)
                    self.assertEqual(context["next_special_check_at_iso"], tavern_deadline.isoformat())
                    roll.assert_not_called()

                suspend_campaign(app, campaigns, clock_guard)
                fake.tick(4)
                opened, due_summary = open_campaign(app, campaigns, clock_guard, campaign.campaign_id)
                self.assertEqual(opened.campaign_id, campaign.campaign_id)
                self.assertEqual(due_summary["elapsed_seconds"], 4 * 60 * 60)
                self.assertEqual(due_summary["regional_context"]["cycles_processed"], 1)

                with SessionLocal() as db, patch(
                    "app.services.tavern_service.utc_now", return_value=due_at,
                ), patch("app.services.tavern_service.randint", return_value=100) as roll:
                    guild = db.scalar(select(Guild).where(Guild.campaign_id == campaign.campaign_id))
                    resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild.id))
                    context = get_tavern_page_context(db, guild, resources)
                    state = get_or_create_tavern_state(db, guild.id, context["config"])
                    cycles = list(db.scalars(select(RegionalCycle).where(
                        RegionalCycle.campaign_id == campaign.campaign_id,
                    ).order_by(RegionalCycle.cycle_number)))
                    self.assertIsNone(context["active_offer"])
                    self.assertEqual(context["next_special_check_at_iso"], (due_at + timedelta(hours=12)).isoformat())
                    self.assertEqual(state.next_special_check_at.replace(tzinfo=timezone.utc), due_at + timedelta(hours=12))
                    self.assertEqual([row.cycle_number for row in cycles], [0, 1, 2])
                    roll.assert_called_once_with(1, 100)

                self.assertTrue(clock_guard.acknowledge_offline_report(
                    campaign.campaign_id, str(due_summary["report_id"]),
                ))
                suspend_campaign(app, campaigns, clock_guard)
                reopened, immediate_summary = open_campaign(app, campaigns, clock_guard, campaign.campaign_id)
                self.assertEqual(reopened.campaign_id, campaign.campaign_id)
                self.assertIsNone(immediate_summary)
                with SessionLocal() as db, patch(
                    "app.services.tavern_service.utc_now", return_value=due_at,
                ), patch("app.services.tavern_service.randint") as roll:
                    guild = db.scalar(select(Guild).where(Guild.campaign_id == campaign.campaign_id))
                    resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild.id))
                    context = get_tavern_page_context(db, guild, resources)
                    self.assertEqual(context["next_special_check_at_iso"], (due_at + timedelta(hours=12)).isoformat())
                    roll.assert_not_called()
            finally:
                close_campaign(app, campaigns, clock_guard)
                configure_database("sqlite:///:memory:")
                gc.collect()


if __name__ == "__main__":
    unittest.main()
