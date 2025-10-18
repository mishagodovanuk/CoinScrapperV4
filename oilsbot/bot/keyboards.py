from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📥 Subscribe", callback_data="menu:subscribe")],
        [InlineKeyboardButton(text="📤 Unsubscribe", callback_data="menu:unsubscribe")],
        [InlineKeyboardButton(text="📋 My Subscriptions", callback_data="menu:list")],
        [InlineKeyboardButton(text="📈 Run Once", callback_data="menu:runonce")],
        [InlineKeyboardButton(text="🧾 Last Signal", callback_data="menu:last")],
        [InlineKeyboardButton(text="⚙️ Set Config", callback_data="menu:setcfg")],
    ])

def back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Back", callback_data="menu:back")]
    ])

def pick_symbols_kb(prefix: str, symbols: list[str], page: int, pages: int, q: str | None = None) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=s, callback_data=f"{prefix}:{s}")] for s in symbols]
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="◀︎ Prev", callback_data=f"{prefix}:page:{page-1}:{q or ''}"))
    nav.append(InlineKeyboardButton(text=f"Page {page}/{max(pages,1)}", callback_data="noop"))
    if page < pages:
        nav.append(InlineKeyboardButton(text="Next ▶︎", callback_data=f"{prefix}:page:{page+1}:{q or ''}"))
    rows.append(nav)
    rows.append([
        InlineKeyboardButton(text="🔎 Search", callback_data=f"{prefix}:search"),
        InlineKeyboardButton(text="⬅️ Back", callback_data="menu:back")
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)
