from math import floor
from random import choice, randint, sample
from functools import lru_cache
from itertools import combinations

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.item import GuildItemInstance, ItemTemplate
from app.models.mercenary import Mercenary
from app.models.mission import MissionTemplate
from app.repositories.item_repository import (
    create_item_instance,
    get_equipped_item_in_slot,
    get_item_instance_by_guild,
    list_available_item_instances_by_guild,
    list_equipment_for_mercenary,
)
from app.repositories.mercenary_repository import get_mercenary_by_guild
from app.services.balance_service import (
    calculate_power_score,
    class_success_bonus,
    party_class_success_bonus,
    power_success_adjustment,
    rarity_success_bonus,
)
from app.services.display_service import attribute_label, clean_generated_name, format_attribute_bonus


LEGACY_SLOT_MAP = {
    "weapon": "main_hand",
    "armor": "chest",
    "accessory": "ring",
}
EQUIPMENT_SLOTS = {
    "main_hand",
    "off_hand",
    "shield",
    "helmet",
    "chest",
    "gloves",
    "boots",
    "earring",
    "ring",
    "belt",
    "necklace",
}
EQUIPMENT_SLOT_LABELS = {
    "main_hand": "Arma principal",
    "off_hand": "Arma secundaria",
    "shield": "Escudo",
    "helmet": "Elmo",
    "chest": "Peito",
    "gloves": "Luvas",
    "boots": "Botas",
    "earring": "Brinco",
    "ring": "Anel",
    "belt": "Cinto",
    "necklace": "Colar",
}
EQUIPMENT_SLOT_CAPACITY = {
    "earring": 2,
    "ring": 2,
}
EQUIPMENT_RNG_ATTRIBUTES = ("power", "vitality", "agility", "intelligence", "luck", "armor")
EQUIPMENT_ATTRIBUTE_KEYS = (
    "power",
    "vitality",
    "agility",
    "intelligence",
    "luck",
    "armor",
)
RARITY_BONUS_RULES = {
    "common": (1, 2, 1, 2),
    "uncommon": (2, 3, 2, 3),
    "rare": (3, 4, 3, 4),
    "epic": (4, 5, 4, 5),
    "legendary": (5, 7, 5, 7),
    "mythic": (8, 10, 8, 10),
}
STRONG_BONUS_ATTRIBUTES = ("power", "vitality", "agility", "intelligence")
STRONG_BONUS_LABELS = {"power": "FOR", "vitality": "VIT", "agility": "AGI", "intelligence": "INT"}


def get_item_bonus_rolls(item: GuildItemInstance) -> list[dict[str, object]]:
    """Return the frozen bonus snapshot, falling back to the legacy single roll."""
    rolls = getattr(item, "bonus_rolls", None) or []
    if rolls:
        return [dict(roll) for roll in rolls if isinstance(roll, dict)]
    if item.rng_bonus_attribute in EQUIPMENT_ATTRIBUTE_KEYS and item.rng_bonus_value:
        return [{"kind": "normal", "attribute": item.rng_bonus_attribute, "value": item.rng_bonus_value}]
    return []


def get_strong_bonus_rolls(item: GuildItemInstance) -> list[dict[str, object]]:
    return [roll for roll in get_item_bonus_rolls(item) if roll.get("kind") == "strong"]


@lru_cache(maxsize=None)
def get_bonus_roll_power_bounds(rarity: str) -> tuple[int, int]:
    """Worst and best combat power contributed by generated rolls of a rarity."""
    min_types, max_types, min_points, max_points = RARITY_BONUS_RULES.get(rarity, RARITY_BONUS_RULES["common"])
    bounds: list[int] = []
    high_weight = ("vitality", "agility", "intelligence", "armor")
    fortes = ("vitality", "agility", "intelligence")
    for total_types in range(min_types, max_types + 1):
        if rarity in {"common", "uncommon", "rare", "epic"}:
            strong_counts = (0,)
        elif rarity == "legendary":
            strong_counts = (1,)
        else:
            strong_counts = range(max(2, total_types - len(EQUIPMENT_RNG_ATTRIBUTES)), 5)
        for strong_count in strong_counts:
            normal_count = total_types - strong_count
            normal_sets = []
            for picked_high in combinations(high_weight, min(normal_count - 1, len(high_weight))):
                attrs = {"power", *picked_high}
                if normal_count - len(attrs) > 0:
                    attrs.add("luck")
                normal_sets.append(attrs)
            strong_sets = [({"power", *picked} if strong_count else set()) for picked in (
                combinations(fortes, strong_count - 1) if strong_count else [()]
            )]
            for normal_attrs in normal_sets:
                for strong_attrs in strong_sets:
                    for normal_points, strong_points in ((min_points, 10), (max_points, 20)):
                        attributes = {key: (normal_points if key in normal_attrs else 0) for key in EQUIPMENT_ATTRIBUTE_KEYS}
                        for key in strong_attrs:
                            attributes[key] += strong_points
                        bounds.append(calculate_power_score(attributes))
    return min(bounds), max(bounds)


def _template_base_power(template: ItemTemplate) -> int:
    return calculate_power_score({key: getattr(template, f"bonus_{key}") for key in EQUIPMENT_ATTRIBUTE_KEYS})


def _same_slot_templates(db: Session, template: ItemTemplate) -> list[ItemTemplate]:
    aliases = {"main_hand": "weapon", "chest": "armor", "ring": "accessory"}
    slot = normalize_equipment_slot(template.equipment_slot)
    stored_slots = {slot}
    if slot in aliases:
        stored_slots.add(aliases[slot])
    return list(db.scalars(select(ItemTemplate).where(
        ItemTemplate.item_type == "equipment",
        ItemTemplate.is_active.is_(True),
        ItemTemplate.required_level == template.required_level,
        ItemTemplate.equipment_slot.in_(stored_slots),
    )))


def _normalized_instance_base_power(db: Session | None, template: ItemTemplate) -> dict[str, int]:
    values = {key: int(getattr(template, f"bonus_{key}")) for key in EQUIPMENT_ATTRIBUTE_KEYS}
    rarity = (template.rarity or "common").lower()
    rank = tuple(RARITY_BONUS_RULES).index(rarity) if rarity in RARITY_BONUS_RULES else 0
    if db is None or not hasattr(db, "scalars") or rank == 0:
        return values
    peers = _same_slot_templates(db, template)
    if all(peer.id != template.id for peer in peers):
        peers.append(template)
    rarity_order = tuple(RARITY_BONUS_RULES)
    normalized_scores: dict[int, int] = {}
    for current_rank, peer_rarity in enumerate(rarity_order[: rank + 1]):
        same_rarity = [peer for peer in peers if (peer.rarity or "common").lower() == peer_rarity]
        lower_peers = [peer for peer in peers if (peer.rarity or "common").lower() in rarity_order[:current_rank]]
        lower_maximum = max(
            (
                normalized_scores[peer.id] + get_bonus_roll_power_bounds((peer.rarity or "common").lower())[1]
                for peer in lower_peers
            ),
            default=0,
        )
        minimum_roll = get_bonus_roll_power_bounds(peer_rarity)[0]
        for peer in same_rarity:
            normalized_scores[peer.id] = max(
                _template_base_power(peer),
                lower_maximum - minimum_roll,
            )
    raw_score = _template_base_power(template)
    normalized_score = normalized_scores.get(template.id, raw_score)
    values["power"] += max(0, normalized_score - raw_score)
    return values


def annotate_item_bonus_view(item: GuildItemInstance) -> None:
    rolls = get_item_bonus_rolls(item)
    item.bonus_rolls_view = [
        {
            "kind": roll.get("kind", "normal"),
            "attribute": roll["attribute"],
            "attribute_label": attribute_label(roll["attribute"]),
            "value": int(roll["value"]),
            "label": STRONG_BONUS_LABELS[roll["attribute"]] if roll.get("kind") == "strong" else format_attribute_bonus(roll["attribute"], int(roll["value"]), generated=True),
        }
        for roll in rolls
        if roll.get("attribute") in EQUIPMENT_ATTRIBUTE_KEYS and int(roll.get("value", 0)) > 0
    ]
    item.strong_bonuses_view = [roll for roll in item.bonus_rolls_view if roll["kind"] == "strong"]
    item.normal_bonuses_view = [roll for roll in item.bonus_rolls_view if roll["kind"] == "normal"]
    item.normal_base_bonuses_view = [
        {
            "attribute": key,
            "value": int(getattr(item, f"bonus_{key}")),
            "label": format_attribute_bonus(key, int(getattr(item, f"bonus_{key}"))),
        }
        for key in EQUIPMENT_ATTRIBUTE_KEYS
        if int(getattr(item, f"bonus_{key}")) > 0
    ]
    item.bonus_roll_count = len(item.bonus_rolls_view)
    totals = {key: getattr(item, f"bonus_{key}") for key in EQUIPMENT_ATTRIBUTE_KEYS}
    normal_totals = {key: int(getattr(item, f"bonus_{key}")) for key in EQUIPMENT_ATTRIBUTE_KEYS}
    strong_totals = {key: 0 for key in EQUIPMENT_ATTRIBUTE_KEYS}
    for roll in item.bonus_rolls_view:
        totals[roll["attribute"]] += roll["value"]
        if roll["kind"] == "strong":
            strong_totals[roll["attribute"]] += roll["value"]
        else:
            normal_totals[roll["attribute"]] += roll["value"]
    item.bonus_attribute_totals = totals
    short_labels = {
        "power": "FOR", "vitality": "VIT", "agility": "AGI",
        "intelligence": "INT", "luck": "SOR", "armor": "ARM",
    }
    item.equipment_bonus_groups_view = [
        {
            "attribute": key,
            "label": short_labels[key],
            "normal_value": normal_totals[key],
            "strong_value": strong_totals[key],
            "total_value": totals[key],
        }
        for key in EQUIPMENT_ATTRIBUTE_KEYS
        if normal_totals[key] or strong_totals[key]
    ]

CLASS_FAMILIES = {
    "warrior": {"warrior", "knight", "templar", "blade", "reaper"},
    "rogue": {"rogue", "assassin", "predator", "ninja", "shinobi"},
    "mage": {"mage", "wizard", "arcane", "mentalist", "warlock"},
    "cleric": {"cleric", "priest", "high_priest", "paladin", "sentinel"},
    "archer": {"archer", "ranger", "patroller", "shooter", "renegade"},
}
FAMILY_WEAPONS = {
    "warrior": {"sword", "axe", "mace"},
    "rogue": {"dagger", "sword"},
    "mage": {"staff", "wand", "book", "orb"},
    "cleric": {"mace", "book", "staff"},
    "archer": {"bow", "crossbow", "pistol"},
}
CLASS_FAMILY_LABELS = {
    "warrior": "Guerreiro", "rogue": "Ladino", "mage": "Mago",
    "cleric": "Clerigo", "archer": "Arqueiro", "apprentice": "Aprendiz",
}
ARMOR_WEIGHT_LABELS = {"heavy": "pesada", "light": "leve", "cloth": "de tecido", "generic": "versatil"}


class EquipmentError(ValueError):
    pass


def normalize_equipment_slot(slot: str | None) -> str:
    if not slot:
        return ""
    return LEGACY_SLOT_MAP.get(slot, slot)


def get_equipment_slot_label(slot: str) -> str:
    return EQUIPMENT_SLOT_LABELS.get(normalize_equipment_slot(slot), slot)


def get_slot_capacity(slot: str) -> int:
    return EQUIPMENT_SLOT_CAPACITY.get(normalize_equipment_slot(slot), 1)


def get_class_family(mercenary: Mercenary) -> str:
    code = (mercenary.mercenary_class.code or "").lower() if mercenary.mercenary_class else ""
    if code == "apprentice":
        return "apprentice"
    for family, codes in CLASS_FAMILIES.items():
        if code in codes:
            return family
    return "apprentice"


def _item_group(item_template: ItemTemplate) -> str:
    if item_template.icon_group:
        return item_template.icon_group.lower()
    name = item_template.name.lower()
    for group, tokens in {
        "sword": ("espada",), "axe": ("machado",), "mace": ("maca", "martelo"),
        "dagger": ("adaga", "punhal"), "staff": ("cajado",), "book": ("livro", "tomo"),
        "bow": ("arco",), "pistol": ("pistola",), "shield": ("escudo",),
    }.items():
        if any(token in name for token in tokens):
            return group
    return normalize_equipment_slot(item_template.equipment_slot)


def _armor_weight(item_template: ItemTemplate) -> str:
    text = f"{item_template.name} {item_template.description} {item_template.icon_group or ''}".lower()
    if any(token in text for token in ("pesad", "ferro", "aco", "cota", "placa", "reforcad")):
        return "heavy"
    if any(token in text for token in ("robe", "manto", "veste", "tunica", "tecido")):
        return "cloth"
    if any(token in text for token in ("leve", "couro", "viajante")):
        return "light"
    return "generic"


def can_class_equip_item(mercenary: Mercenary, item_template: ItemTemplate) -> tuple[bool, str]:
    family = get_class_family(mercenary)
    family_label = CLASS_FAMILY_LABELS.get(family, family)
    if family == "apprentice":
        return True, "Aprendiz: equipamento livre"
    slot = normalize_equipment_slot(item_template.equipment_slot)
    group = _item_group(item_template)
    if slot in {"main_hand", "off_hand", "shield"}:
        if group == "shield":
            allowed = family in {"warrior", "cleric"}
        else:
            allowed = group in FAMILY_WEAPONS.get(family, set())
        return allowed, f"Uso por {family_label}"
    if slot in {"helmet", "chest", "gloves", "boots"}:
        weight = _armor_weight(item_template)
        allowed_weights = {
            "warrior": {"heavy", "light", "generic"},
            "rogue": {"light", "generic"},
            "mage": {"cloth", "generic"},
            "cleric": {"cloth", "heavy", "generic"},
            "archer": {"light", "generic"},
        }
        return weight in allowed_weights.get(family, {"generic"}), f"Armadura {ARMOR_WEIGHT_LABELS[weight]} para {family_label}"
    return True, f"Acessorio livre para {family_label}"


def get_item_power_score(item: GuildItemInstance) -> int:
    attributes = {key: getattr(item, f"bonus_{key}") for key in EQUIPMENT_ATTRIBUTE_KEYS}
    for roll in get_item_bonus_rolls(item):
        attribute = roll.get("attribute")
        if attribute in attributes:
            attributes[attribute] += int(roll.get("value", 0))
    return calculate_power_score(attributes)


def can_use_off_hand_weapon(mercenary: Mercenary) -> bool:
    profile = (mercenary.mercenary_class.allowed_weapon_profile or "").lower() if mercenary.mercenary_class else ""
    code = (mercenary.mercenary_class.code or "").lower() if mercenary.mercenary_class else ""
    return (
        "dual" in profile
        or code in {"rogue", "assassin", "ninja", "shinobi", "blade", "reaper", "shooter"}
    )


def can_use_shield(mercenary: Mercenary) -> bool:
    profile = (mercenary.mercenary_class.allowed_weapon_profile or "").lower() if mercenary.mercenary_class else ""
    code = (mercenary.mercenary_class.code or "").lower() if mercenary.mercenary_class else ""
    blocked = {"bow", "rifle", "dual", "wand_only", "staff"}
    if any(token in profile for token in blocked):
        return False
    return code not in {"archer", "ranger", "patroller", "shooter", "renegade", "wizard", "arcane"}


def create_equipment_instance_from_template(
    db: Session,
    guild_id: int,
    item_template: ItemTemplate,
) -> GuildItemInstance:
    if item_template.item_type != "equipment" or not item_template.equipment_slot:
        raise EquipmentError("Item nao e equipamento.")

    rarity = (item_template.rarity or "common").lower()
    min_types, max_types, min_points, max_points = RARITY_BONUS_RULES.get(rarity, RARITY_BONUS_RULES["common"])
    total_types = randint(min_types, max_types)
    strong_count = 0
    if rarity == "legendary":
        # One FORTE keeps every Legendary roll below the Mythic minimum while
        # still satisfying the seven-type Legendary guarantee.
        strong_count = 1
    elif rarity == "mythic":
        strong_count = randint(max(2, total_types - len(EQUIPMENT_RNG_ATTRIBUTES)), 4)
    normal_count = total_types - strong_count
    normal_attributes = ["power"]
    if normal_count > 1:
        secondary_attribute = choice(("vitality", "agility", "intelligence", "armor"))
        normal_attributes.append(secondary_attribute)
    high_weight_attributes = [attribute for attribute in ("vitality", "agility", "intelligence", "armor") if attribute not in normal_attributes]
    high_weight_count = min(normal_count - len(normal_attributes), len(high_weight_attributes))
    normal_attributes.extend(sample(high_weight_attributes, high_weight_count))
    normal_attributes.extend(sample(
        [attribute for attribute in EQUIPMENT_RNG_ATTRIBUTES if attribute not in normal_attributes],
        normal_count - len(normal_attributes),
    ))
    bonus_rolls: list[dict[str, object]] = [
        {"kind": "normal", "attribute": attribute, "value": randint(min_points, max_points)}
        for attribute in normal_attributes
    ]
    if strong_count:
        strong_attributes = ["power"] + sample(
            [attribute for attribute in STRONG_BONUS_ATTRIBUTES if attribute != "power"],
            strong_count - 1,
        )
        bonus_rolls.extend(
            {"kind": "strong", "attribute": attribute, "value": randint(10, 20)}
            for attribute in strong_attributes
        )
    instance_base = _normalized_instance_base_power(db, item_template)
    rng_bonus_attribute = next((str(roll["attribute"]) for roll in bonus_rolls if roll["kind"] == "normal"), None)
    rng_bonus_value = next((int(roll["value"]) for roll in bonus_rolls if roll["kind"] == "normal"), 0)

    return create_item_instance(
        db,
        {
            "guild_id": guild_id,
            "item_template_id": item_template.id,
            "equipment_slot": normalize_equipment_slot(item_template.equipment_slot),
            "required_level": item_template.required_level,
            "bonus_power": instance_base["power"],
            "bonus_vitality": instance_base["vitality"],
            "bonus_agility": instance_base["agility"],
            "bonus_intelligence": instance_base["intelligence"],
            "bonus_luck": instance_base["luck"],
            "bonus_armor": instance_base["armor"],
            "rng_bonus_attribute": rng_bonus_attribute,
            "rng_bonus_value": rng_bonus_value,
            "bonus_rolls": bonus_rolls,
        },
    )


def format_equipment_bonus(item_instance: GuildItemInstance) -> str:
    base_parts = []
    for attribute in EQUIPMENT_ATTRIBUTE_KEYS:
        value = getattr(item_instance, f"bonus_{attribute}")
        if value:
            base_parts.append(format_attribute_bonus(attribute, value))
    roll_parts = []
    for roll in get_item_bonus_rolls(item_instance):
        attribute = str(roll.get("attribute", ""))
        value = int(roll.get("value", 0))
        if attribute not in EQUIPMENT_ATTRIBUTE_KEYS or value <= 0:
            continue
        if roll.get("kind") == "strong":
            roll_parts.append(f"FORTE {STRONG_BONUS_LABELS[attribute]} +{value}")
        else:
            roll_parts.append(format_attribute_bonus(attribute, value, generated=True))
    return f"{', '.join(base_parts) if base_parts else 'Sem bônus base'}{(' | ' + ', '.join(roll_parts)) if roll_parts else ''}"


def get_equipment_bonus_totals(equipment_items: list[GuildItemInstance]) -> dict[str, int]:
    totals = {attribute: 0 for attribute in EQUIPMENT_ATTRIBUTE_KEYS}
    for item_instance in equipment_items:
        for attribute in EQUIPMENT_ATTRIBUTE_KEYS:
            totals[attribute] += getattr(item_instance, f"bonus_{attribute}")
        for roll in get_item_bonus_rolls(item_instance):
            attribute = roll.get("attribute")
            if attribute in totals:
                totals[attribute] += int(roll.get("value", 0))
    return totals


def get_mercenary_attribute_summary(
    db: Session,
    guild_id: int,
    mercenary: Mercenary,
) -> dict[str, object]:
    equipment_items = list_equipment_for_mercenary(db, guild_id, mercenary.id)
    bonus = get_equipment_bonus_totals(equipment_items)
    base = {
        "power": mercenary.power,
        "vitality": mercenary.vitality,
        "agility": mercenary.agility,
        "intelligence": mercenary.intelligence,
        "luck": mercenary.luck,
        "armor": 0,
    }
    total = {attribute: base[attribute] + bonus[attribute] for attribute in EQUIPMENT_ATTRIBUTE_KEYS}
    total_power_score = calculate_total_power_score(total)
    return {
        "base": base,
        "bonus": bonus,
        "total": total,
        "total_power_score": total_power_score,
        "equipment_items": equipment_items,
        "equipment_by_slot": build_equipment_slots(equipment_items),
    }


def get_party_validation_data(
    db: Session,
    guild_id: int,
    mercenaries: list[Mercenary],
) -> dict[str, object]:
    """Load authoritative power and equipped gear once for party eligibility checks."""
    mercenary_ids = [mercenary.id for mercenary in mercenaries]
    equipment_by_mercenary_id: dict[int, list[GuildItemInstance]] = {
        mercenary_id: [] for mercenary_id in mercenary_ids
    }
    if mercenary_ids:
        equipment = db.scalars(
            select(GuildItemInstance)
            .options(joinedload(GuildItemInstance.item_template))
            .where(
                GuildItemInstance.guild_id == guild_id,
                GuildItemInstance.equipped_to_mercenary_id.in_(mercenary_ids),
            )
            .order_by(GuildItemInstance.id)
        )
        for item in equipment:
            equipment_by_mercenary_id.setdefault(item.equipped_to_mercenary_id, []).append(item)

    power_scores: dict[int, int] = {}
    for mercenary in mercenaries:
        equipment_items = equipment_by_mercenary_id[mercenary.id]
        bonus = get_equipment_bonus_totals(equipment_items)
        attributes = {
            attribute: (int(getattr(mercenary, attribute)) if attribute != "armor" else 0)
            + bonus[attribute]
            for attribute in EQUIPMENT_ATTRIBUTE_KEYS
        }
        power_scores[mercenary.id] = calculate_total_power_score(attributes)
    return {
        "power_scores": power_scores,
        "equipment_by_mercenary_id": equipment_by_mercenary_id,
    }


def build_equipment_slots(equipment_items: list[GuildItemInstance]) -> dict[str, list[GuildItemInstance | None]]:
    slots: dict[str, list[GuildItemInstance | None]] = {
        "helmet": [None],
        "chest": [None],
        "gloves": [None],
        "boots": [None],
        "main_hand": [None],
        "off_hand": [None],
        "necklace": [None],
        "earring": [None, None],
        "belt": [None],
        "ring": [None, None],
    }
    for item in equipment_items:
        slot = normalize_equipment_slot(item.equipment_slot)
        if slot == "shield":
            slot = "off_hand"
        if slot not in slots:
            continue
        for index, current in enumerate(slots[slot]):
            if current is None:
                slots[slot][index] = item
                break
    return slots


def calculate_total_power_score(attributes: dict[str, int]) -> int:
    return calculate_power_score(attributes)


def get_mission_chance_details(
    db: Session,
    guild_id: int,
    mission_template: MissionTemplate,
    mercenary: Mercenary,
) -> dict[str, int]:
    summary = get_mercenary_attribute_summary(db, guild_id, mercenary)
    power_score = int(summary["total_power_score"])
    recommended_power = getattr(mission_template, "recommended_power", 0)
    if not recommended_power:
        party_power = getattr(mission_template, "required_total_power", 0)
        recommended_power = max(1, party_power // max(1, getattr(mission_template, "min_party_size", 1)))
    bonus_chance = power_success_adjustment(power_score, recommended_power)
    class_bonus = class_success_bonus(mercenary)
    from app.services.skill_service import get_mercenary_skill_effects
    skill_bonus = get_mercenary_skill_effects(db, mercenary).get("success_chance", 0)
    rarity_bonus = rarity_success_bonus([mercenary], mission_template.recommended_level)
    final_chance = max(5, min(95, mission_template.base_success_chance + bonus_chance + class_bonus + skill_bonus + rarity_bonus))
    return {
        "base_chance": mission_template.base_success_chance,
        "bonus_chance": bonus_chance,
        "class_bonus_chance": class_bonus,
        "skill_bonus_chance": skill_bonus,
        "rarity_bonus_chance": rarity_bonus,
        "final_chance": final_chance,
        "total_power_score": power_score,
    }


def get_party_power_score(db: Session, guild_id: int, mercenaries: list[Mercenary]) -> int:
    return sum(
        int(get_mercenary_attribute_summary(db, guild_id, mercenary)["total_power_score"])
        for mercenary in mercenaries
    )


def get_party_chance_details(
    db: Session,
    guild_id: int,
    base_success_chance: int,
    mercenaries: list[Mercenary],
    recommended_power: int = 0,
    recommended_level: int = 1,
    power_bonus: int = 0,
) -> dict[str, int]:
    power_score = get_party_power_score(db, guild_id, mercenaries) + max(0, int(power_bonus))
    bonus_chance = power_success_adjustment(power_score, recommended_power)
    class_bonus = party_class_success_bonus(mercenaries)
    rarity_bonus = rarity_success_bonus(mercenaries, recommended_level)
    final_chance = max(5, min(95, base_success_chance + bonus_chance + class_bonus + rarity_bonus))
    return {
        "base_chance": base_success_chance,
        "bonus_chance": bonus_chance,
        "class_bonus_chance": class_bonus,
        "rarity_bonus_chance": rarity_bonus,
        "final_chance": final_chance,
        "total_power_score": power_score,
    }


def get_available_equipment_for_mercenary(
    db: Session,
    guild_id: int,
    mercenary: Mercenary,
) -> list[GuildItemInstance]:
    equipped_items = list_equipment_for_mercenary(db, guild_id, mercenary.id)
    available: list[GuildItemInstance] = []
    for item in list_available_item_instances_by_guild(db, guild_id):
        if item.item_template.item_type != "equipment":
            continue
        compatible, restriction_label = can_class_equip_item(mercenary, item.item_template)
        if item.required_level > mercenary.level or not compatible:
            continue
        item.class_restriction_label = restriction_label
        slot = normalize_equipment_slot(item.equipment_slot)
        if slot == "off_hand" and not can_use_off_hand_weapon(mercenary):
            continue
        if slot == "shield" and not can_use_shield(mercenary):
            continue
        item.equipment_power_score = get_item_power_score(item)
        comparable_slots = {"off_hand", "shield"} if slot in {"off_hand", "shield"} else {slot}
        current = [equipped for equipped in equipped_items if normalize_equipment_slot(equipped.equipment_slot) in comparable_slots]
        current_item = min(current, key=get_item_power_score) if len(current) >= get_slot_capacity(slot) else None
        current_score = get_item_power_score(current_item) if current_item else 0
        item.comparison_delta = item.equipment_power_score - current_score
        item.comparison_current_name = clean_generated_name(current_item.item_template.name) if current_item else None
        item.replacement_required = get_slot_capacity(slot) > 1 and len(current) >= get_slot_capacity(slot)
        item.replacement_candidate_ids = [int(equipped.id) for equipped in current] if item.replacement_required else []
        item.occupied_slot_count = len(current)
        item.slot_capacity = get_slot_capacity(slot)
        item.auto_replacement_item_id = int(current[0].id) if current and get_slot_capacity(slot) == 1 else None
        item.auto_replacement_item_name = clean_generated_name(current[0].item_template.name) if item.auto_replacement_item_id else None
        item.auto_replacement_slot_label = get_equipment_slot_label(current[0].equipment_slot) if item.auto_replacement_item_id else None
        available.append(item)
    return available


def equip_item(
    db: Session,
    guild_id: int,
    mercenary_id: int,
    item_instance_id: int,
    replacement_item_instance_id: int | None = None,
) -> GuildItemInstance:
    mercenary = get_mercenary_by_guild(db, guild_id, mercenary_id)
    if mercenary is None:
        raise EquipmentError("Mercenario nao encontrado.")
    if mercenary.status != "available":
        raise EquipmentError("Mercenario ocupado nao pode trocar equipamentos.")

    item_instance = get_item_instance_by_guild(db, guild_id, item_instance_id)
    if item_instance is None:
        raise EquipmentError("Equipamento nao encontrado.")
    if item_instance.item_template.item_type != "equipment":
        raise EquipmentError("Item nao e equipamento.")
    if item_instance.equipped_to_mercenary_id is not None:
        raise EquipmentError("Equipamento ja esta em uso.")
    slot = normalize_equipment_slot(item_instance.equipment_slot)
    if mercenary.level < item_instance.required_level:
        raise EquipmentError("Mercenario nao possui nivel suficiente para equipar este item.")
    compatible, _ = can_class_equip_item(mercenary, item_instance.item_template)
    if not compatible:
        raise EquipmentError("A classe deste mercenario nao pode usar este equipamento.")
    if slot == "off_hand" and not can_use_off_hand_weapon(mercenary):
        raise EquipmentError("Esta classe nao pode usar arma secundaria.")
    if slot == "shield" and not can_use_shield(mercenary):
        raise EquipmentError("Esta classe nao pode usar escudo.")
    comparable_slots = {"off_hand", "shield"} if slot in {"off_hand", "shield"} else {slot}
    equipped_items = list_equipment_for_mercenary(db, guild_id, mercenary.id)
    current_in_slot = [
        equipped for equipped in equipped_items
        if normalize_equipment_slot(equipped.equipment_slot) in comparable_slots
    ]
    capacity = get_slot_capacity(slot)
    replacement_item = None
    if len(current_in_slot) >= capacity:
        if capacity > 1:
            if replacement_item_instance_id is None:
                raise EquipmentError("Escolha qual equipamento deste slot deseja substituir.")
            replacement_item = next(
                (equipped for equipped in current_in_slot if equipped.id == replacement_item_instance_id),
                None,
            )
            if replacement_item is None:
                raise EquipmentError("O equipamento escolhido para substituicao nao pertence a este slot.")
        else:
            if replacement_item_instance_id is not None:
                replacement_item = next(
                    (equipped for equipped in current_in_slot if equipped.id == replacement_item_instance_id),
                    None,
                )
                if replacement_item is None:
                    raise EquipmentError("O equipamento escolhido para substituicao nao pertence a este slot.")
            else:
                replacement_item = current_in_slot[0]
    elif replacement_item_instance_id is not None:
        raise EquipmentError("Nao ha equipamento ocupado neste slot para substituir.")

    try:
        if replacement_item is not None:
            replacement_item.equipped_to_mercenary_id = None
            db.add(replacement_item)
        item_instance.equipment_slot = slot
        item_instance.equipped_to_mercenary_id = mercenary.id
        db.add(item_instance)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return item_instance


def unequip_item(
    db: Session,
    guild_id: int,
    mercenary_id: int,
    item_instance_id: int,
) -> GuildItemInstance:
    mercenary = get_mercenary_by_guild(db, guild_id, mercenary_id)
    if mercenary is None:
        raise EquipmentError("Mercenario nao encontrado.")
    if mercenary.status != "available":
        raise EquipmentError("Mercenario ocupado nao pode trocar equipamentos.")

    item_instance = get_item_instance_by_guild(db, guild_id, item_instance_id)
    if item_instance is None or item_instance.equipped_to_mercenary_id != mercenary.id:
        raise EquipmentError("Equipamento nao encontrado neste mercenario.")

    item_instance.equipped_to_mercenary_id = None
    db.add(item_instance)
    db.commit()
    db.refresh(item_instance)
    return item_instance
