import json
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State

from ..repo import Repo
from ..service import EvaluationService
from ..strategy import StrategyFactory
from ..config import default_strategy_config
from .keyboards import main_menu_kb, back_kb, pick_symbols_kb

router = Router()

# ===== FSM =====
class Flow(StatesGroup):
    waiting_custom_symbol = State()
    waiting_cfg_json = State()

# ===== Helpers =====
def normalize_symbol(text: str) -> str:
    return (text or "").strip().upper()

async def ensure_user(repo: Repo, m: Message):
    await repo.upsert_user(
        chat_id=str(m.chat.id),
        username=m.from_user.username if m.from_user else None,
        first=m.from_user.first_name if m.from_user else None,
        last=m.from_user.last_name if m.from_user else None,
        lang=m.from_user.language_code if m.from_user else None,
    )

PAGE_SIZE = 12

async def _show_symbol_page(cb_or_msg, repo: Repo, prefix: str, page: int = 1, q: str | None = None):
    offset = (page - 1) * PAGE_SIZE
    if q:
        symbols = await repo.search_symbols(q, limit=PAGE_SIZE, offset=offset)
        next_probe = await repo.search_symbols(q, limit=1, offset=offset + PAGE_SIZE)
    else:
        symbols = await repo.list_symbols_page(limit=PAGE_SIZE, offset=offset)
        next_probe = await repo.list_symbols_page(limit=1, offset=offset + PAGE_SIZE)
    pages = page + (1 if next_probe else 0)
    kb = pick_symbols_kb(prefix, symbols, page, pages, q=q)
    # Works for both CallbackQuery and Message objects
    target = cb_or_msg.message if isinstance(cb_or_msg, CallbackQuery) else cb_or_msg
    await target.edit_text("Pick a symbol:", reply_markup=kb) if isinstance(cb_or_msg, CallbackQuery) else target.answer("Pick a symbol:", reply_markup=kb)

# ===== Start / Main =====
@router.message(CommandStart())
async def on_start(m: Message, repo: Repo, state: FSMContext):
    await ensure_user(repo, m)
    await state.clear()
    await m.answer("👋 OI+LS Alert Bot\nChoose an option:", reply_markup=main_menu_kb())

@router.callback_query(F.data == "menu:back")
async def on_back(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.message.edit_text("Main menu:", reply_markup=main_menu_kb())
    await cb.answer()

# ===== Subscribe =====
@router.callback_query(F.data == "menu:subscribe")
async def on_subscribe_menu(cb: CallbackQuery, state: FSMContext, repo: Repo):
    await state.update_data(action="subscribe")
    await _show_symbol_page(cb, repo, prefix="sub", page=1)
    await cb.answer()

@router.callback_query(F.data.startswith("sub:page:"))
async def on_sub_page(cb: CallbackQuery, state: FSMContext, repo: Repo):
    _, _, page, q = cb.data.split(":", 3)
    await _show_symbol_page(cb, repo, prefix="sub", page=int(page), q=(q or None))
    await cb.answer()

@router.callback_query(F.data == "sub:search")
async def on_sub_search(cb: CallbackQuery, state: FSMContext):
    await state.set_state(Flow.waiting_custom_symbol)
    await state.update_data(action="sub_search")
    await cb.message.edit_text("Type part of the symbol (e.g., 'DOGE'):", reply_markup=back_kb())
    await cb.answer()

@router.callback_query(F.data.startswith("sub:"))
async def on_sub_symbol(cb: CallbackQuery, repo: Repo, state: FSMContext):
    # This captures "sub:SYMBOL" (but not page/search handled above)
    _, payload = cb.data.split(":", 1)
    sym = normalize_symbol(payload)
    if sym in ("page", "search"):
        return
    await repo.subscribe(str(cb.message.chat.id), sym)
    await cb.message.edit_text(f"✅ Subscribed to <b>{sym}</b>", parse_mode=ParseMode.HTML, reply_markup=main_menu_kb())
    await state.clear()
    await cb.answer()

# ===== Unsubscribe =====
@router.callback_query(F.data == "menu:unsubscribe")
async def on_unsubscribe_menu(cb: CallbackQuery, state: FSMContext, repo: Repo):
    await state.update_data(action="unsubscribe")
    await _show_symbol_page(cb, repo, prefix="unsub", page=1)
    await cb.answer()

@router.callback_query(F.data.startswith("unsub:page:"))
async def on_unsub_page(cb: CallbackQuery, state: FSMContext, repo: Repo):
    _, _, page, q = cb.data.split(":", 3)
    await _show_symbol_page(cb, repo, prefix="unsub", page=int(page), q=(q or None))
    await cb.answer()

@router.callback_query(F.data == "unsub:search")
async def on_unsub_search(cb: CallbackQuery, state: FSMContext):
    await state.set_state(Flow.waiting_custom_symbol)
    await state.update_data(action="unsub_search")
    await cb.message.edit_text("Type part of the symbol to remove:", reply_markup=back_kb())
    await cb.answer()

@router.callback_query(F.data.startswith("unsub:"))
async def on_unsub_symbol(cb: CallbackQuery, repo: Repo, state: FSMContext):
    _, payload = cb.data.split(":", 1)
    sym = normalize_symbol(payload)
    if sym in ("page", "search"):
        return
    await repo.unsubscribe(str(cb.message.chat.id), sym)
    await cb.message.edit_text(f"🗑 Unsubscribed from <b>{sym}</b>", parse_mode=ParseMode.HTML, reply_markup=main_menu_kb())
    await state.clear()
    await cb.answer()

# ===== List =====
@router.callback_query(F.data == "menu:list")
async def on_list(cb: CallbackQuery, repo: Repo):
    rows = await repo.list_subs(str(cb.message.chat.id))
    if not rows:
        await cb.message.edit_text("No subscriptions yet.", reply_markup=main_menu_kb())
    else:
        lines = ["Your subscriptions:"]
        for _, sym, enabled in rows:
            lines.append(f"• {sym} ({'ON' if enabled else 'OFF'})")
        await cb.message.edit_text("\n".join(lines), reply_markup=main_menu_kb())
    await cb.answer()

# ===== Last =====
@router.callback_query(F.data == "menu:last")
async def on_last_menu(cb: CallbackQuery, state: FSMContext, repo: Repo):
    await state.update_data(action="last")
    await _show_symbol_page(cb, repo, prefix="last", page=1)
    await cb.answer()

@router.callback_query(F.data.startswith("last:page:"))
async def on_last_page(cb: CallbackQuery, state: FSMContext, repo: Repo):
    _, _, page, q = cb.data.split(":", 3)
    await _show_symbol_page(cb, repo, prefix="last", page=int(page), q=(q or None))
    await cb.answer()

@router.callback_query(F.data == "last:search")
async def on_last_search(cb: CallbackQuery, state: FSMContext):
    await state.set_state(Flow.waiting_custom_symbol)
    await state.update_data(action="last_search")
    await cb.message.edit_text("Type part of the symbol to check:", reply_markup=back_kb())
    await cb.answer()

@router.callback_query(F.data.startswith("last:"))
async def on_last_symbol(cb: CallbackQuery, repo: Repo, state: FSMContext):
    _, payload = cb.data.split(":", 1)
    sym = normalize_symbol(payload)
    if sym in ("page", "search"):
        return
    data = await repo.get_last(sym)
    if not data:
        await cb.message.edit_text("No signal yet for this symbol.", reply_markup=main_menu_kb())
    else:
        txt = (
            f"{data['timestamp']}\n"
            f"{sym} | Price: {data['price']}\n"
            f"State: {data['state']} | Action: {data['action']}\n"
            f"OI:{data['oi']}  OI-osc:{data['oi_osc']} | LS-osc:{data['ls_osc']}"
        )
        await cb.message.edit_text(txt, reply_markup=main_menu_kb())
    await state.clear()
    await cb.answer()

# ===== Run Once =====
@router.callback_query(F.data == "menu:runonce")
async def on_runonce_menu(cb: CallbackQuery, state: FSMContext, repo: Repo):
    await state.update_data(action="runonce")
    await _show_symbol_page(cb, repo, prefix="run", page=1)
    await cb.answer()

@router.callback_query(F.data.startswith("run:page:"))
async def on_run_page(cb: CallbackQuery, state: FSMContext, repo: Repo):
    _, _, page, q = cb.data.split(":", 3)
    await _show_symbol_page(cb, repo, prefix="run", page=int(page), q=(q or None))
    await cb.answer()

@router.callback_query(F.data == "run:search")
async def on_run_search(cb: CallbackQuery, state: FSMContext):
    await state.set_state(Flow.waiting_custom_symbol)
    await state.update_data(action="run_search")
    await cb.message.edit_text("Type part of the symbol to evaluate:", reply_markup=back_kb())
    await cb.answer()

@router.callback_query(F.data.startswith("run:"))
async def on_run_symbol(cb: CallbackQuery, repo: Repo, svc: EvaluationService, state: FSMContext):
    _, payload = cb.data.split(":", 1)
    sym = normalize_symbol(payload)
    if sym in ("page", "search"):
        return
    user_cfg = await repo.get_user_config(str(cb.message.chat.id))
    cfg = user_cfg if user_cfg else default_strategy_config()
    strat = StrategyFactory.create("oils", cfg)
    try:
        meta = await svc.evaluate_symbol(sym, strat)
        await cb.message.edit_text(EvaluationService.fmt_alert(sym, meta), parse_mode=ParseMode.HTML, reply_markup=main_menu_kb())
    except Exception as e:
        await cb.message.edit_text(f"Error: {e}", reply_markup=main_menu_kb())
    await state.clear()
    await cb.answer()

# ===== Shared text inputs (search & custom symbol from older flow) =====
@router.message(Flow.waiting_custom_symbol)
async def on_custom_symbol(m: Message, repo: Repo, svc: EvaluationService, state: FSMContext):
    data = await state.get_data()
    action = data.get("action")
    text = (m.text or "").strip().upper()

    if action == "sub_search":
        # show first page of search matches
        class _Shim:  # reuse _show_symbol_page
            def __init__(self, message): self.message = message
        await _show_symbol_page(_Shim(m), repo, prefix="sub", page=1, q=text)

    elif action == "unsub_search":
        class _Shim:
            def __init__(self, message): self.message = message
        await _show_symbol_page(_Shim(m), repo, prefix="unsub", page=1, q=text)

    elif action == "last_search":
        class _Shim:
            def __init__(self, message): self.message = message
        await _show_symbol_page(_Shim(m), repo, prefix="last", page=1, q=text)

    elif action == "run_search":
        class _Shim:
            def __init__(self, message): self.message = message
        await _show_symbol_page(_Shim(m), repo, prefix="run", page=1, q=text)

    else:
        await m.answer("Unknown action.", reply_markup=main_menu_kb())

    await state.clear()
