import gc
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from sqlalchemy import select

from app.core.game_balance import OFFLINE_CAP_SECONDS
from app.database.connection import SessionLocal, configure_database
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


class Dev012TavernCooldownInvestigationTests(unittest.TestCase):
    def test_eight_hour_absence_and_repeated_reopens_do_not_restart_twelve_hour_cooldown(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            campaigns = CampaignService(Path(temp_dir) / "saves")
            campaign = campaigns.create_campaign("Investigação descartável 0.12", "Guilda Temporária")
            campaigns.activate_campaign(campaign.campaign_id)
            start = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
            absent_at = start + timedelta(hours=8)
            tavern_deadline = start + timedelta(hours=12)
            try:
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
                    db.commit()

                    cycle = advance_regional_world(db, metadata, guild, now=absent_at)
                    self.assertEqual(CYCLE_SECONDS, 6 * 60 * 60)
                    self.assertEqual(cycle.cycle_number, 1)
                    self.assertEqual(cycle.starts_at_utc.replace(tzinfo=timezone.utc), start + timedelta(hours=6))
                    self.assertEqual(cycle.ends_at_utc.replace(tzinfo=timezone.utc), start + timedelta(hours=12))
                    regional_cycles = list(db.scalars(
                        select(RegionalCycle).where(RegionalCycle.campaign_id == campaign.campaign_id)
                    ))
                    self.assertEqual([row.cycle_number for row in regional_cycles], [0, 1])

                for reopen_number in range(2):
                    campaigns.close_active_campaign(campaign.campaign_id, closed_at_utc=absent_at)
                    campaigns.activate_campaign(campaign.campaign_id)
                    with SessionLocal() as db, patch("app.services.tavern_service.utc_now", return_value=absent_at), patch(
                        "app.services.tavern_service.randint"
                    ) as roll:
                        guild = db.scalar(select(Guild).where(Guild.campaign_id == campaign.campaign_id))
                        resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild.id))
                        context = get_tavern_page_context(db, guild, resources)
                        persisted = db.scalar(select(CampaignMetadata).where(
                            CampaignMetadata.campaign_id == campaign.campaign_id
                        ))
                        state = get_or_create_tavern_state(db, guild.id, context["config"])
                        self.assertEqual(context["next_special_check_at_iso"], tavern_deadline.isoformat())
                        self.assertEqual(state.next_special_check_at.replace(tzinfo=timezone.utc), tavern_deadline)
                        self.assertEqual(persisted.created_at_utc.replace(tzinfo=timezone.utc), start)
                        roll.assert_not_called()

                self.assertEqual(OFFLINE_CAP_SECONDS, 8 * 60 * 60)
                self.assertEqual((tavern_deadline - absent_at).total_seconds(), 4 * 60 * 60)

                due_at = tavern_deadline
                campaigns.close_active_campaign(campaign.campaign_id, closed_at_utc=absent_at)
                campaigns.activate_campaign(campaign.campaign_id)
                with SessionLocal() as db, patch("app.services.tavern_service.utc_now", return_value=due_at), patch(
                    "app.services.tavern_service.randint", return_value=100,
                ) as roll:
                    guild = db.scalar(select(Guild).where(Guild.campaign_id == campaign.campaign_id))
                    resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild.id))
                    context = get_tavern_page_context(db, guild, resources)
                    self.assertIsNone(context["active_offer"])
                    roll.assert_called_once_with(1, 100)
                    self.assertEqual(context["next_special_check_at_iso"], (due_at + timedelta(hours=12)).isoformat())

                with SessionLocal() as db, patch("app.services.tavern_service.utc_now", return_value=due_at), patch(
                    "app.services.tavern_service.randint"
                ) as roll:
                    guild = db.scalar(select(Guild).where(Guild.campaign_id == campaign.campaign_id))
                    resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild.id))
                    context = get_tavern_page_context(db, guild, resources)
                    self.assertEqual(context["next_special_check_at_iso"], (due_at + timedelta(hours=12)).isoformat())
                    roll.assert_not_called()
            finally:
                campaigns.close_active_campaign(campaign.campaign_id)
                configure_database("sqlite:///:memory:")
                gc.collect()


if __name__ == "__main__":
    unittest.main()
