import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import Base, create_database_engine
from app.models import BuildingTemplate, CampaignMetadata, Guild, GuildBuilding, GuildResources
from app.services.building_service import ensure_guild_buildings, seed_initial_building_templates


class ConcurrentFirstBuildingPageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="gim-building-race-")
        database_path = Path(self.temp_dir.name) / "campaign.sqlite3"
        self.engine = create_database_engine(f"sqlite:///{database_path.as_posix()}")
        Base.metadata.create_all(self.engine)
        with Session(self.engine, expire_on_commit=False) as db:
            seed_initial_building_templates(db)
            self.guild_ids = []
            for suffix in ("one", "two"):
                campaign_id = str(uuid4())
                campaign = CampaignMetadata(
                    campaign_id=campaign_id,
                    campaign_name=f"Race {suffix}",
                    schema_version=8,
                    content_version=1,
                    home_region="Vale da Fronteira",
                )
                guild = Guild(campaign_id=campaign_id, name=f"Guilda {suffix}", level=1)
                guild.resources = GuildResources(gold=100, wood=0, ore=0, crystals=0)
                db.add_all((campaign, guild))
                db.flush()
                self.guild_ids.append(guild.id)
            db.commit()

    def tearDown(self):
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_parallel_first_reads_seed_once_and_sessions_remain_usable(self):
        guild_id = self.guild_ids[0]
        barrier = Barrier(2)

        def first_page_read():
            with Session(self.engine, expire_on_commit=False) as db:
                # Establish the same read snapshot both page requests would
                # have before checking whether the first-use rows exist.
                db.scalar(select(Guild).where(Guild.id == guild_id))
                self.assertEqual(
                    db.scalars(select(GuildBuilding.id).where(GuildBuilding.guild_id == guild_id)).all(),
                    [],
                )
                barrier.wait(timeout=10)
                rows = ensure_guild_buildings(db, guild_id)
                return [(row.id, row.building_template_id, row.level) for row in rows]

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, second = [future.result(timeout=20) for future in (
                executor.submit(first_page_read),
                executor.submit(first_page_read),
            )]

        expected_templates = set()
        with Session(self.engine, expire_on_commit=False) as db:
            expected_templates = set(db.scalars(select(BuildingTemplate.id)).all())
            rows = list(db.scalars(select(GuildBuilding).where(GuildBuilding.guild_id == guild_id)))
            self.assertEqual(len(rows), len(expected_templates))
            self.assertEqual({row.building_template_id for row in rows}, expected_templates)
            self.assertEqual(len({row.building_template_id for row in rows}), len(rows))
            first_by_template = {template_id: (row_id, level) for row_id, template_id, level in first}
            second_by_template = {template_id: (row_id, level) for row_id, template_id, level in second}
            self.assertEqual(first_by_template, second_by_template)

            target = next(row for row in rows if row.building_template.effect_type == "tavern")
            original_id = target.id
            target.level = 7
            db.commit()
            refreshed = ensure_guild_buildings(db, guild_id)
            persisted = next(row for row in refreshed if row.building_template_id == target.building_template_id)
            self.assertEqual((persisted.id, persisted.level), (original_id, 7))

            # A successful first seed keeps the helper's prior commit boundary
            # and preserves caller work that was already flushed.
            second_guild_id = self.guild_ids[1]
            resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == second_guild_id))
            resources.gold = 777
            db.flush()
            ensure_guild_buildings(db, second_guild_id)

        with Session(self.engine, expire_on_commit=False) as db:
            self.assertEqual(
                db.scalar(select(GuildResources.gold).where(GuildResources.guild_id == self.guild_ids[1])),
                777,
            )
            self.assertEqual(
                db.scalar(select(GuildBuilding.level).where(
                    GuildBuilding.guild_id == guild_id,
                    GuildBuilding.building_template_id == target.building_template_id,
                )),
                7,
            )

    def test_unrelated_seed_failure_does_not_commit_pending_caller_changes(self):
        guild_id = self.guild_ids[0]
        with Session(self.engine, expire_on_commit=False) as db:
            resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild_id))
            original_gold = resources.gold
            db.execute(text(f"""
                CREATE TRIGGER reject_building_seed
                BEFORE INSERT ON guild_buildings
                WHEN NEW.guild_id = {guild_id}
                BEGIN
                    SELECT RAISE(ABORT, 'unrelated seed constraint failure');
                END
            """))
            db.commit()
            resources = db.scalar(select(GuildResources).where(GuildResources.guild_id == guild_id))
            resources.gold = 555
            db.flush()

            with self.assertRaises(IntegrityError) as error:
                ensure_guild_buildings(db, guild_id)
            self.assertIn("unrelated seed constraint failure", str(error.exception.orig))
            db.rollback()

        with Session(self.engine, expire_on_commit=False) as db:
            self.assertEqual(
                db.scalar(select(GuildResources.gold).where(GuildResources.guild_id == guild_id)),
                original_gold,
            )
            self.assertEqual(
                db.scalars(select(GuildBuilding.id).where(GuildBuilding.guild_id == guild_id)).all(),
                [],
            )

    def test_initialized_campaign_uses_a_read_only_fast_path(self):
        guild_id = self.guild_ids[0]
        statements = []
        with Session(self.engine, expire_on_commit=False) as db:
            ensure_guild_buildings(db, guild_id)
            def capture_sql(_connection, _cursor, statement, _parameters, _context, _executemany):
                statements.append(statement.lstrip().split(None, 1)[0].upper())

            event.listen(self.engine, "before_cursor_execute", capture_sql)
            try:
                ensure_guild_buildings(db, guild_id)
            finally:
                event.remove(self.engine, "before_cursor_execute", capture_sql)

        self.assertFalse(set(statements) & {"INSERT", "UPDATE", "DELETE"}, statements)


if __name__ == "__main__":
    unittest.main()
