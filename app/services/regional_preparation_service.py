"""Read-only validation helpers for teams frozen by regional preparation."""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.mercenary import Mercenary


def prepared_team_member_ids(offer: object) -> tuple[list[str], bool]:
    """Return the canonical frozen team IDs and whether its snapshot is valid."""
    try:
        snapshot = json.loads(getattr(offer, "supply_preparation_snapshot_json", None) or "{}")
    except (TypeError, json.JSONDecodeError):
        return [], False
    if (
        not isinstance(snapshot, dict)
        or snapshot.get("schema") != 1
        or snapshot.get("supply") != "regional_group_supply"
        or snapshot.get("prepared_for_offer_id") != getattr(offer, "id", None)
        or not isinstance(snapshot.get("mercenary_ids"), list)
        or not snapshot["mercenary_ids"]
    ):
        return [], False
    try:
        ids = [str(int(value)) for value in snapshot["mercenary_ids"]]
    except (TypeError, ValueError, OverflowError):
        return [], False
    if not ids or any(int(value) < 1 for value in ids) or len(ids) != len(set(ids)):
        return [], False
    return sorted(ids, key=int), True


def annotate_prepared_team(
    db: Session,
    guild_id: int,
    offer: object,
    *,
    mercenary_status_by_id: dict[str, str] | None = None,
) -> object:
    """Attach a read-only view of the frozen team's ability to start."""
    offer.prepared_mercenary_ids = []
    offer.unavailable_prepared_mercenaries = []
    offer.prepared_team_valid = True
    offer.prepared_team_available = True
    offer.prepared_team_can_start = True
    offer.prepared_team_issue = ""
    if getattr(offer, "supply_preparation_started_at_utc", None) is None:
        return offer

    ids, valid_snapshot = prepared_team_member_ids(offer)
    if not valid_snapshot:
        offer.prepared_team_valid = False
        offer.prepared_team_available = False
        offer.prepared_team_can_start = False
        offer.prepared_team_issue = "Não foi possível confirmar a equipe do preparo. Atualize a Vigília antes de iniciar."
        return offer

    offer.prepared_mercenary_ids = ids
    name_by_id: dict[str, str] = {}
    rarity_by_id: dict[str, str | None] = {}
    if mercenary_status_by_id is None:
        members = list(db.scalars(select(Mercenary).where(
            Mercenary.guild_id == guild_id,
            Mercenary.id.in_([int(value) for value in ids]),
        )))
        mercenary_status_by_id = {str(member.id): member.status for member in members}
        name_by_id = {str(member.id): member.name for member in members}
        rarity_by_id = {str(member.id): member.rarity for member in members}
    offer.unavailable_prepared_mercenaries = [
        {
            "id": mercenary_id,
            "name": name_by_id.get(mercenary_id, "Integrante preparado"),
            "rarity": rarity_by_id.get(mercenary_id),
        }
        for mercenary_id in ids
        if mercenary_status_by_id.get(mercenary_id) != "available"
    ]
    offer.prepared_team_available = not offer.unavailable_prepared_mercenaries
    if getattr(offer, "supply_preparation_ends_at_utc", None) is None:
        offer.prepared_team_issue = "O prazo do preparo está indisponível. Atualize a Vigília antes de iniciar."
    elif offer.unavailable_prepared_mercenaries:
        offer.prepared_team_issue = "Libere os integrantes preparados indisponíveis antes de iniciar."
    offer.prepared_team_can_start = offer.prepared_team_available and not offer.prepared_team_issue
    return offer
