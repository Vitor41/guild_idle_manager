from pathlib import Path
import re
import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.dependencies import DbSession, get_current_player
from app.core.forms import read_form_fields
from app.models.user import User
from app.services.guild_service import get_current_guild_context
from app.services.equipment_service import get_equipment_slot_label
from app.services.icon_service import get_item_icon, get_slot_icon
from app.services.mercenary_service import (
    MercenaryDismissalError,
    MercenaryEquipmentError,
    dismiss_mercenary,
    equip_mercenary_item,
    get_mercenary_detail_context,
    get_mercenaries_page_context,
    unequip_mercenary_item,
)


router = APIRouter(prefix="/mercenaries")
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[1] / "templates")
templates.env.globals.update(
    get_equipment_slot_label=get_equipment_slot_label,
    get_item_icon=get_item_icon,
    get_slot_icon=get_slot_icon,
)

_DIAGNOSTIC_ID_PATTERN = re.compile(r"[a-fA-F0-9-]{16,40}")


def _diagnostic_id_for_request(request: Request) -> str:
    candidate = getattr(request.state, "diagnostic_id", "")
    if not isinstance(candidate, str) or not _DIAGNOSTIC_ID_PATTERN.fullmatch(candidate):
        candidate = uuid.uuid4().hex
        request.state.diagnostic_id = candidate
    return candidate


def _safe_equipment_error(value: object) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value))
    cleaned = " ".join(cleaned.split())
    return cleaned[:240] or "Não foi possível equipar este item."


def _preserved_equipment_selection(context: dict[str, object], item_value: object, replacement_value: object):
    try:
        item_id = int(str(item_value))
    except (TypeError, ValueError):
        return None, None
    if item_id <= 0:
        return None, None
    available = context.get("available_equipment", [])
    selected = next((item for item in available if int(item.id) == item_id), None)
    if selected is None:
        return None, None
    if not getattr(selected, "replacement_required", False):
        return item_id, None
    try:
        replacement_id = int(str(replacement_value))
    except (TypeError, ValueError):
        return item_id, None
    valid_candidates = {int(candidate_id) for candidate_id in getattr(selected, "replacement_candidate_ids", [])}
    return item_id, replacement_id if replacement_id in valid_candidates else None


def _equipment_error_redirect(
    request: Request,
    mercenary_id: int,
    error: object,
    selected_item_id: int | None = None,
    replacement_item_id: int | None = None,
) -> RedirectResponse:
    query_values = {
        "error": _safe_equipment_error(error),
        "diagnostic": _diagnostic_id_for_request(request),
    }
    if selected_item_id is not None:
        query_values["selected_equipment"] = str(selected_item_id)
    if replacement_item_id is not None:
        query_values["replacement_equipment"] = str(replacement_item_id)
    query = urlencode(query_values)
    return RedirectResponse(f"/mercenaries/{mercenary_id}?{query}", status_code=303)


def _safe_query_diagnostic_id(request: Request) -> str | None:
    candidate = request.query_params.get("diagnostic", "")
    return candidate if _DIAGNOSTIC_ID_PATTERN.fullmatch(candidate) else None


@router.get("")
def mercenaries_index(
    request: Request,
    db: DbSession,
    current_user: User | None = Depends(get_current_player),
):
    if current_user is None:
        return RedirectResponse("/login", status_code=303)

    guild, resources = get_current_guild_context(db, current_user.id)
    if guild is None:
        return RedirectResponse("/guild/create", status_code=303)

    context = get_mercenaries_page_context(
        db,
        guild,
        resources,
        request.query_params.get("sort", "power"),
    )
    return templates.TemplateResponse(
        request=request,
        name="mercenaries/index.html",
        context={
            "current_user": current_user,
            "guild": guild,
            "error": request.query_params.get("error"),
            "message": request.query_params.get("message"),
            "diagnostic_id": _safe_query_diagnostic_id(request),
            "form": {},
            **context,
        },
    )


@router.post("/recruit")
async def recruit(
    request: Request,
    db: DbSession,
    current_user: User | None = Depends(get_current_player),
):
    if current_user is None:
        return RedirectResponse("/login", status_code=303)

    guild, resources = get_current_guild_context(db, current_user.id)
    if guild is None:
        return RedirectResponse("/guild/create", status_code=303)

    return RedirectResponse("/tavern", status_code=303)


@router.get("/{mercenary_id}")
def mercenary_detail(
    mercenary_id: int,
    request: Request,
    db: DbSession,
    current_user: User | None = Depends(get_current_player),
):
    if current_user is None:
        return RedirectResponse("/login", status_code=303)

    guild, resources = get_current_guild_context(db, current_user.id)
    if guild is None:
        return RedirectResponse("/guild/create", status_code=303)

    context = get_mercenary_detail_context(db, guild, mercenary_id)
    if context is None:
        return RedirectResponse("/mercenaries", status_code=303)
    selection = _preserved_equipment_selection(
        context,
        request.query_params.get("selected_equipment") if request.query_params.get("error") else None,
        request.query_params.get("replacement_equipment") if request.query_params.get("error") else None,
    )
    equipment_state_synced = request.query_params.get("equipment_sync") == "1"
    message = (
        "O estado do equipamento foi atualizado. Confira os itens disponíveis e os espaços antes de confirmar novamente."
        if equipment_state_synced else request.query_params.get("message")
    )
    return templates.TemplateResponse(
        request=request,
        name="mercenaries/detail.html",
        context={
            "current_user": current_user,
            "guild": guild,
            "resources": resources,
            "error": request.query_params.get("error"),
            "message": message,
            "equipment_state_synced": equipment_state_synced,
            "diagnostic_id": _safe_query_diagnostic_id(request),
            "selected_equipment_item_id": selection[0],
            "selected_replacement_item_id": selection[1],
            **context,
        },
    )


@router.post("/{mercenary_id}/equip")
async def equip(
    mercenary_id: int,
    request: Request,
    db: DbSession,
    current_user: User | None = Depends(get_current_player),
):
    if current_user is None:
        return RedirectResponse("/login", status_code=303)

    guild, resources = get_current_guild_context(db, current_user.id)
    if guild is None:
        return RedirectResponse("/guild/create", status_code=303)

    form = await read_form_fields(request)
    try:
        equip_mercenary_item(
            db,
            guild,
            mercenary_id,
            form.get("item_instance_id", ""),
            form.get("replacement_item_instance_id") or None,
        )
    except MercenaryEquipmentError as error:
        context = get_mercenary_detail_context(db, guild, mercenary_id)
        if context is None:
            if request.app.state.app_mode == "desktop":
                query = urlencode({
                    "error": "Este mercenário não está disponível nesta guilda.",
                    "diagnostic": _diagnostic_id_for_request(request),
                })
                return RedirectResponse(f"/mercenaries?{query}", status_code=303)
            return RedirectResponse("/mercenaries", status_code=303)
        if request.app.state.app_mode == "desktop":
            selected_item_id, replacement_item_id = _preserved_equipment_selection(
                context, form.get("item_instance_id"), form.get("replacement_item_instance_id"),
            )
            return _equipment_error_redirect(
                request, mercenary_id, error, selected_item_id, replacement_item_id,
            )
        selected_item_id, replacement_item_id = _preserved_equipment_selection(
            context, form.get("item_instance_id"), form.get("replacement_item_instance_id"),
        )
        return templates.TemplateResponse(
            request=request,
            name="mercenaries/detail.html",
            context={
                "current_user": current_user,
                "guild": guild,
                "resources": resources,
                "error": str(error),
                "message": None,
                "selected_equipment_item_id": selected_item_id,
                "selected_replacement_item_id": replacement_item_id,
                **context,
            },
            status_code=400,
        )

    return RedirectResponse(f"/mercenaries/{mercenary_id}?message=Equipamento equipado.", status_code=303)


@router.post("/{mercenary_id}/unequip")
async def unequip(
    mercenary_id: int,
    request: Request,
    db: DbSession,
    current_user: User | None = Depends(get_current_player),
):
    if current_user is None:
        return RedirectResponse("/login", status_code=303)

    guild, resources = get_current_guild_context(db, current_user.id)
    if guild is None:
        return RedirectResponse("/guild/create", status_code=303)

    form = await read_form_fields(request)
    try:
        unequip_mercenary_item(db, guild, mercenary_id, form.get("item_instance_id", ""))
    except MercenaryEquipmentError as error:
        context = get_mercenary_detail_context(db, guild, mercenary_id)
        if context is None:
            return RedirectResponse("/mercenaries", status_code=303)
        return templates.TemplateResponse(
            request=request,
            name="mercenaries/detail.html",
            context={
                "current_user": current_user,
                "guild": guild,
                "resources": resources,
                "error": str(error),
                "message": None,
                **context,
            },
            status_code=400,
        )

    return RedirectResponse(f"/mercenaries/{mercenary_id}?message=Equipamento removido.", status_code=303)


@router.post("/{mercenary_id}/dismiss")
def dismiss(
    mercenary_id: int,
    request: Request,
    db: DbSession,
    current_user: User | None = Depends(get_current_player),
):
    if current_user is None:
        return RedirectResponse("/login", status_code=303)

    guild, resources = get_current_guild_context(db, current_user.id)
    if guild is None:
        return RedirectResponse("/guild/create", status_code=303)

    try:
        refund = dismiss_mercenary(db, guild, resources, mercenary_id)
    except MercenaryDismissalError as error:
        context = get_mercenary_detail_context(db, guild, mercenary_id)
        if context is None:
            return RedirectResponse("/mercenaries", status_code=303)
        return templates.TemplateResponse(
            request=request,
            name="mercenaries/detail.html",
            context={
                "current_user": current_user,
                "guild": guild,
                "resources": resources,
                "error": str(error),
                "message": None,
                **context,
            },
            status_code=400,
        )

    return RedirectResponse(f"/mercenaries?message=Mercenario demitido. Reembolso: {refund} ouro.", status_code=303)
