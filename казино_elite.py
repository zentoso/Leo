import asyncio
import random
from collections import deque
from datetime import datetime

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice


# ================================================
#                     НАСТРОЙКИ
# ================================================

TOKEN = "8674687974:AAFwDICxo3y4ckcE3XoI6kYPbQXcWyoCMsk"
PROVIDER_TOKEN = ""   # Пусто для оплаты звёздами (XTR)
ADMIN_ID = 8505294108

HISTORY_LIMIT = 5

# ── Лог-чат (супергруппа с топиками) ────────────
LOG_CHAT_ID         = -1003668691520   # ID супергруппы
LOG_TOPIC_BETS      = 2                # ставки
LOG_TOPIC_TOPUP     = 3                # пополнения
LOG_TOPIC_WITHDRAW  = 5                # заявки на вывод
LOG_TOPIC_REFS      = 885              # кто зашёл по чьей ссылке (реф-регистрации)
LOG_TOPIC_REF_INCOME = 884             # начисление % рефереру


async def log_bet(uid: int, uname: str, game: str, bet: int, result: str, win: int = 0) -> None:
    """Лог ставки в топик 2."""
    if win > 0:
        result_line = f"✅ {result} +{win} ⭐"
    else:
        result_line = f"❌ {result}"
    text = (
        f"🎰 Ставка\n"
        f"👤 <code>{uid}</code> @{uname}\n"
        f"🎮 {game} | Ставка: {bet} ⭐\n"
        f"{result_line}"
    )
    try:
        await bot.send_message(LOG_CHAT_ID, text, message_thread_id=LOG_TOPIC_BETS, parse_mode="HTML")
    except Exception:
        pass


async def log_topup(uid: int, uname: str, amount: int, balance: int) -> None:
    """Лог пополнения в топик 3."""
    text = (
        f"💰 Пополнение\n"
        f"👤 <code>{uid}</code> @{uname}\n"
        f"➕ {amount} ⭐\n"
        f"💼 Баланс: {balance} ⭐"
    )
    try:
        await bot.send_message(LOG_CHAT_ID, text, message_thread_id=LOG_TOPIC_TOPUP, parse_mode="HTML")
    except Exception:
        pass


async def log_ref_join(new_uid: int, new_uname: str, ref_uid: int, ref_uname: str, ref_total: int) -> None:
    """Лог новой реферальной регистрации в топик 885."""
    ref_link = f"https://t.me/{BOT_USERNAME}?start={ref_uid}" if BOT_USERNAME else f"tg://user?id={ref_uid}"
    text = (
        f"👥 Новый реферал\n"
        f"➕ Пришёл: <code>{new_uid}</code> @{new_uname}\n"
        f"🔗 По ссылке: <a href=\"{ref_link}\"><code>{ref_uid}</code> @{ref_uname}</a>\n"
        f"👥 Всего рефов у пригласившего: {ref_total}"
    )
    try:
        await bot.send_message(LOG_CHAT_ID, text, message_thread_id=LOG_TOPIC_REFS, parse_mode="HTML",
                               disable_web_page_preview=True)
    except Exception:
        pass


async def log_ref_income(ref_uid: int, ref_uname: str, loser_uid: int, loser_uname: str,
                         lost_amount: int, income: float) -> None:
    """Лог начисления % реферальных денег в топик 884."""
    text = (
        f"💸 Реф-доход\n"
        f"👤 Реферер: <code>{ref_uid}</code> @{ref_uname}\n"
        f"🎰 Реферал <code>{loser_uid}</code> @{loser_uname} проиграл {lost_amount} ⭐\n"
        f"📥 Начислено: +{income:.5f} ⭐ (25%)"
    )
    try:
        await bot.send_message(LOG_CHAT_ID, text, message_thread_id=LOG_TOPIC_REF_INCOME, parse_mode="HTML")
    except Exception:
        pass


async def log_withdraw_request(req_id: int, uid: int, uname: str, amount: int) -> None:
    """Лог заявки на вывод (казино) в топик 5 с кнопками Отклонить | Сделано."""
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"log_deny_{req_id}"),
        InlineKeyboardButton(text="✅ Сделано",   callback_data=f"log_ok_{req_id}"),
    ]])
    text = (
        f"📤 Заявка на вывод #{req_id}\n"
        f"👤 <code>{uid}</code> @{uname}\n"
        f"💸 {amount} ⭐\n"
        f"📌 Источник: Казино"
    )
    try:
        await bot.send_message(
            LOG_CHAT_ID, text,
            message_thread_id=LOG_TOPIC_WITHDRAW,
            reply_markup=kb,
            parse_mode="HTML",
        )
    except Exception:
        pass


async def log_ref_withdraw_request(req_id: int, uid: int, uname: str, amount: int) -> None:
    """Лог заявки на вывод с рефералов в топик 5 с кнопками Отклонить | Сделано."""
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"log_ref_deny_{req_id}"),
        InlineKeyboardButton(text="✅ Сделано",   callback_data=f"log_ref_ok_{req_id}"),
    ]])
    text = (
        f"📤 Заявка на вывод #{req_id}\n"
        f"👤 <code>{uid}</code> @{uname}\n"
        f"💸 {amount} ⭐\n"
        f"📌 Источник: Рефералы"
    )
    try:
        await bot.send_message(
            LOG_CHAT_ID, text,
            message_thread_id=LOG_TOPIC_WITHDRAW,
            reply_markup=kb,
            parse_mode="HTML",
        )
    except Exception:
        pass


# ================================================
#                  ИНИЦИАЛИЗАЦИЯ
# ================================================

bot = Bot(TOKEN)
dp  = Dispatcher()

balances:     dict[int, float]        = {}
usernames:    dict[int, str]        = {}
history:      dict[int, deque]      = {}

# промокоды: код -> {"activations": int, "stars": int, "used_by": set()}
promocodes:   dict[str, dict]       = {}
promo_used:   set[tuple]            = set()

# Заявки на вывод: request_id -> {"uid": int, "amount": int, "username": str}
withdraw_requests: dict[int, dict]  = {}
withdraw_counter:  int              = 0

# Рефералы: uid -> ref_by (кто пригласил)
referrals: dict[int, int]           = {}
# Кол-во приглашённых: uid -> список uid рефералов
ref_invited: dict[int, list]        = {}
# Заработок реферала: uid -> float (накопленный баланс с рефералов)
ref_earned: dict[int, float]        = {}
# Приглашённые сегодня: uid -> {"date": str, "count": int}
ref_today: dict[int, dict]          = {}
# Заявки на вывод с рефералов: req_id -> {"uid", "amount"}
ref_withdraw_requests: dict[int, dict] = {}
ref_withdraw_counter: int           = 0

REF_PERCENT = 0.25   # 25% от проигрыша реферала
REF_MIN_WITHDRAW = 75  # минимум для вывода реф-заработка

# Сессии игры в мины: uid -> {"bet": int, "mines": int, "board": list, "revealed": set, "opened": int}
mines_sessions: dict[int, dict]     = {}

# Сессии башни: uid -> {"bet": int, "mines": int, "floors": list[list], "current_floor": int, "done": bool}
tower_sessions: dict[int, dict]     = {}

# Сессии краша: uid -> {"bet": int, "multiplier": float, "crashed": bool, "task": asyncio.Task}
crash_sessions: dict[int, dict]     = {}

# Сессии блэкджека: uid -> {"bet": int, "player": list, "dealer": list, "deck": list, "done": bool}
blackjack_sessions: dict[int, dict] = {}

# Статистика: uid -> {"games": int, "wins": int, "losses": int, "wagered": int, "won": int, "biggest_win": int}
stats: dict[int, dict]              = {}

# ================================================
#              БАШНЯ — ТАБЛИЦА КОЭФФИЦИЕНТОВ
# ================================================
# TOWER_MULTS[mines_count] = [mult_floor1, mult_floor2, ..., mult_floor5]
# Башен 5, поле каждой башни 1×5 (5 клеток, выбрать одну)
_TOWER_MULTS_BASE: dict[int, list[float]] = {
    1: [1.19, 1.49, 1.86, 2.32, 2.90],
    2: [1.58, 2.62, 4.44, 7.33, 10.25],
    3: [2.38, 5.94, 10.80, 27.10, 72.70],
    4: [4.75, 13.70, 58.70, 153.10, 285.70],
}

def get_tower_multipliers(mines: int, bet: int) -> list[float]:
    base = _TOWER_MULTS_BASE[mines]
    if bet > 35:
        return [round(m * _HIGH_BET_PENALTY, 2) for m in base]
    return base


# ================================================
#              МИНЫ — ТАБЛИЦА КОЭФФИЦИЕНТОВ
# ================================================

# Базовые коэффициенты (для ставки ≤ 35 ⭐)
_MINES_MULTS_BASE: dict[int, list[float]] = {
    3:  [1.01, 1.16, 1.33, 1.55, 1.8, 2.13, 2.51, 3.03, 3.68, 4.52,
         5.66, 7.19, 9.36, 12.48, 17.16, 24.51, 36.77, 58.83, 102.99, 205.98, 514.96, 2059.39],
    4:  [1.07, 1.28, 1.55, 1.88, 2.33, 2.92, 3.7, 4.75, 6.22, 8.29,
         11.31, 15.84, 22.87, 34.32, 53.94, 89.9, 161.8, 323.61, 755.19, 2265.28, 11326.42],
    5:  [1.11, 1.41, 1.8, 2.33, 3.07, 4.09, 5.55, 7.69, 10.89, 15.83,
         23.77, 36.96, 60.06, 102.99, 188.81, 377.62, 849.57, 2265.28, 7929.08, 47572.49],
    6:  [1.18, 1.56, 2.13, 2.92, 4.09, 5.84, 8.54, 12.81, 19.8, 31.68,
         52.81, 92.42, 171.66, 343.31, 755.19, 1887.98, 5663.95, 22655.79, 158608.5],
    7:  [1.24, 1.75, 2.51, 3.7, 5.55, 8.54, 13.52, 22.13, 37.62, 66.88,
         125.41, 250.83, 543.46, 1304.3, 3586.67, 11955.4, 53813.01, 430375.5],
    8:  [1.32, 1.96, 2.97, 4.61, 7.31, 11.88, 19.8, 34.0, 60.06, 109.2,
         204.75, 397.88, 812.25, 1762.5, 4116.0, 10699.0, 42796.0],
    9:  [1.4, 2.19, 3.5, 5.72, 9.6, 16.5, 29.18, 53.15, 99.64, 192.18,
         381.0, 782.0, 1673.0, 3774.0, 9184.0, 27552.0],
    10: [1.49, 2.46, 4.14, 7.12, 12.6, 22.9, 43.0, 83.4, 167.0, 343.0,
         730.0, 1623.0, 3793.0, 9484.0, 28451.0],
    11: [1.59, 2.76, 4.9, 8.9, 16.7, 32.4, 64.8, 134.0, 286.0, 630.0,
         1450.0, 3480.0, 8701.0, 26103.0],
    12: [1.7, 3.11, 5.81, 11.1, 21.9, 44.8, 95.0, 208.0, 474.0, 1122.0,
         2776.0, 7215.0, 21645.0],
    13: [1.82, 3.51, 6.91, 13.97, 29.2, 63.4, 143.0, 335.0, 814.0, 2072.0,
         5594.0, 16782.0],
    14: [1.96, 3.98, 8.25, 17.6, 39.1, 90.8, 220.0, 561.0, 1497.0, 4191.0,
         13412.0],
    15: [2.12, 4.55, 9.97, 22.4, 52.9, 131.0, 342.0, 942.0, 2769.0, 8766.0],
    16: [2.3, 5.24, 12.2, 29.3, 74.5, 201.0, 581.0, 1816.0, 6235.0],
    17: [2.5, 5.99, 14.8, 38.0, 105.0, 315.0, 1049.0, 3933.0],
}

# При ставке > 35 ⭐ коэффициенты режутся на 15% (казино зарабатывает больше)
_HIGH_BET_PENALTY = 0.75


def get_mines_multipliers(mines: int, bet: int) -> list[float]:
    base = _MINES_MULTS_BASE[mines]
    if bet > 35:
        return [round(m * _HIGH_BET_PENALTY, 2) for m in base]
    return base


# ================================================
#                    СОСТОЯНИЯ
# ================================================

class TopUp(StatesGroup):
    waiting_amount = State()

class MinesGame(StatesGroup):
    choosing_bet   = State()
    choosing_mines = State()
    playing        = State()

class TowerGame(StatesGroup):
    choosing_bet   = State()
    choosing_mines = State()
    playing        = State()

class DiceGame(StatesGroup):
    choosing_bet  = State()
    choosing_game = State()

class FootballGame(StatesGroup):
    choosing_bet  = State()
    choosing_game = State()

class BasketballGame(StatesGroup):
    choosing_bet  = State()
    choosing_game = State()

class SectorGame(StatesGroup):
    choosing_bet  = State()
    choosing_game = State()

class CrashGame(StatesGroup):
    choosing_bet = State()
    playing      = State()

class BlackjackGame(StatesGroup):
    choosing_bet = State()
    playing      = State()

class GuessGame(StatesGroup):
    choosing_bet   = State()
    choosing_number = State()

class DartsGame(StatesGroup):
    choosing_bet  = State()
    choosing_zone = State()

class WithdrawStates(StatesGroup):
    waiting_amount = State()

class AdminStates(StatesGroup):
    credit_input     = State()
    deduct_input     = State()
    broadcast_input  = State()
    promo_input      = State()
    withdraw_process = State()


# ================================================
#                     КНОПКИ
# ================================================

def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎰  Играть",          callback_data="games_menu"),
            InlineKeyboardButton(text="💎  Профиль",         callback_data="profile"),
        ],
        [
            InlineKeyboardButton(text="📈  Статистика",      callback_data="my_stats"),
            InlineKeyboardButton(text="🎁  Промокод",        callback_data="promo_enter"),
        ],
        [
            InlineKeyboardButton(text="💸  Вывод звёзд",    callback_data="withdraw"),
            InlineKeyboardButton(text="👥  Рефералы",        callback_data="referral"),
        ],
        [
            InlineKeyboardButton(text="ℹ️  О казино",        callback_data="about"),
            InlineKeyboardButton(text="🆘  Поддержка",       callback_data="support"),
        ],
    ])


def games_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="💣  Мины",          callback_data="play_mines"),
            InlineKeyboardButton(text="🗼  Башня",          callback_data="play_tower"),
        ],
        [
            InlineKeyboardButton(text="🎲  Кубики",        callback_data="play_dice"),
            InlineKeyboardButton(text="🤖  Сектор",        callback_data="play_sector"),
        ],
        [
            InlineKeyboardButton(text="⚽  Футбол",        callback_data="play_football"),
            InlineKeyboardButton(text="🏀  Баскетбол",     callback_data="play_basketball"),
        ],
        [
            InlineKeyboardButton(text="🚀  Краш",          callback_data="play_crash"),
            InlineKeyboardButton(text="🃏  Блэкджек",      callback_data="play_blackjack"),
        ],
        [
            InlineKeyboardButton(text="🎲  Угадайка",      callback_data="play_guess"),
            InlineKeyboardButton(text="🎯  Дартс",         callback_data="play_darts"),
        ],
        [InlineKeyboardButton(text="◀️  Главное меню", callback_data="back_main")],
    ])


def profile_menu(user_id: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="💳  Пополнить",     callback_data="topup"),
            InlineKeyboardButton(text="💸  Вывести",       callback_data="withdraw"),
        ],
        [
            InlineKeyboardButton(text="◀️  Главное меню", callback_data="back_main"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def mines_count_keyboard() -> InlineKeyboardMarkup:
    """Кнопки выбора количества мин 3-17."""
    rows = []
    nums = list(range(3, 18))
    for i in range(0, len(nums), 5):
        row = [InlineKeyboardButton(text=f"💣 {n}", callback_data=f"mines_cnt_{n}") for n in nums[i:i+5]]
        rows.append(row)
    rows.append([InlineKeyboardButton(text="◀️  Назад", callback_data="back_main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def mines_board_keyboard(board: list[list[str]], revealed: set, game_over: bool = False) -> InlineKeyboardMarkup:
    """Отрисовка поля 5×5."""
    rows = []
    for r in range(5):
        row = []
        for c in range(5):
            idx = r * 5 + c
            if idx in revealed:
                cell = board[r][c]  # 💣 или 💎
                row.append(InlineKeyboardButton(text=cell, callback_data="mines_noop"))
            else:
                if game_over:
                    # показать все мины
                    cell = board[r][c] if board[r][c] == "💣" else "🟦"
                    row.append(InlineKeyboardButton(text=cell, callback_data="mines_noop"))
                else:
                    row.append(InlineKeyboardButton(text="🟦", callback_data=f"mines_open_{idx}"))
        rows.append(row)

    if not game_over:
        rows.append([
            InlineKeyboardButton(text="💰  Забрать выигрыш", callback_data="mines_cashout"),
        ])
    rows.append([InlineKeyboardButton(text="◀️  Выйти", callback_data="back_main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def tower_mines_keyboard() -> InlineKeyboardMarkup:
    """Выбор мин для башни: 1-4."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="💣 × 1  — лёгкий",   callback_data="tower_cnt_1"),
            InlineKeyboardButton(text="💣 × 2  — средний",  callback_data="tower_cnt_2"),
        ],
        [
            InlineKeyboardButton(text="💣 × 3  — сложный",  callback_data="tower_cnt_3"),
            InlineKeyboardButton(text="💣 × 4  — хардкор",  callback_data="tower_cnt_4"),
        ],
        [InlineKeyboardButton(text="◀️  Назад", callback_data="games_menu")],
    ])



# ── Админ-панель ────────────────────────────────

def admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="➕  Начислить",        callback_data="adm_credit"),
            InlineKeyboardButton(text="➖  Списать",          callback_data="adm_deduct"),
        ],
        [
            InlineKeyboardButton(text="📢  Рассылка",         callback_data="adm_broadcast"),
            InlineKeyboardButton(text="👥  Пользователи",     callback_data="adm_users"),
        ],
        [
            InlineKeyboardButton(text="🎁  Создать промокод", callback_data="adm_promo"),
            InlineKeyboardButton(text="📋  Промокоды",        callback_data="adm_promo_list"),
        ],
        [
            InlineKeyboardButton(text="📤  Заявки на вывод",  callback_data="adm_withdraws"),
        ],
        [InlineKeyboardButton(text="◀️  Главное меню", callback_data="back_main")],
    ])


def promo_back() -> InlineKeyboardMarkup:
    """Кнопка «Назад» → возврат в главное меню из раздела промокода."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️  Главное меню", callback_data="back_main")],
    ])


def admin_back() -> InlineKeyboardMarkup:
    """Кнопка «Назад» → возврат в админ-меню."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️  Назад в панель", callback_data="adm_back")],
    ])


def broadcast_cancel() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✖️  Отмена", callback_data="adm_back")],
    ])


# ================================================
#                    УТИЛИТЫ
# ================================================

def ensure_user(user_id: int) -> None:
    balances.setdefault(user_id, 0.0)


def ensure_stats(user_id: int) -> None:
    stats.setdefault(user_id, {
        "games": 0, "wins": 0, "losses": 0,
        "wagered": 0, "won": 0, "biggest_win": 0,
    })


def record_bet(user_id: int, bet: int, win: int) -> None:
    """Записывает результат игры в статистику. win=0 означает проигрыш."""
    ensure_stats(user_id)
    s = stats[user_id]
    s["games"]   += 1
    s["wagered"] += bet
    if win > 0:
        s["wins"] += 1
        s["won"]  += win
        if win > s["biggest_win"]:
            s["biggest_win"] = win
    else:
        s["losses"] += 1
        # Начисляем 25% рефереру, если есть
        if user_id in referrals:
            ref_uid = referrals[user_id]
            ref_earned.setdefault(ref_uid, 0.0)
            income = round(bet * REF_PERCENT, 5)
            ref_earned[ref_uid] = round(ref_earned[ref_uid] + income, 5)
            # Лог начисления реф-дохода
            loser_uname = usernames.get(user_id, "—")
            ref_uname = usernames.get(ref_uid, "—")
            asyncio.ensure_future(log_ref_income(ref_uid, ref_uname, user_id, loser_uname, bet, income))


def make_mines_board(mines_count: int) -> list[list[str]]:
    """Создаёт поле 5×5 со случайно расставленными минами."""
    cells = ["💎"] * (25 - mines_count) + ["💣"] * mines_count
    random.shuffle(cells)
    board = []
    for i in range(5):
        board.append(cells[i*5:(i+1)*5])
    return board


def mines_status_text(uid: int) -> str:
    sess = mines_sessions[uid]
    bet     = sess["bet"]
    mines   = sess["mines"]
    opened  = sess["opened"]
    mults   = get_mines_multipliers(mines, bet)
    current_mult = mults[opened - 1] if opened > 0 else 1.0
    safe_left = 25 - mines - opened
    win_now   = round(bet * current_mult, 2) if opened > 0 else 0

    mult_preview = ""
    if opened < len(mults):
        next_mult = mults[opened]
        mult_preview = f"  →  x{next_mult}"

    progress_bar = "💎" * opened + "🟦" * (25 - mines - opened) + "💣" * mines
    # краткая шкала прогресса
    pct = int((opened / (25 - mines)) * 10) if (25 - mines) > 0 else 0
    bar = "█" * pct + "░" * (10 - pct)

    return (
        f"💣 Мины  ·  Ставка: {bet} ⭐  ·  Мин: {mines}\n"
        f"Открыто: {opened}  ·  Осталось безопасных: {safe_left}\n"
        f"[{bar}]\n\n"
        f"Множитель: x{current_mult}{mult_preview}\n"
        f"{'💰  Можно забрать: ' + str(win_now) + ' ⭐' if opened > 0 else '🟦  Открывай клетки!'}"
    )


def resolve_user(target: str) -> int | None:
    """Находит user_id по числовому ID или по @username (без @)."""
    target = target.lstrip("@")
    # Попытка как числовой ID
    if target.isdigit():
        uid = int(target)
        if uid in balances:
            return uid
        # Пользователь мог ещё не открывать бот, но мы всё равно вернём ID
        return uid
    # Поиск по username
    target_lower = target.lower()
    for uid, uname in usernames.items():
        if uname.lower() == target_lower:
            return uid
    return None





# ================================================
#                /start  /  ГЛАВНОЕ МЕНЮ
# ================================================

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    usernames[uid] = message.from_user.username or message.from_user.first_name
    await state.clear()

    # Обработка реферальной ссылки: /start <ref_uid>
    args = message.text.split(maxsplit=1)
    if len(args) > 1:
        try:
            ref_uid = int(args[1])
            if ref_uid != uid and uid not in referrals and ref_uid in balances:
                referrals[uid] = ref_uid
                ref_invited.setdefault(ref_uid, []).append(uid)
                ref_earned.setdefault(ref_uid, 0.0)
                # Счётчик приглашённых сегодня
                today = datetime.now().strftime("%Y-%m-%d")
                if ref_uid not in ref_today or ref_today[ref_uid]["date"] != today:
                    ref_today[ref_uid] = {"date": today, "count": 0}
                ref_today[ref_uid]["count"] += 1
                # Лог новой реферальной регистрации
                ref_uname = usernames.get(ref_uid, "—")
                ref_total = len(ref_invited.get(ref_uid, []))
                new_uname = message.from_user.username or message.from_user.first_name
                asyncio.create_task(log_ref_join(uid, new_uname, ref_uid, ref_uname, ref_total))
        except (ValueError, TypeError):
            pass

    await message.answer(
        "💎 DIAMOND CASINO\n"
        "<blockquote>"
        "💣  Мины — открывай клетки, наращивай множитель\n"
        "🗼  Башня — поднимайся выше, забирай кэф\n"
        "🎲  Кубики — ставь на исход броска\n"
        "⚽  Футбол / 🏀 Баскетбол — спортивные ставки\n"
        "🤖  Сектор — угадай зону кубика\n"
        "🚀  Краш — успей забрать до взрыва\n"
        "🃏  Блэкджек — побей дилера\n"
        "🎲  Угадайка — угадай число кубика (×5.7)\n"
        "🎯  Дартс — красное, белое, центр или мимо"
        "</blockquote>\n\n"
        f"⭐  Твой баланс: {balances[uid]} ⭐\n\n"
        "Удача — это не случайность. Это твой выбор.",
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "back_main")
async def on_back_main(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    ensure_user(cb.from_user.id)
    await cb.message.edit_text(
        "💎 DIAMOND CASINO\n"
        "<blockquote>"
        "💣  Мины — открывай клетки, наращивай множитель\n"
        "🗼  Башня — поднимайся выше, забирай кэф\n"
        "🎲  Кубики — ставь на исход броска\n"
        "⚽  Футбол / 🏀 Баскетбол — спортивные ставки\n"
        "🤖  Сектор — угадай зону кубика\n"
        "🚀  Краш — успей забрать до взрыва\n"
        "🃏  Блэкджек — побей дилера\n"
        "🎲  Угадайка — угадай число кубика (×5.7)\n"
        "🎯  Дартс — красное, белое, центр или мимо"
        "</blockquote>\n\n"
        f"⭐  Твой баланс: {balances[cb.from_user.id]} ⭐",
        reply_markup=main_menu(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.callback_query(F.data == "support")
async def on_support(cb: types.CallbackQuery) -> None:
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬  Написать в поддержку", url="https://t.me/remottag")],
        [InlineKeyboardButton(text="◀️  Главное меню", callback_data="back_main")],
    ])
    await cb.message.edit_text(
        "🆘 Поддержка\n"
        "Возникла проблема или вопрос?\n"
        "Напиши нам — ответим быстро.",
        reply_markup=kb,
        parse_mode="HTML",
    )
    await cb.answer()



# ================================================

@dp.callback_query(F.data == "profile")
async def on_profile(cb: types.CallbackQuery) -> None:
    ensure_user(cb.from_user.id)
    uid = cb.from_user.id

    header = (
        f"💎 Профиль\n"
        f"👤  {cb.from_user.first_name}\n"
        f"🆔  <code>{uid}</code>\n\n"
        f"⭐  Баланс: {balances[uid]} ⭐\n"
    )
    text = header

    await cb.message.edit_text(text, reply_markup=profile_menu(uid), parse_mode="HTML")
    await cb.answer()


# ================================================
#                 СТАТИСТИКА АККАУНТА
# ================================================

@dp.callback_query(F.data == "my_stats")
async def show_my_stats(cb: types.CallbackQuery) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    ensure_stats(uid)
    s = stats[uid]

    games    = s["games"]
    wins     = s["wins"]
    losses   = s["losses"]
    wagered  = s["wagered"]
    won      = s["won"]
    biggest  = s["biggest_win"]

    winrate = f"{wins / games * 100:.1f}%" if games > 0 else "—"
    profit  = won - wagered

    profit_line = f"+{profit} ⭐" if profit >= 0 else f"{profit} ⭐"

    text = (
        f"📈 Статистика\n"
        f"👤  {cb.from_user.first_name}\n"
        f"⭐  Баланс: {balances[uid]} ⭐\n\n"
        f"🎮  Игр сыграно: {games}\n"
        f"✅  Побед: {wins}\n"
        f"❌  Поражений: {losses}\n"
        f"🎯  Винрейт: {winrate}\n\n"
        f"💸  Поставлено: {wagered} ⭐\n"
        f"💰  Выиграно: {won} ⭐\n"
        f"📊  Профит: {profit_line}\n"
        f"🏆  Крупнейший выигрыш: {biggest} ⭐"
    )

    back_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️  Главное меню", callback_data="back_main")],
    ])
    await cb.message.edit_text(text, reply_markup=back_kb, parse_mode="HTML")
    await cb.answer()


# ================================================
#                    О БОТЕ / ИГРЫ МЕНЮ
# ================================================

@dp.callback_query(F.data == "games_menu")
async def on_games_menu(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cb.message.edit_text(
        "🎰 Выбор игры\n"
        "<blockquote>"
        "💣  Мины — открывай клетки, не задень мину\n"
        "🗼  Башня — поднимайся по этажам, забирай кэф\n"
        "🎲  Кубики — чёт/нечет, больше/меньше, дуэль\n"
        "⚽  Футбол — гол или мимо?\n"
        "🏀  Баскетбол — попадёт в кольцо?\n"
        "🤖  Сектор — угадай зону кубика\n"
        "🚀  Краш — забери до краша\n"
        "🃏  Блэкджек — побей дилера\n"
        "🎲  Угадайка — угадай число кубика (×5.7)\n"
        "🎯  Дартс — красное, белое, центр или мимо"
        "</blockquote>",
        reply_markup=games_menu(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.callback_query(F.data == "about")
async def on_about(cb: types.CallbackQuery) -> None:
    back_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎰  Играть!", callback_data="games_menu")],
        [InlineKeyboardButton(text="◀️  Назад",   callback_data="back_main")],
    ])
    text = (
        "💎 DIAMOND CASINO\n"
        "<blockquote>"
        "💣  Мины\n"
        "Открывай клетки на поле 5×5. Каждый безопасный шаг "
        "увеличивает множитель. Задел мину — ставка сгорает.\n\n"
        "🗼  Башня\n"
        "5 этажей, на каждом — спрятаны мины. Чем выше поднялся, "
        "тем больше кэф. Можно забрать выигрыш в любой момент.\n\n"
        "🎲  Кубики\n"
        "Чёт / нечет, больше / меньше, дуэль двух кубиков, ничья.\n\n"
        "⚽ / 🏀  Спорт\n"
        "Угадай исход: гол или мимо.\n\n"
        "🤖  Сектор\n"
        "Три сектора на кубике — выбери правильный.\n\n"
        "🚀  Краш\n"
        "Ракета взлетает — множитель растёт. Забери деньги до краша!\n\n"
        "🃏  Блэкджек\n"
        "Набери 21 или больше дилера. Блэкджек = ×2.5, победа = ×2.\n\n"
        "🎲  Угадайка\n"
        "Угадай число, которое выпадет на кубике (1–6). Правильно — ×5.7.\n\n"
        "🎯  Дартс\n"
        "Бросок дротика: поставь на красное (×1.92), белое (×2.3), центр (×5.7) или мимо (×5.7).\n\n"
        "💸  Вывод от 75 ⭐ — обрабатывается вручную."
        "</blockquote>"
    )
    await cb.message.edit_text(text, reply_markup=back_kb, parse_mode="HTML")
    await cb.answer()


# ================================================
#                  ИГРА МИНЫ
# ================================================

@dp.callback_query(F.data == "play_mines")
async def on_play_mines(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.set_state(MinesGame.choosing_bet)
    await cb.message.edit_text(
        "💣 Мины\n"
        "Поле 5×5 — открывай клетки одну за другой.\n"
        "Каждая безопасная клетка увеличивает множитель.\n"
        "Нашёл мину — ставка сгорает.\n"
        "Можно забрать выигрыш в любой момент.\n\n"
        f"⭐  Баланс: {balances.get(cb.from_user.id, 0)} ⭐\n\n"
        "Введи сумму ставки:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️  Назад", callback_data="back_main")]
        ]),
    )
    await cb.answer()


@dp.message(MinesGame.choosing_bet)
async def mines_bet_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    usernames[uid] = message.from_user.username or message.from_user.first_name

    try:
        bet = int(message.text.strip())
        if bet <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введи целое положительное число.")
        return

    if bet < 5:
        await message.answer("❌ Минимальная ставка — 5 ⭐.")
        return

    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно средств. Баланс: {balances[uid]} ⭐", parse_mode="HTML")
        return

    await state.update_data(bet=bet)
    await state.set_state(MinesGame.choosing_mines)

    mults_preview = {
        3: "x1.01 → x1.16 → ...",
        5: "x1.11 → x1.41 → ...",
        10: "x1.49 → x2.46 → ...",
        17: "x2.5 → x5.99 → ...",
    }

    await message.answer(
        f"💣 Мины — выбор сложности\n"
        f"⭐  Ставка: {bet} ⭐\n\n"
        f"<blockquote>"
        f"3 мины  →  минимальный риск\n"
        f"7–10 мин  →  средний риск\n"
        f"15–17 мин  →  безумный кэф"
        f"</blockquote>\n\n"
        f"Выбери количество мин:",
        reply_markup=mines_count_keyboard(),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("mines_cnt_"))
async def mines_count_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)

    data = await state.get_data()
    bet = data.get("bet")
    if not bet:
        await cb.answer("Сессия истекла, начни заново.", show_alert=True)
        await state.clear()
        return

    mines_cnt = int(cb.data.split("_")[2])

    # Списываем ставку
    if balances[uid] < bet:
        await cb.answer("Недостаточно ⭐!", show_alert=True)
        return

    balances[uid] -= bet

    # Создаём поле
    board = make_mines_board(mines_cnt)
    mines_sessions[uid] = {
        "bet":     bet,
        "mines":   mines_cnt,
        "board":   board,
        "revealed": set(),
        "opened":  0,
    }

    # Показываем список коэффициентов
    mults = get_mines_multipliers(mines_cnt, bet)
    mults_str = " → ".join(f"x{m}" for m in mults)

    await state.set_state(MinesGame.playing)
    await cb.message.edit_text(
        f"💣 Мины  ·  {mines_cnt} мин на поле\n"
        f"<i>Коэффициенты: {mults_str}</i>\n\n"
        + mines_status_text(uid),
        reply_markup=mines_board_keyboard(board, set()),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.callback_query(F.data == "mines_noop")
async def mines_noop(cb: types.CallbackQuery) -> None:
    await cb.answer()


@dp.callback_query(F.data.startswith("mines_open_"))
async def mines_open_cell(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    sess = mines_sessions.get(uid)
    if not sess:
        await cb.answer("Нет активной игры.", show_alert=True)
        return

    idx = int(cb.data.split("_")[2])
    if idx in sess["revealed"]:
        await cb.answer()
        return

    r, c = idx // 5, idx % 5
    cell = sess["board"][r][c]
    sess["revealed"].add(idx)

    if cell == "💣":
        # Проиграл
        _bet_log = sess["bet"]
        _mines_log = sess["mines"]
        mines_sessions.pop(uid, None)
        await state.set_state(MinesGame.choosing_bet)
        await cb.message.edit_text(
            f"💥 БУМ! Мина!\n"
            f"Ставка {_bet_log} ⭐ сгорела.\n"
            f"⭐  Баланс: {balances[uid]} ⭐\n\n"
            f"<i>Не повезло — попробуй снова.</i>",
            reply_markup=mines_board_keyboard(sess["board"], sess["revealed"], game_over=True),
            parse_mode="HTML",
        )
        await log_bet(uid, usernames.get(uid, "—"), f"💣 Мины ({_mines_log} мин)", _bet_log, "Проигрыш")
        record_bet(uid, _bet_log, 0)
        await cb.answer("💥 Мина!", show_alert=True)
        return

    # Открыли безопасную клетку
    sess["opened"] += 1
    opened = sess["opened"]
    mults  = get_mines_multipliers(sess["mines"], sess["bet"])
    safe_total = 25 - sess["mines"]

    if opened >= safe_total:
        # Открыли все безопасные клетки — автовыигрыш
        mult = mults[min(opened - 1, len(mults) - 1)]
        win  = round(sess["bet"] * mult, 2)
        _bet_log = sess["bet"]; _mines_log = sess["mines"]
        balances[uid] += win
        mines_sessions.pop(uid, None)
        await state.set_state(MinesGame.choosing_bet)
        await cb.message.edit_text(
            f"🏆 Идеально! Все клетки открыты!\n"
            f"Множитель: x{mult}\n"
            f"Выигрыш: +{win} ⭐\n"
            f"⭐  Баланс: {balances[uid]} ⭐",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="💣  Играть ещё", callback_data="play_mines")],
                [InlineKeyboardButton(text="◀️  Игры",       callback_data="games_menu")],
            ]),
            parse_mode="HTML",
        )
        await log_bet(uid, usernames.get(uid, "—"), f"💣 Мины ({_mines_log} мин)", _bet_log, f"Победа x{mult}", win)
        record_bet(uid, _bet_log, win)
        await cb.answer("🎉 Победа!")
        return

    await cb.message.edit_text(
        mines_status_text(uid),
        reply_markup=mines_board_keyboard(sess["board"], sess["revealed"]),
        parse_mode="HTML",
    )
    await cb.answer("✅ Открыто!")


@dp.callback_query(F.data == "mines_cashout")
async def mines_cashout(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    sess = mines_sessions.get(uid)
    if not sess:
        await cb.answer("Нет активной игры.", show_alert=True)
        return

    opened = sess["opened"]
    if opened == 0:
        await cb.answer("Открой хотя бы одну клетку!", show_alert=True)
        return

    mults = get_mines_multipliers(sess["mines"], sess["bet"])
    mult  = mults[min(opened - 1, len(mults) - 1)]
    win   = round(sess["bet"] * mult, 2)
    _bet_log = sess["bet"]; _mines_log = sess["mines"]
    balances[uid] += win
    mines_sessions.pop(uid, None)
    await state.set_state(MinesGame.choosing_bet)

    await cb.message.edit_text(
        f"💰 Выигрыш забран!\n"
        f"Открыто клеток: {opened}\n"
        f"Множитель: x{mult}\n"
        f"Выигрыш: +{win} ⭐\n"
        f"⭐  Баланс: {balances[uid]} ⭐",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💣  Играть ещё", callback_data="play_mines")],
            [InlineKeyboardButton(text="◀️  Игры",       callback_data="games_menu")],
        ]),
        parse_mode="HTML",
    )
    await log_bet(uid, usernames.get(uid, "—"), f"💣 Мины ({_mines_log} мин)", _bet_log, f"Кэшаут x{mult}", win)
    record_bet(uid, _bet_log, win)
    await cb.answer(f"💰 +{win} ⭐")


# ================================================
#                  ИГРА БАШНЯ
# ================================================
# Логика: башня 1 = верхняя (самая сложная, макс. кэф), башня 5 = нижняя (старт, мин. кэф)
# Игрок начинает с Башни 1 (верх) и спускается вниз.
# floor_idx: 0 = Башня 1 (верх), 4 = Башня 5 (низ)
# mults[0] = кэф Башни 1 (верх, выше риск), mults[4] = кэф Башни 5 (низ, ниже риск)

def make_tower_floors(mines_cnt: int) -> list[list[str]]:
    """5 этажей, каждый — 5 клеток с mines_cnt минами."""
    floors = []
    for _ in range(5):
        cells = ["💣"] * mines_cnt + ["💎"] * (5 - mines_cnt)
        random.shuffle(cells)
        floors.append(cells)
    return floors


def tower_status_text(uid: int) -> str:
    sess      = tower_sessions[uid]
    bet       = sess["bet"]
    mines     = sess["mines"]
    floor_idx = sess["current_floor"]   # 0 = Башня 1 (верх), 4 = Башня 5 (низ)
    mults     = get_tower_multipliers(mines, bet)

    passed = floor_idx
    if passed > 0:
        win_mult = mults[passed - 1]
        win_now  = round(bet * win_mult, 2)
        win_line = f"💰  Можно забрать: {win_now} ⭐  (x{win_mult})"
    else:
        win_line = "🟦  Выбери клетку на первом этаже"

    next_line = ""
    if passed < 5:
        next_line = f"\n⬆️  Следующий кэф: x{mults[passed]}"

    floors_passed = "✅ " * passed + f"▶️ " + "🔒 " * (4 - passed) if passed < 5 else "✅ " * 5

    return (
        f"🗼 Башня  ·  Ставка: {bet} ⭐  ·  Мин/этаж: {mines}\n"
        f"Прогресс: {floors_passed.strip()}\n"
        f"Этаж: {floor_idx + 1} из 5\n\n"
        f"{win_line}{next_line}"
    )


def draw_tower_keyboard(uid: int, game_over: bool = False, boom_floor: int = -1) -> InlineKeyboardMarkup:
    """
    Рисуем башню сверху вниз (Башня 1 вверху, Башня 5 внизу).
    floor_idx = текущий активный этаж (0=Б1, 4=Б5).
    passed < floor_idx = уже пройдены.
    """
    sess      = tower_sessions.get(uid, {})
    floor_idx = sess.get("current_floor", 0)
    floors    = sess.get("floors", [])
    revealed  = sess.get("revealed", set())
    rows = []

    for f in range(5):   # 0=Б1 вверху, 4=Б5 внизу
        row = []
        for c in range(5):
            key  = (f, c)
            cell = floors[f][c] if floors else "⬜"

            if key in revealed:
                # Уже открытая клетка этого этажа — показываем что там было
                row.append(InlineKeyboardButton(text=cell, callback_data=f"tower_done_{f}"))
            elif game_over:
                # Конец игры — показываем всё
                row.append(InlineKeyboardButton(text=cell, callback_data="tower_noop"))
            elif f < floor_idx:
                # Уже пройденный этаж (f < текущего) — показываем ✅ но не нажать снова
                row.append(InlineKeyboardButton(text="✅", callback_data=f"tower_done_{f}"))
            elif f == floor_idx:
                # Текущий активный этаж — можно выбрать
                row.append(InlineKeyboardButton(text="🟦", callback_data=f"tower_pick_{f}_{c}"))
            else:
                # Ещё не дошли
                row.append(InlineKeyboardButton(text="🔒", callback_data="tower_locked"))
        rows.append(row)

    if not game_over and floor_idx > 0:
        rows.append([InlineKeyboardButton(text="💰  Забрать выигрыш", callback_data="tower_cashout")])
    rows.append([InlineKeyboardButton(text="◀️  Игры", callback_data="games_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(F.data == "play_tower")
async def on_play_tower(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.set_state(TowerGame.choosing_bet)
    await cb.message.edit_text(
        "🗼 Башня\n"
        "5 этажей, на каждом спрятаны мины.\n"
        "Выбирай клетку — угадал: идёшь выше.\n"
        "Нашёл мину — ставка сгорает.\n"
        "Можно забрать выигрыш в любой момент.\n\n"
        f"⭐  Баланс: {balances.get(cb.from_user.id, 0)} ⭐\n\n"
        "Введи сумму ставки:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️  Назад", callback_data="games_menu")]
        ]),
    )
    await cb.answer()


@dp.message(TowerGame.choosing_bet)
async def tower_bet_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    usernames[uid] = message.from_user.username or message.from_user.first_name

    try:
        bet = int(message.text.strip())
        if bet <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введи целое положительное число.")
        return

    if bet < 5:
        await message.answer("❌ Минимальная ставка — 5 ⭐.")
        return

    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно средств. Баланс: {balances[uid]} ⭐", parse_mode="HTML")
        return

    await state.update_data(bet=bet)
    await state.set_state(TowerGame.choosing_mines)

    await message.answer(
        f"🗼 Башня — сложность\n"
        f"⭐  Ставка: {bet} ⭐\n\n"
        "Выбери количество мин на каждом этаже:",
        reply_markup=tower_mines_keyboard(),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("tower_cnt_"))
async def tower_count_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)

    data = await state.get_data()
    bet = data.get("bet")
    if not bet:
        await cb.answer("Сессия истекла, начни заново.", show_alert=True)
        await state.clear()
        return

    mines_cnt = int(cb.data.split("_")[2])

    if balances[uid] < bet:
        await cb.answer("Недостаточно ⭐!", show_alert=True)
        return

    balances[uid] -= bet

    floors = make_tower_floors(mines_cnt)
    mults  = get_tower_multipliers(mines_cnt, bet)

    tower_sessions[uid] = {
        "bet":           bet,
        "mines":         mines_cnt,
        "floors":        floors,
        "mults":         mults,
        "current_floor": 0,     # 0 = Башня 1 (верх)
        "revealed":      set(),
    }

    await state.set_state(TowerGame.playing)

    mults_str = "  ·  ".join(f"Э{i+1}: x{mults[i]}" for i in range(5))

    await cb.message.edit_text(
        f"🗼 Башня  ·  {mines_cnt} 💣/этаж\n"
        f"<i>{mults_str}</i>\n\n"
        + tower_status_text(uid),
        reply_markup=draw_tower_keyboard(uid),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.callback_query(F.data == "tower_noop")
async def tower_noop(cb: types.CallbackQuery) -> None:
    await cb.answer()


@dp.callback_query(F.data == "tower_locked")
async def tower_locked(cb: types.CallbackQuery) -> None:
    await cb.answer("🔒 Сперва пройди предыдущие башни — ты ещё не дошёл!", show_alert=True)


@dp.callback_query(F.data.startswith("tower_done_"))
async def tower_done(cb: types.CallbackQuery) -> None:
    await cb.answer("✅ Этот этаж уже пройден — иди дальше!", show_alert=True)


@dp.callback_query(F.data.startswith("tower_pick_"))
async def tower_pick_cell(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    sess = tower_sessions.get(uid)
    if not sess:
        await cb.answer("Нет активной игры.", show_alert=True)
        return

    parts     = cb.data.split("_")   # tower_pick_F_C
    floor_idx = int(parts[2])
    col       = int(parts[3])

    # Проверка что нажали именно текущий этаж
    if floor_idx != sess["current_floor"]:
        await cb.answer("⚠️ Это не твой текущий этаж!", show_alert=True)
        return

    cell   = sess["floors"][floor_idx][col]
    mults  = sess["mults"]

    # Отмечаем открытую клетку
    sess["revealed"].add((floor_idx, col))

    if cell == "💣":
        # Взрыв — показываем весь этаж (все мины)
        for c2 in range(5):
            sess["revealed"].add((floor_idx, c2))

        tower_sessions.pop(uid, None)
        await state.set_state(TowerGame.choosing_bet)

        # Строим клавиатуру вручную — показываем раскрытый этаж + остальные закрыты
        rows = []
        for f in range(5):
            row = []
            for c in range(5):
                if f == floor_idx:
                    # Показываем всё что было на этом этаже
                    row.append(InlineKeyboardButton(
                        text=sess["floors"][f][c],
                        callback_data="tower_noop"
                    ))
                elif f < floor_idx:
                    row.append(InlineKeyboardButton(text="✅", callback_data="tower_noop"))
                else:
                    row.append(InlineKeyboardButton(text="🔒", callback_data="tower_noop"))
            rows.append(row)
        rows.append([
            InlineKeyboardButton(text="🗼  Играть ещё", callback_data="play_tower"),
            InlineKeyboardButton(text="◀️  Игры",       callback_data="games_menu"),
        ])

        await cb.message.edit_text(
            f"💥 БУМ! Мина на этаже {floor_idx + 1}!\n"
            f"Ставка {sess['bet']} ⭐ сгорела.\n"
            f"⭐  Баланс: {balances[uid]} ⭐\n\n"
            f"<i>Выше не поднялся — попробуй снова.</i>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
        await log_bet(uid, usernames.get(uid, "—"), f"🗼 Башня ({sess['mines']} мин)", sess["bet"], f"Проигрыш (Башня {floor_idx + 1})")
        record_bet(uid, sess["bet"], 0)
        await cb.answer("💥 Мина!", show_alert=True)
        return

    # Безопасная клетка — показываем все клетки ЭТОГО этажа (раскрываем)
    for c2 in range(5):
        sess["revealed"].add((floor_idx, c2))

    # Переходим на следующий этаж (увеличиваем floor_idx = идём ниже)
    sess["current_floor"] += 1
    next_floor = sess["current_floor"]

    if next_floor >= 5:
        # Прошли все 5 башен — финальный кэф башни 5 (индекс 4)
        mult = mults[4]
        win  = round(sess["bet"] * mult, 2)
        _bet_log = sess["bet"]; _mines_log = sess["mines"]
        balances[uid] += win
        tower_sessions.pop(uid, None)
        await state.set_state(TowerGame.choosing_bet)

        rows = []
        for f in range(5):
            row = []
            for c in range(5):
                row.append(InlineKeyboardButton(
                    text=sess["floors"][f][c],
                    callback_data="tower_noop"
                ))
            rows.append(row)
        rows.append([
            InlineKeyboardButton(text="🗼  Играть ещё", callback_data="play_tower"),
            InlineKeyboardButton(text="◀️  Игры",       callback_data="games_menu"),
        ])

        await cb.message.edit_text(
            f"🏆 Башня пройдена!\n"
            f"Множитель: x{mult}\n"
            f"Выигрыш: +{win} ⭐\n"
            f"⭐  Баланс: {balances[uid]} ⭐",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
        await log_bet(uid, usernames.get(uid, "—"), f"🗼 Башня ({_mines_log} мин)", _bet_log, f"Победа x{mult}", win)
        record_bet(uid, _bet_log, win)
        await cb.answer("🏆 Победа!")
        return

    # Этаж пройден, продолжаем
    await cb.message.edit_text(
        f"🗼 Башня  ·  {sess['mines']} 💣/этаж\n"
        f"<i>{'  ·  '.join(f'Э{i+1}: x{mults[i]}' for i in range(5))}</i>\n\n"
        + tower_status_text(uid),
        reply_markup=draw_tower_keyboard(uid),
        parse_mode="HTML",
    )
    await cb.answer(f"✅ Этаж {floor_idx + 1} пройден!")


@dp.callback_query(F.data == "tower_cashout")
async def tower_cashout(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid  = cb.from_user.id
    sess = tower_sessions.get(uid)
    if not sess:
        await cb.answer("Нет активной игры.", show_alert=True)
        return

    floor_idx = sess["current_floor"]
    if floor_idx == 0:
        await cb.answer("Сначала пройди хотя бы одну башню!", show_alert=True)
        return

    mults = sess["mults"]
    # Прошли floor_idx башен: последняя пройденная = floor_idx-1
    mult = mults[floor_idx - 1]
    win  = round(sess["bet"] * mult, 2)
    _bet_log = sess["bet"]; _mines_log = sess["mines"]
    balances[uid] += win
    tower_sessions.pop(uid, None)
    await state.set_state(TowerGame.choosing_bet)

    await cb.message.edit_text(
        f"💰 Выигрыш забран!\n"
        f"Пройдено этажей: {floor_idx} из 5\n"
        f"Множитель: x{mult}\n"
        f"Выигрыш: +{win} ⭐\n"
        f"⭐  Баланс: {balances[uid]} ⭐",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🗼  Играть ещё", callback_data="play_tower")],
            [InlineKeyboardButton(text="◀️  Игры",       callback_data="games_menu")],
        ]),
        parse_mode="HTML",
    )
    await log_bet(uid, usernames.get(uid, "—"), f"🗼 Башня ({_mines_log} мин)", _bet_log, f"Кэшаут x{mult}", win)
    record_bet(uid, _bet_log, win)
    await cb.answer(f"💰 +{win} ⭐")


# ================================================
#              ВЫВОД ЗВЁЗД (заявки)
# ================================================

@dp.callback_query(F.data == "withdraw")
async def on_withdraw(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    bal = balances[uid]

    if bal < 75:
        await cb.answer(f"Минимум для вывода — 75 ⭐. Твой баланс: {bal} ⭐", show_alert=True)
        return

    await state.set_state(WithdrawStates.waiting_amount)
    await cb.message.edit_text(
        f"💸 Вывод звёзд\n"
        f"⭐  Баланс: {bal} ⭐\n"
        f"📌  Минимум вывода: 75 ⭐\n\n"
        "Введи сумму для вывода:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️  Назад", callback_data="back_main")]
        ]),
    )
    await cb.answer()


@dp.message(WithdrawStates.waiting_amount)
async def withdraw_amount_input(message: types.Message, state: FSMContext) -> None:
    global withdraw_counter
    uid = message.from_user.id
    ensure_user(uid)

    try:
        amount = int(message.text.strip())
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введи целое положительное число.")
        return

    if amount < 75:
        await message.answer("❌ Минимальная сумма вывода — 75 ⭐.", parse_mode="HTML")
        return

    if balances[uid] < amount:
        await message.answer(
            f"❌ Недостаточно средств.\nБаланс: {balances[uid]} ⭐",
            parse_mode="HTML",
        )
        return

    withdraw_counter += 1
    req_id = withdraw_counter
    uname  = usernames.get(uid, "—")

    # Списываем сразу чтобы не кидали дохуя заявок
    balances[uid] -= amount
    withdraw_requests[req_id] = {"uid": uid, "amount": amount, "username": uname}
    await state.clear()

    # Уведомляем пользователя
    await message.answer(
        f"✅ Заявка на вывод #{req_id} создана\n"
        f"Сумма: {amount} ⭐\n"
        f"Статус: ⏳ ожидает обработки\n\n"
        f"Средства списаны. При отказе — вернём автоматически.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️  Главное меню", callback_data="back_main")]
        ]),
    )

    # Уведомляем админа
    try:
        await bot.send_message(
            ADMIN_ID,
            f"📤 Новая заявка на вывод #{req_id}\n\n"
            f"Пользователь: <code>{uid}</code> @{uname}\n"
            f"Сумма: {amount} ⭐\n\n"
            f"Для подтверждения: /withdraw_ok {req_id}\n"
            f"Для отказа: /withdraw_deny {req_id}",
            parse_mode="HTML",
        )
    except Exception:
        pass

    # Лог в чат
    await log_withdraw_request(req_id, uid, uname, amount)


@dp.message(Command("withdraw_ok"))
async def admin_withdraw_ok(message: types.Message) -> None:
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /withdraw_ok <request_id>")
        return

    req_id = int(parts[1])
    req = withdraw_requests.get(req_id)
    if not req:
        await message.answer(f"❌ Заявка #{req_id} не найдена или уже обработана.")
        return

    uid    = req["uid"]
    amount = req["amount"]
    del withdraw_requests[req_id]

    # Баланс уже списан при создании заявки — просто подтверждаем
    await message.answer(
        f"✅ Заявка #{req_id} подтверждена.\n"
        f"Выведено {amount} ⭐ у пользователя {uid}.\n"
        f"Текущий баланс: {balances.get(uid, 0)} ⭐"
    )
    try:
        await bot.send_message(
            uid,
            f"✅ Заявка #{req_id} одобрена!\n"
            f"Выведено: {amount} ⭐\n"
            f"⭐  Баланс: {balances.get(uid, 0)} ⭐",
            parse_mode="HTML",
        )
    except Exception:
        pass


@dp.message(Command("withdraw_deny"))
async def admin_withdraw_deny(message: types.Message) -> None:
    if message.from_user.id != ADMIN_ID:
        return
    parts = message.text.split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /withdraw_deny <request_id>")
        return

    req_id = int(parts[1])
    req = withdraw_requests.get(req_id)
    if not req:
        await message.answer(f"❌ Заявка #{req_id} не найдена или уже обработана.")
        return

    uid    = req["uid"]
    amount = req["amount"]
    del withdraw_requests[req_id]

    # Возвращаем баланс
    ensure_user(uid)
    balances[uid] += amount

    await message.answer(f"❌ Заявка #{req_id} отклонена. {amount} ⭐ возвращено пользователю {uid}.")
    try:
        await bot.send_message(
            uid,
            f"❌ Заявка #{req_id} отклонена\n"
            f"{amount} ⭐ возвращены на баланс.\n"
            f"⭐  Баланс: {balances[uid]} ⭐",
            parse_mode="HTML",
        )
    except Exception:
        pass


@dp.message(Command("withdraw_list"))
async def admin_withdraw_list(message: types.Message) -> None:
    if message.from_user.id != ADMIN_ID:
        return
    if not withdraw_requests:
        await message.answer("📭 Активных заявок нет.")
        return
    lines = []
    for req_id, req in withdraw_requests.items():
        lines.append(
            f"#{req_id} | <code>{req['uid']}</code> @{req['username']} | {req['amount']} ⭐"
        )
    await message.answer(
        "📋 Активные заявки на вывод:\n\n" + "\n".join(lines),
        parse_mode="HTML",
    )


# ================================================
#                   ПОПОЛНЕНИЕ
# ================================================

@dp.callback_query(F.data == "topup")
async def ask_amount(cb: types.CallbackQuery, state: FSMContext) -> None:
    await cb.message.answer(
        f"💳 Пополнение баланса\n"
        f"Минимальная сумма: 5 ⭐\n\n"
        "Введи количество звёзд для пополнения:"
    )
    await state.set_state(TopUp.waiting_amount)
    await cb.answer()


@dp.message(TopUp.waiting_amount)
async def process_amount(message: types.Message, state: FSMContext) -> None:
    try:
        amount = int(message.text)
        if amount < 5:
            await message.answer("❌ Минимум 5 ⭐.")
            return
    except ValueError:
        await message.answer("❌ Введите число.")
        return

    await state.clear()
    prices = [LabeledPrice(label=f"{amount} Stars", amount=amount)]
    await bot.send_invoice(
        chat_id=message.chat.id,
        title="Пополнение баланса",
        description=f"Пополнение на {amount} ⭐",
        payload=f"topup_{amount}",
        provider_token=PROVIDER_TOKEN,
        currency="XTR",
        prices=prices,
    )


@dp.pre_checkout_query()
async def pre_checkout(pre_checkout_q: types.PreCheckoutQuery) -> None:
    await bot.answer_pre_checkout_query(pre_checkout_q.id, ok=True)


@dp.message(F.successful_payment)
async def successful_payment(message: types.Message) -> None:
    payload = message.successful_payment.invoice_payload
    if payload.startswith("topup_"):
        amount = int(payload.split("_")[1])
        ensure_user(message.from_user.id)
        balances[message.from_user.id] += amount
        uname = usernames.get(message.from_user.id, message.from_user.username or message.from_user.first_name)
        await log_topup(message.from_user.id, uname, amount, balances[message.from_user.id])
        await message.answer(
            f"✅ Баланс пополнен!\n"
            f"Зачислено: +{amount} ⭐\n"
            f"⭐  Баланс: {balances[message.from_user.id]} ⭐",
            parse_mode="HTML",
            reply_markup=main_menu(),
        )





# ================================================
#               АДМИН-ПАНЕЛЬ  /work
# ================================================

def admin_only(func):
    """Декоратор: пропускает только ADMIN_ID."""
    import functools
    @functools.wraps(func)
    async def wrapper(obj, **kwargs):
        uid = obj.from_user.id
        if uid != ADMIN_ID:
            if isinstance(obj, types.Message):
                await obj.answer("⛔ Нет доступа.")
            else:
                await obj.answer("⛔ Нет доступа.", show_alert=True)
            return
        return await func(obj, **kwargs)
    return wrapper


# ── /work — открыть панель ──────────────────────

@dp.message(Command("work"))
@admin_only
async def cmd_work(message: types.Message, state: FSMContext) -> None:
    await state.clear()
    total_users = len(balances)
    total_stars = sum(balances.values())
    text = (
        "🛠 Панель администратора\n"
        f"👥  Пользователей: {total_users}\n"
        f"⭐  Звёзд в обороте: {total_stars}\n\n"
        "Выбери действие:"
    )
    await message.answer(text, reply_markup=admin_menu(), parse_mode="HTML")


# ── Назад в админку (из любого подраздела) ─────

@dp.callback_query(F.data == "adm_back")
@admin_only
async def adm_back(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    total_users = len(balances)
    total_stars = sum(balances.values())
    text = (
        "🛠 Панель администратора\n"
        f"👥  Пользователей: {total_users}\n"
        f"⭐  Звёзд в обороте: {total_stars}\n\n"
        "Выбери действие:"
    )
    await cb.message.edit_text(text, reply_markup=admin_menu(), parse_mode="HTML")
    await cb.answer()


# ── Начисление ──────────────────────────────────

@dp.callback_query(F.data == "adm_credit")
@admin_only
async def adm_credit_start(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.credit_input)
    await cb.message.edit_text(
        "➕ Начислить баланс\n\n"
        "Введи: <code>@username сумма</code>  или  <code>user_id сумма</code>\n\n"
        "Пример: <code>@ivanov 100</code>  или  <code>123456789 50</code>",
        reply_markup=admin_back(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.message(AdminStates.credit_input)
@admin_only
async def adm_credit_process(message: types.Message, state: FSMContext) -> None:
    parts = message.text.strip().split()
    if len(parts) != 2:
        await message.answer("❌ Формат: <code>@username сумма</code>", parse_mode="HTML", reply_markup=admin_back())
        return

    target_str, amount_str = parts
    uid = resolve_user(target_str)
    if uid is None:
        await message.answer("❌ Пользователь не найден.", reply_markup=admin_back())
        return

    try:
        amount = int(amount_str)
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Сумма должна быть положительным числом.", reply_markup=admin_back())
        return

    ensure_user(uid)
    balances[uid] += amount
    await state.clear()

    # Уведомить пользователя
    try:
        await bot.send_message(uid, f"🎁 Вам начислено {amount} ⭐!\nВаш баланс: {balances[uid]} ⭐", parse_mode="HTML")
    except Exception:
        pass

    await message.answer(
        f"✅ Начислено {amount} ⭐ пользователю <code>{uid}</code>\n"
        f"Новый баланс: {balances[uid]} ⭐",
        reply_markup=admin_menu(),
        parse_mode="HTML",
    )


# ── Снятие ──────────────────────────────────────

@dp.callback_query(F.data == "adm_deduct")
@admin_only
async def adm_deduct_start(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.deduct_input)
    await cb.message.edit_text(
        "➖ Снять баланс\n\n"
        "Введи: <code>@username сумма</code>  или  <code>user_id сумма</code>\n\n"
        "Пример: <code>@ivanov 100</code>  или  <code>123456789 50</code>",
        reply_markup=admin_back(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.message(AdminStates.deduct_input)
@admin_only
async def adm_deduct_process(message: types.Message, state: FSMContext) -> None:
    parts = message.text.strip().split()
    if len(parts) != 2:
        await message.answer("❌ Формат: <code>@username сумма</code>", parse_mode="HTML", reply_markup=admin_back())
        return

    target_str, amount_str = parts
    uid = resolve_user(target_str)
    if uid is None:
        await message.answer("❌ Пользователь не найден.", reply_markup=admin_back())
        return

    try:
        amount = int(amount_str)
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Сумма должна быть положительным числом.", reply_markup=admin_back())
        return

    ensure_user(uid)
    before = balances[uid]
    balances[uid] = max(0, balances[uid] - amount)
    actually_deducted = before - balances[uid]
    await state.clear()

    # Уведомить пользователя
    try:
        await bot.send_message(uid, f"⚠️ С вашего баланса списано {actually_deducted} ⭐\nВаш баланс: {balances[uid]} ⭐", parse_mode="HTML")
    except Exception:
        pass

    await message.answer(
        f"✅ Снято {actually_deducted} ⭐ у пользователя <code>{uid}</code>\n"
        f"Новый баланс: {balances[uid]} ⭐",
        reply_markup=admin_menu(),
        parse_mode="HTML",
    )


# ── Рассылка ────────────────────────────────────

@dp.callback_query(F.data == "adm_broadcast")
@admin_only
async def adm_broadcast_start(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.broadcast_input)
    await cb.message.edit_text(
        "📢 Рассылка всем пользователям\n\n"
        "Отправь ОДНО сообщение — текст, фото, видео, GIF, стикер и т.д.\n"
        "Можно фото + подпись. Сообщение уйдёт всем зарегистрированным пользователям.",
        reply_markup=broadcast_cancel(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.message(AdminStates.broadcast_input)
@admin_only
async def adm_broadcast_send(message: types.Message, state: FSMContext) -> None:
    await state.clear()

    all_users = list(balances.keys())
    total   = len(all_users)
    success = 0
    failed  = 0

    status_msg = await message.answer(f"⏳ Рассылка запущена: 0 / {total}...")

    for i, uid in enumerate(all_users, 1):
        try:
            await _forward_any(message, uid)
            success += 1
        except Exception:
            failed += 1

        # Обновляем счётчик каждые 10 отправок
        if i % 10 == 0 or i == total:
            try:
                await status_msg.edit_text(f"⏳ Рассылка: {i} / {total}...")
            except Exception:
                pass

        await asyncio.sleep(0.05)  # антифлуд

    await status_msg.edit_text(
        f"✅ Рассылка завершена!\n"
        f"Доставлено: {success}\n"
        f"Ошибок: {failed}",
        parse_mode="HTML",
    )
    await message.answer("Возврат в панель:", reply_markup=admin_menu())


async def _forward_any(source: types.Message, chat_id: int) -> None:
    """Копирует любое сообщение нужному пользователю."""
    caption = source.caption or source.text or None

    if source.photo:
        await bot.send_photo(chat_id, source.photo[-1].file_id, caption=caption, parse_mode="HTML")
    elif source.video:
        await bot.send_video(chat_id, source.video.file_id, caption=caption, parse_mode="HTML")
    elif source.animation:
        await bot.send_animation(chat_id, source.animation.file_id, caption=caption, parse_mode="HTML")
    elif source.document:
        await bot.send_document(chat_id, source.document.file_id, caption=caption, parse_mode="HTML")
    elif source.sticker:
        await bot.send_sticker(chat_id, source.sticker.file_id)
    elif source.voice:
        await bot.send_voice(chat_id, source.voice.file_id, caption=caption, parse_mode="HTML")
    elif source.video_note:
        await bot.send_video_note(chat_id, source.video_note.file_id)
    elif source.audio:
        await bot.send_audio(chat_id, source.audio.file_id, caption=caption, parse_mode="HTML")
    elif source.text:
        await bot.send_message(chat_id, source.text, parse_mode="HTML")
    else:
        # Фолбэк — пересылаем как есть
        await source.forward(chat_id)


# ── Список пользователей ────────────────────────

def users_pagination_kb(current_page: int, total_pages: int) -> InlineKeyboardMarkup:
    """Клавиатура для листания списка юзеров."""
    buttons = []
    if total_pages > 1:
        row = []
        if current_page > 0:
            row.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm_users_page_{current_page - 1}"))
        if current_page < total_pages - 1:
            row.append(InlineKeyboardButton(text="Далее ➡️", callback_data=f"adm_users_page_{current_page + 1}"))
        buttons.append(row)
    buttons.append([InlineKeyboardButton(text="🔙 Назад в панель", callback_data="adm_back")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@dp.callback_query(F.data == "adm_users")
@admin_only
async def adm_users(cb: types.CallbackQuery, state: FSMContext) -> None:
    if not balances:
        await cb.answer("Пользователей пока нет.", show_alert=True)
        return

    lines = []
    for uid, bal in sorted(balances.items(), key=lambda x: x[1], reverse=True):
        uname = usernames.get(uid, "—")
        lines.append(f"• <code>{uid}</code> @{uname} | 💰{bal}⭐")

    page_size = 20
    pages = [lines[i:i+page_size] for i in range(0, len(lines), page_size)]
    text = f"👥 Пользователи ({len(balances)})  — страница 1/{len(pages)}\n\n" + "\n".join(pages[0])

    await cb.message.edit_text(text, reply_markup=users_pagination_kb(0, len(pages)), parse_mode="HTML")
    await cb.answer()


@dp.callback_query(F.data.startswith("adm_users_page_"))
@admin_only
async def adm_users_page(cb: types.CallbackQuery) -> None:
    if not balances:
        await cb.answer("Пользователей пока нет.", show_alert=True)
        return

    page_num = int(cb.data.split("_")[3])
    
    lines = []
    for uid, bal in sorted(balances.items(), key=lambda x: x[1], reverse=True):
        uname = usernames.get(uid, "—")
        lines.append(f"• <code>{uid}</code> @{uname} | 💰{bal}⭐")

    page_size = 20
    pages = [lines[i:i+page_size] for i in range(0, len(lines), page_size)]
    
    if page_num < 0 or page_num >= len(pages):
        await cb.answer("Страница не существует.", show_alert=True)
        return
    
    text = f"👥 Пользователи ({len(balances)})  — страница {page_num + 1}/{len(pages)}\n\n" + "\n".join(pages[page_num])

    await cb.message.edit_text(text, reply_markup=users_pagination_kb(page_num, len(pages)), parse_mode="HTML")
    await cb.answer()


@dp.callback_query(F.data == "adm_withdraws")
@admin_only
async def adm_withdraws(cb: types.CallbackQuery, state: FSMContext) -> None:
    if not withdraw_requests:
        await cb.answer("📭 Активных заявок нет.", show_alert=True)
        return

    lines = []
    for req_id, req in withdraw_requests.items():
        lines.append(
            f"#{req_id} | <code>{req['uid']}</code> @{req['username']} | {req['amount']} ⭐\n"
            f"   /withdraw_ok {req_id}   /withdraw_deny {req_id}"
        )
    text = f"📤 Заявки на вывод ({len(withdraw_requests)})\n\n" + "\n\n".join(lines)

    await cb.message.edit_text(text, reply_markup=admin_back(), parse_mode="HTML")
    await cb.answer()


# ================================================
#              ПРОМОКОДЫ  (пользователи)
# ================================================

class PromoStates(StatesGroup):
    waiting_code = State()


@dp.callback_query(F.data == "promo_enter")
async def promo_enter(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.set_state(PromoStates.waiting_code)
    await cb.message.edit_text(
        "🎁 Промокод\n"
        "Введи промокод — получи бонусные звёзды на баланс.",
        reply_markup=promo_back(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.message(PromoStates.waiting_code)
async def promo_process(message: types.Message, state: FSMContext) -> None:
    uid  = message.from_user.id
    code = message.text.strip().upper()

    if code not in promocodes:
        await message.answer(
            "❌ Промокод не найден или уже недействителен.",
            reply_markup=promo_back(),
        )
        return

    if (uid, code) in promo_used:
        await message.answer(
            "⚠️ Ты уже активировал этот промокод.",
            reply_markup=promo_back(),
        )
        return

    promo = promocodes[code]
    if promo["activations"] <= 0:
        # Активации кончились — удаляем промокод
        del promocodes[code]
        await message.answer(
            "❌ Промокод не найден или уже недействителен.",
            reply_markup=promo_back(),
        )
        return

    # Активируем
    ensure_user(uid)
    usernames[uid] = message.from_user.username or message.from_user.first_name
    balances[uid]     += promo["stars"]
    promo["activations"] -= 1
    promo_used.add((uid, code))
    promo["used_by"].add(uid)

    # Если активации закончились — удаляем промокод из списка
    if promo["activations"] <= 0:
        del promocodes[code]
    await state.clear()

    await message.answer(
        f"🎁 Промокод активирован!\n"
        f"Код: {code}\n"
        f"Зачислено: +{promo['stars']} ⭐\n"
        f"⭐  Баланс: {balances[uid]} ⭐",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️  Главное меню", callback_data="back_main")]
        ]),
        parse_mode="HTML",
    )


# ── Создание промокода (админ) ──────────────────

@dp.callback_query(F.data == "adm_promo")
@admin_only
async def adm_promo_start(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.promo_input)
    # Показываем текущие активные промокоды
    if promocodes:
        lines = [
            f"• {c} — активаций: {d['activations']}, награда: {d['stars']} ⭐"
            for c, d in promocodes.items()
        ]
        existing = "Текущие промокоды:\n" + "\n".join(lines) + "\n\n"
    else:
        existing = ""

    await cb.message.edit_text(
        f"🎟 Создать промокод\n\n"
        f"{existing}"
        "Введи в формате:\n"
        "<code>КОД кол-во_активаций сумма_звёзд</code>\n\n"
        "Пример: <code>SUNDAY 55 2</code>\n"
        "(промокод SUNDAY, 55 активаций, 2 ⭐ за активацию)",
        reply_markup=admin_back(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.message(AdminStates.promo_input)
@admin_only
async def adm_promo_process(message: types.Message, state: FSMContext) -> None:
    parts = message.text.strip().split()
    if len(parts) != 3:
        await message.answer(
            "❌ Неверный формат. Используй: <code>КОД кол-во сумма</code>\n"
            "Пример: <code>SUNDAY 55 2</code>",
            reply_markup=admin_back(),
            parse_mode="HTML",
        )
        return

    code_str, acts_str, stars_str = parts
    code = code_str.upper()

    try:
        activations = int(acts_str)
        stars       = int(stars_str)
        if activations <= 0 or stars <= 0:
            raise ValueError
    except ValueError:
        await message.answer(
            "❌ Кол-во активаций и сумма звёзд должны быть положительными числами.",
            reply_markup=admin_back(),
        )
        return

    promocodes[code] = {"activations": activations, "stars": stars, "used_by": set()}
    await state.clear()

    await message.answer(
        f"✅ Промокод создан!\n\n"
        f"Код: {code}\n"
        f"Активаций: {activations}\n"
        f"Награда: {stars} ⭐",
        reply_markup=admin_menu(),
        parse_mode="HTML",
    )


# ── Просмотр промокодов (админ) ─────────────────

@dp.callback_query(F.data == "adm_promo_list")
@admin_only
async def adm_promo_list(cb: types.CallbackQuery, state: FSMContext) -> None:
    if not promocodes:
        await cb.answer("Промокодов пока нет.", show_alert=True)
        return

    lines = []
    for code, data in promocodes.items():
        status = "✅ Активен" if data["activations"] > 0 else "❌ Исчерпан"
        used_count = len(data["used_by"])
        lines.append(
            f"🎟 {code}  [{status}]\n"
            f"   Осталось активаций: {data['activations']}\n"
            f"   Награда: {data['stars']} ⭐\n"
            f"   Активировали: {used_count} чел."
        )
        if data["used_by"]:
            user_lines = []
            for uid in data["used_by"]:
                uname = usernames.get(uid, "—")
                user_lines.append(f"      • <code>{uid}</code> @{uname}")
            lines.append("\n".join(user_lines))

    text = f"📋 Все промокоды ({len(promocodes)})\n\n" + "\n".join(lines)

    # Telegram limit: 4096 chars
    if len(text) > 4000:
        text = text[:4000] + "\n\n<i>...обрезано, слишком много данных</i>"

    await cb.message.edit_text(text, reply_markup=admin_back(), parse_mode="HTML")
    await cb.answer()


# ── Старая команда /give (оставлена для совместимости) ──

@dp.message(Command("give"))
async def admin_give_cmd(message: types.Message) -> None:
    if message.from_user.id != ADMIN_ID:
        return

    parts = message.text.split()
    if len(parts) != 3:
        await message.answer("Формат: /give <user_id> <amount>")
        return

    try:
        uid    = int(parts[1])
        amount = int(parts[2])
    except ValueError:
        await message.answer("Неверные параметры.")
        return

    ensure_user(uid)
    balances[uid] += amount
    await message.answer(f"✅ Начислено {amount} ⭐ пользователю {uid}")


# ================================================
#          КНОПКИ ЛОГ-ЧАТА (Отклонить | Сделано)
# ================================================

@dp.callback_query(F.data.startswith("log_ok_"))
async def log_withdraw_ok(cb: types.CallbackQuery) -> None:
    """Нажали ✅ Сделано в лог-чате."""
    req_id = int(cb.data.split("_")[2])
    req = withdraw_requests.get(req_id)

    if not req:
        await cb.answer("Заявка уже обработана или не найдена.", show_alert=True)
        # Убираем кнопки
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return

    uid    = req["uid"]
    amount = req["amount"]
    del withdraw_requests[req_id]

    # Уведомляем пользователя
    try:
        await bot.send_message(
            uid,
            f"✅ Заявка на вывод #{req_id} одобрена!\n\n"
            f"Выведено: {amount} ⭐\n"
            f"Баланс: {balances.get(uid, 0)} ⭐",
            parse_mode="HTML",
        )
    except Exception:
        pass

    # Редактируем сообщение в лог-чате
    try:
        await cb.message.edit_text(
            cb.message.text + f"\n\n✅ Выполнено — @{cb.from_user.username or cb.from_user.first_name}",
            reply_markup=None,
            parse_mode="HTML",
        )
    except Exception:
        pass
    await cb.answer("✅ Заявка подтверждена!")


@dp.callback_query(F.data.startswith("log_deny_"))
async def log_withdraw_deny(cb: types.CallbackQuery) -> None:
    """Нажали ❌ Отклонить в лог-чате."""
    req_id = int(cb.data.split("_")[2])
    req = withdraw_requests.get(req_id)

    if not req:
        await cb.answer("Заявка уже обработана или не найдена.", show_alert=True)
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return

    uid    = req["uid"]
    amount = req["amount"]
    del withdraw_requests[req_id]

    # Возвращаем баланс
    ensure_user(uid)
    balances[uid] += amount

    # Уведомляем пользователя
    try:
        await bot.send_message(
            uid,
            f"❌ Заявка на вывод #{req_id} отклонена.\n\n"
            f"{amount} ⭐ возвращены на баланс.\n"
            f"Баланс: {balances[uid]} ⭐",
            parse_mode="HTML",
        )
    except Exception:
        pass

    # Редактируем сообщение в лог-чате
    try:
        await cb.message.edit_text(
            cb.message.text + f"\n\n❌ Отклонено — @{cb.from_user.username or cb.from_user.first_name}",
            reply_markup=None,
            parse_mode="HTML",
        )
    except Exception:
        pass
    await cb.answer("❌ Заявка отклонена, баланс возвращён.")


# ── Кнопки лог-чата для вывода с рефералов ──────

@dp.callback_query(F.data.startswith("log_ref_ok_"))
async def log_ref_withdraw_ok(cb: types.CallbackQuery) -> None:
    """Нажали ✅ Сделано для реф-вывода в лог-чате."""
    req_id = int(cb.data.split("_")[3])
    req = ref_withdraw_requests.get(req_id)

    if not req:
        await cb.answer("Заявка уже обработана или не найдена.", show_alert=True)
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return

    uid    = req["uid"]
    amount = req["amount"]
    del ref_withdraw_requests[req_id]

    # Уведомляем пользователя
    try:
        await bot.send_message(
            uid,
            f"✅ Заявка на вывод #{req_id} одобрена!\n\n"
            f"Выведено: {amount} ⭐ (реферальный заработок)\n"
            f"Реф-баланс: {ref_earned.get(uid, 0):.5f} ⭐",
            parse_mode="HTML",
        )
    except Exception:
        pass

    # Редактируем сообщение в лог-чате
    try:
        await cb.message.edit_text(
            cb.message.text + f"\n\n✅ Выполнено — @{cb.from_user.username or cb.from_user.first_name}",
            reply_markup=None,
            parse_mode="HTML",
        )
    except Exception:
        pass
    await cb.answer("✅ Реф-заявка подтверждена!")


@dp.callback_query(F.data.startswith("log_ref_deny_"))
async def log_ref_withdraw_deny(cb: types.CallbackQuery) -> None:
    """Нажали ❌ Отклонить для реф-вывода в лог-чате."""
    req_id = int(cb.data.split("_")[3])
    req = ref_withdraw_requests.get(req_id)

    if not req:
        await cb.answer("Заявка уже обработана или не найдена.", show_alert=True)
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return

    uid    = req["uid"]
    amount = req["amount"]
    del ref_withdraw_requests[req_id]

    # Возвращаем реф-баланс
    ref_earned[uid] = round(ref_earned.get(uid, 0.0) + amount, 5)

    # Уведомляем пользователя
    try:
        await bot.send_message(
            uid,
            f"❌ Заявка на вывод #{req_id} отклонена.\n\n"
            f"{amount} ⭐ возвращены на реферальный баланс.\n"
            f"Реф-баланс: {ref_earned.get(uid, 0):.5f} ⭐",
            parse_mode="HTML",
        )
    except Exception:
        pass

    # Редактируем сообщение в лог-чате
    try:
        await cb.message.edit_text(
            cb.message.text + f"\n\n❌ Отклонено — @{cb.from_user.username or cb.from_user.first_name}",
            reply_markup=None,
            parse_mode="HTML",
        )
    except Exception:
        pass
    await cb.answer("❌ Реф-заявка отклонена, баланс возвращён.")


# ================================================
#                     ЗАПУСК
# ================================================

# ================================================
#                  ИГРА КУБИКИ 🎲
# ================================================

# Игры и коэффициенты
DICE_GAMES = {
    'чет':     ([ 2, 4, 6], 1.8),
    'нечет':   ([ 1, 3, 5], 1.8),
    'больше':  ([ 4, 5, 6], 1.8),
    'меньше':  ([ 1, 2, 3], 1.8),
    'победа1': ([],         1.8),   # два кубика, 1й > 2й
    'победа2': ([],         1.8),   # два кубика, 2й > 1й
    'ничья':   ([],         3.0),   # два кубика, равны
}

DICE_BET_PRESETS = [5, 10, 20, 50, 100]
DICE_MIN_BET = 5


def dice_bet_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{b} ⭐", callback_data=f"dice_bet_{b}") for b in DICE_BET_PRESETS],
        [InlineKeyboardButton(text="✏️  Своя сумма", callback_data="dice_custom_bet")],
        [InlineKeyboardButton(text="◀️  Назад",      callback_data="games_menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def dice_game_keyboard(bet: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⚫  Чёт  ×1.8",       callback_data="dice_game_чет"),
            InlineKeyboardButton(text="⚪  Нечет  ×1.8",     callback_data="dice_game_нечет"),
        ],
        [
            InlineKeyboardButton(text="📈  Больше 3  ×1.8",  callback_data="dice_game_больше"),
            InlineKeyboardButton(text="📉  Меньше 4  ×1.8",  callback_data="dice_game_меньше"),
        ],
        [
            InlineKeyboardButton(text="🔵  Победа 1  ×1.8",  callback_data="dice_game_победа1"),
            InlineKeyboardButton(text="🔴  Победа 2  ×1.8",  callback_data="dice_game_победа2"),
        ],
        [
            InlineKeyboardButton(text="🟡  Ничья  ×3.0",     callback_data="dice_game_ничья"),
        ],
        [InlineKeyboardButton(text="◀️  Назад", callback_data="play_dice")],
    ])


@dp.callback_query(F.data == "play_dice")
async def on_play_dice(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    await state.set_state(DiceGame.choosing_bet)
    await cb.message.edit_text(
        "🎲 Кубики\n"
        "<blockquote>"
        "⚫/⚪  Чёт / Нечет  →  ×1.8\n"
        "📈/📉  Больше 3 / Меньше 4  →  ×1.8\n"
        "🔵/🔴  Победа 1 / Победа 2 (два кубика)  →  ×1.8\n"
        "🟡  Ничья (два кубика равны)  →  ×3.0"
        "</blockquote>\n\n"
        f"⭐  Баланс: {balances[uid]} ⭐  ·  Мин. ставка: {DICE_MIN_BET} ⭐\n\n"
        "Выбери ставку или введи свою:",
        reply_markup=dice_bet_keyboard(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.callback_query(F.data == "dice_custom_bet", DiceGame.choosing_bet)
async def dice_custom_bet(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.update_data(custom_input=True)
    await cb.message.edit_text(
        f"🎲 Кубики — своя ставка\n\n"
        f"💼 Баланс: {balances[cb.from_user.id]} ⭐\n\n"
        f"Введи сумму ставки (мин. {DICE_MIN_BET} ⭐):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад", callback_data="play_dice")]
        ]),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.message(DiceGame.choosing_bet)
async def dice_bet_text_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    try:
        bet = int(message.text.strip())
    except ValueError:
        await message.answer(f"❌ Введи целое число, минимум {DICE_MIN_BET} ⭐")
        return
    if bet < DICE_MIN_BET:
        await message.answer(f"❌ Минимальная ставка — {DICE_MIN_BET} ⭐", parse_mode="HTML")
        return
    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно ⭐! Баланс: {balances[uid]} ⭐", parse_mode="HTML")
        return
    await state.update_data(bet=bet)
    await state.set_state(DiceGame.choosing_game)
    await message.answer(
        f"🎲 Кубики  |  Ставка: {bet} ⭐\n\nВыбери тип игры:",
        reply_markup=dice_game_keyboard(bet),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("dice_bet_"), DiceGame.choosing_bet)
async def dice_bet_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    bet = int(cb.data.split("_")[2])
    if balances[uid] < bet:
        await cb.answer(f"Недостаточно ⭐! Баланс: {balances[uid]} ⭐", show_alert=True)
        return
    await state.update_data(bet=bet)
    await state.set_state(DiceGame.choosing_game)
    await cb.message.edit_text(
        f"🎲 Кубики  |  Ставка: {bet} ⭐\n\nВыбери тип игры:",
        reply_markup=dice_game_keyboard(bet),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.callback_query(F.data.startswith("dice_game_"), DiceGame.choosing_game)
async def dice_game_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    data = await state.get_data()
    bet = data.get("bet")
    if not bet:
        await cb.answer("Сессия истекла, начни заново.", show_alert=True)
        await state.clear()
        return
    if balances[uid] < bet:
        await cb.answer("Недостаточно ⭐!", show_alert=True)
        return

    game = cb.data.removeprefix("dice_game_")
    winning_values, coef = DICE_GAMES[game]

    balances[uid] -= bet
    await state.set_state(DiceGame.choosing_bet)
    await cb.answer()

    try:
        await cb.message.delete()
    except Exception:
        pass

    replay_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🔄  Ещё раз", callback_data="play_dice"),
        InlineKeyboardButton(text="◀️  Игры",    callback_data="games_menu"),
    ]])

    if game in ('победа1', 'победа2', 'ничья'):
        msg1 = await bot.send_dice(uid, emoji="🎲")
        await asyncio.sleep(1)
        msg2 = await bot.send_dice(uid, emoji="🎲")
        await asyncio.sleep(3)
        dice1 = msg1.dice.value
        dice2 = msg2.dice.value
        if dice1 > dice2:
            winner = 'победа1'
            outcome_line = f"Первый кубик победил [{dice1} : {dice2}]"
        elif dice1 < dice2:
            winner = 'победа2'
            outcome_line = f"Второй кубик победил [{dice1} : {dice2}]"
        else:
            winner = 'ничья'
            outcome_line = f"Ничья [{dice1} : {dice2}]"
        result = (winner == game)
    else:
        msg1 = await bot.send_dice(uid, emoji="🎲")
        await asyncio.sleep(3)
        dice1 = msg1.dice.value
        result = dice1 in winning_values
        if game == 'чет':
            outcome_line = f"Выпало {dice1} — {'чётное ✅' if result else 'нечётное ❌'}"
        elif game == 'нечет':
            outcome_line = f"Выпало {dice1} — {'нечётное ✅' if result else 'чётное ❌'}"
        elif game == 'больше':
            outcome_line = f"Выпало {dice1} — {'4, 5 или 6 ✅' if result else 'меньше 4 ❌'}"
        else:
            outcome_line = f"Выпало {dice1} — {'1, 2 или 3 ✅' if result else 'больше 3 ❌'}"

    if result:
        win = round(bet * coef, 2)
        balances[uid] += win
        record_bet(uid, bet, win)
        await log_bet(uid, usernames.get(uid, "—"), f"🎲 Кубики ({game})", bet, "Победа", win)
        text = (
            f"✅ Победа!\n"
            f"{outcome_line}\n\n"
            f"Ставка: {bet} ⭐  →  Выигрыш: +{win} ⭐\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )
    else:
        record_bet(uid, bet, 0)
        await log_bet(uid, usernames.get(uid, "—"), f"🎲 Кубики ({game})", bet, "Проигрыш")
        text = (
            f"❌ Проигрыш\n"
            f"{outcome_line}\n\n"
            f"Ставка {bet} ⭐ сгорела.\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )

    await bot.send_message(uid, text, reply_markup=replay_kb, parse_mode="HTML")




# ================================================
#               ИГРА ФУТБОЛ ⚽️
# ================================================

FOOTBALL_BET_PRESETS = [5, 10, 20, 50, 100]
FOOTBALL_MIN_BET = 5

def football_bet_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{b} ⭐", callback_data=f"fb_bet_{b}") for b in FOOTBALL_BET_PRESETS],
        [InlineKeyboardButton(text="✏️  Своя сумма", callback_data="fb_custom_bet")],
        [InlineKeyboardButton(text="◀️  Назад",      callback_data="games_menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)

def football_game_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="⚽  Гол  ×1.4",   callback_data="fb_game_гол"),
            InlineKeyboardButton(text="🚫  Мимо  ×1.8",  callback_data="fb_game_мимо"),
        ],
        [InlineKeyboardButton(text="◀️  Назад", callback_data="play_football")],
    ])

@dp.callback_query(F.data == "play_football")
async def on_play_football(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    await state.set_state(FootballGame.choosing_bet)
    await cb.message.edit_text(
        "⚽ Футбол\n"
        "<blockquote>"
        "⚽  Гол — мяч влетает в ворота  →  ×1.4\n"
        "🚫  Мимо — мяч летит мимо       →  ×1.8"
        "</blockquote>\n\n"
        f"⭐  Баланс: {balances[uid]} ⭐  ·  Мин. ставка: {FOOTBALL_MIN_BET} ⭐\n\n"
        "Выбери ставку или введи свою:",
        reply_markup=football_bet_keyboard(),
        parse_mode="HTML",
    )
    await cb.answer()

@dp.callback_query(F.data == "fb_custom_bet", FootballGame.choosing_bet)
async def fb_custom_bet(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.update_data(custom_input=True)
    await cb.message.edit_text(
        f"⚽️ Футбол — своя ставка\n\n"
        f"💼 Баланс: {balances[cb.from_user.id]} ⭐\n\n"
        f"Введи сумму ставки (мин. {FOOTBALL_MIN_BET} ⭐):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад", callback_data="play_football")]
        ]),
        parse_mode="HTML",
    )
    await cb.answer()

@dp.message(FootballGame.choosing_bet)
async def fb_bet_text_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    try:
        bet = int(message.text.strip())
    except ValueError:
        await message.answer(f"❌ Введи целое число, минимум {FOOTBALL_MIN_BET} ⭐")
        return
    if bet < FOOTBALL_MIN_BET:
        await message.answer(f"❌ Минимальная ставка — {FOOTBALL_MIN_BET} ⭐", parse_mode="HTML")
        return
    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно ⭐! Баланс: {balances[uid]} ⭐", parse_mode="HTML")
        return
    await state.update_data(bet=bet)
    await state.set_state(FootballGame.choosing_game)
    await message.answer(
        f"⚽️ Футбол  |  Ставка: {bet} ⭐\n\nВыбери исход:",
        reply_markup=football_game_keyboard(),
        parse_mode="HTML",
    )

@dp.callback_query(F.data.startswith("fb_bet_"), FootballGame.choosing_bet)
async def fb_bet_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    bet = int(cb.data.split("_")[2])
    if balances[uid] < bet:
        await cb.answer(f"Недостаточно ⭐! Баланс: {balances[uid]} ⭐", show_alert=True)
        return
    await state.update_data(bet=bet)
    await state.set_state(FootballGame.choosing_game)
    await cb.message.edit_text(
        f"⚽️ Футбол  |  Ставка: {bet} ⭐\n\nВыбери исход:",
        reply_markup=football_game_keyboard(),
        parse_mode="HTML",
    )
    await cb.answer()

@dp.callback_query(F.data.startswith("fb_game_"), FootballGame.choosing_game)
async def fb_game_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    data = await state.get_data()
    bet = data.get("bet")
    if not bet:
        await cb.answer("Сессия истекла, начни заново.", show_alert=True)
        await state.clear()
        return
    if balances[uid] < bet:
        await cb.answer("Недостаточно ⭐!", show_alert=True)
        return

    choice = cb.data.removeprefix("fb_game_")  # 'гол' или 'мимо'
    balances[uid] -= bet
    await state.set_state(FootballGame.choosing_bet)
    await cb.answer()

    try:
        await cb.message.delete()
    except Exception:
        pass

    replay_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🔄  Ещё раз", callback_data="play_football"),
        InlineKeyboardButton(text="◀️  Игры",    callback_data="games_menu"),
    ]])

    msg = await bot.send_dice(uid, emoji="⚽")
    await asyncio.sleep(4)
    val = msg.dice.value
    # ⚽ в Telegram: 1-2 = мимо (не гол), 3-5 = гол
    is_goal = val in (3, 4, 5)
    result = (choice == 'гол' and is_goal) or (choice == 'мимо' and not is_goal)
    coef = 1.4 if choice == 'гол' else 1.8

    if is_goal:
        outcome_line = f"Результат: {val} — ⚽ Гол!"
    else:
        outcome_line = f"Результат: {val} — 🚫 Мимо!"

    if result:
        win = round(bet * coef, 2)
        balances[uid] += win
        record_bet(uid, bet, win)
        await log_bet(uid, usernames.get(uid, "—"), f"⚽ Футбол ({choice})", bet, "Победа", win)
        text = (
            f"✅ Победа!\n"
            f"{outcome_line}\n\n"
            f"Ставка: {bet} ⭐  →  Выигрыш: +{win} ⭐\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )
    else:
        record_bet(uid, bet, 0)
        await log_bet(uid, usernames.get(uid, "—"), f"⚽ Футбол ({choice})", bet, "Проигрыш")
        text = (
            f"❌ Проигрыш\n"
            f"{outcome_line}\n\n"
            f"Ставка {bet} ⭐ сгорела.\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )

    await bot.send_message(uid, text, reply_markup=replay_kb, parse_mode="HTML")


# ================================================
#             ИГРА БАСКЕТБОЛ 🏀
# ================================================

BASKETBALL_BET_PRESETS = [5, 10, 20, 50, 100]
BASKETBALL_MIN_BET = 5

def basketball_bet_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{b} ⭐", callback_data=f"bk_bet_{b}") for b in BASKETBALL_BET_PRESETS],
        [InlineKeyboardButton(text="✏️  Своя сумма", callback_data="bk_custom_bet")],
        [InlineKeyboardButton(text="◀️  Назад",      callback_data="games_menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)

def basketball_game_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🏀  Гол  ×1.8",   callback_data="bk_game_гол"),
            InlineKeyboardButton(text="🚫  Мимо  ×1.4",  callback_data="bk_game_мимо"),
        ],
        [InlineKeyboardButton(text="◀️  Назад", callback_data="play_basketball")],
    ])

@dp.callback_query(F.data == "play_basketball")
async def on_play_basketball(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    await state.set_state(BasketballGame.choosing_bet)
    await cb.message.edit_text(
        "🏀 Баскетбол\n"
        "<blockquote>"
        "🏀  Гол — мяч попадает в кольцо  →  ×1.8\n"
        "🚫  Мимо — мяч летит мимо         →  ×1.4"
        "</blockquote>\n\n"
        f"⭐  Баланс: {balances[uid]} ⭐  ·  Мин. ставка: {BASKETBALL_MIN_BET} ⭐\n\n"
        "Выбери ставку или введи свою:",
        reply_markup=basketball_bet_keyboard(),
        parse_mode="HTML",
    )
    await cb.answer()

@dp.callback_query(F.data == "bk_custom_bet", BasketballGame.choosing_bet)
async def bk_custom_bet(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.update_data(custom_input=True)
    await cb.message.edit_text(
        f"🏀 Баскетбол — своя ставка\n\n"
        f"💼 Баланс: {balances[cb.from_user.id]} ⭐\n\n"
        f"Введи сумму ставки (мин. {BASKETBALL_MIN_BET} ⭐):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад", callback_data="play_basketball")]
        ]),
        parse_mode="HTML",
    )
    await cb.answer()

@dp.message(BasketballGame.choosing_bet)
async def bk_bet_text_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    try:
        bet = int(message.text.strip())
    except ValueError:
        await message.answer(f"❌ Введи целое число, минимум {BASKETBALL_MIN_BET} ⭐")
        return
    if bet < BASKETBALL_MIN_BET:
        await message.answer(f"❌ Минимальная ставка — {BASKETBALL_MIN_BET} ⭐", parse_mode="HTML")
        return
    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно ⭐! Баланс: {balances[uid]} ⭐", parse_mode="HTML")
        return
    await state.update_data(bet=bet)
    await state.set_state(BasketballGame.choosing_game)
    await message.answer(
        f"🏀 Баскетбол  |  Ставка: {bet} ⭐\n\nВыбери исход:",
        reply_markup=basketball_game_keyboard(),
        parse_mode="HTML",
    )

@dp.callback_query(F.data.startswith("bk_bet_"), BasketballGame.choosing_bet)
async def bk_bet_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    bet = int(cb.data.split("_")[2])
    if balances[uid] < bet:
        await cb.answer(f"Недостаточно ⭐! Баланс: {balances[uid]} ⭐", show_alert=True)
        return
    await state.update_data(bet=bet)
    await state.set_state(BasketballGame.choosing_game)
    await cb.message.edit_text(
        f"🏀 Баскетбол  |  Ставка: {bet} ⭐\n\nВыбери исход:",
        reply_markup=basketball_game_keyboard(),
        parse_mode="HTML",
    )
    await cb.answer()

@dp.callback_query(F.data.startswith("bk_game_"), BasketballGame.choosing_game)
async def bk_game_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    data = await state.get_data()
    bet = data.get("bet")
    if not bet:
        await cb.answer("Сессия истекла, начни заново.", show_alert=True)
        await state.clear()
        return
    if balances[uid] < bet:
        await cb.answer("Недостаточно ⭐!", show_alert=True)
        return

    choice = cb.data.removeprefix("bk_game_")  # 'гол' или 'мимо'
    balances[uid] -= bet
    await state.set_state(BasketballGame.choosing_bet)
    await cb.answer()

    try:
        await cb.message.delete()
    except Exception:
        pass

    replay_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🔄  Ещё раз", callback_data="play_basketball"),
        InlineKeyboardButton(text="◀️  Игры",    callback_data="games_menu"),
    ]])

    msg = await bot.send_dice(uid, emoji="🏀")
    await asyncio.sleep(4)
    val = msg.dice.value
    # 🏀 в Telegram: 1-3 = мимо, 4-5 = гол
    is_goal = val in (4, 5)
    result = (choice == 'гол' and is_goal) or (choice == 'мимо' and not is_goal)
    coef = 1.8 if choice == 'гол' else 1.4

    if is_goal:
        outcome_line = f"Результат: {val} — 🏀 Гол!"
    else:
        outcome_line = f"Результат: {val} — 🚫 Мимо!"

    if result:
        win = round(bet * coef, 2)
        balances[uid] += win
        record_bet(uid, bet, win)
        await log_bet(uid, usernames.get(uid, "—"), f"🏀 Баскетбол ({choice})", bet, "Победа", win)
        text = (
            f"✅ Победа!\n"
            f"{outcome_line}\n\n"
            f"Ставка: {bet} ⭐  →  Выигрыш: +{win} ⭐\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )
    else:
        record_bet(uid, bet, 0)
        await log_bet(uid, usernames.get(uid, "—"), f"🏀 Баскетбол ({choice})", bet, "Проигрыш")
        text = (
            f"❌ Проигрыш\n"
            f"{outcome_line}\n\n"
            f"Ставка {bet} ⭐ сгорела.\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )

    await bot.send_message(uid, text, reply_markup=replay_kb, parse_mode="HTML")


# ================================================
#               ИГРА СЕКТОР 📊
# ================================================

SECTOR_BET_PRESETS = [5, 10, 20, 50, 100]
SECTOR_MIN_BET = 5

def sector_bet_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{b} ⭐", callback_data=f"sec_bet_{b}") for b in SECTOR_BET_PRESETS],
        [InlineKeyboardButton(text="✏️  Своя сумма", callback_data="sec_custom_bet")],
        [InlineKeyboardButton(text="◀️  Назад",      callback_data="games_menu")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)

def sector_game_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="1️⃣  Сектор 1–2  ×2.70", callback_data="sec_game_1"),
        ],
        [
            InlineKeyboardButton(text="2️⃣  Сектор 3–4  ×2.70", callback_data="sec_game_2"),
        ],
        [
            InlineKeyboardButton(text="3️⃣  Сектор 5–6  ×2.70", callback_data="sec_game_3"),
        ],
        [InlineKeyboardButton(text="◀️  Назад", callback_data="play_sector")],
    ])

@dp.callback_query(F.data == "play_sector")
async def on_play_sector(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    await state.set_state(SectorGame.choosing_bet)
    await cb.message.edit_text(
        "🤖 Сектор\n"
        "<blockquote>"
        "1️⃣  Сектор 1–2 — кубик покажет 1 или 2  →  ×2.70\n"
        "2️⃣  Сектор 3–4 — кубик покажет 3 или 4  →  ×2.70\n"
        "3️⃣  Сектор 5–6 — кубик покажет 5 или 6  →  ×2.70"
        "</blockquote>\n\n"
        f"⭐  Баланс: {balances[uid]} ⭐  ·  Мин. ставка: {SECTOR_MIN_BET} ⭐\n\n"
        "Выбери ставку или введи свою:",
        reply_markup=sector_bet_keyboard(),
        parse_mode="HTML",
    )
    await cb.answer()

@dp.callback_query(F.data == "sec_custom_bet", SectorGame.choosing_bet)
async def sec_custom_bet(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.update_data(custom_input=True)
    await cb.message.edit_text(
        f"📊 Сектор — своя ставка\n\n"
        f"💼 Баланс: {balances[cb.from_user.id]} ⭐\n\n"
        f"Введи сумму ставки (мин. {SECTOR_MIN_BET} ⭐):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад", callback_data="play_sector")]
        ]),
        parse_mode="HTML",
    )
    await cb.answer()

@dp.message(SectorGame.choosing_bet)
async def sec_bet_text_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    try:
        bet = int(message.text.strip())
    except ValueError:
        await message.answer(f"❌ Введи целое число, минимум {SECTOR_MIN_BET} ⭐")
        return
    if bet < SECTOR_MIN_BET:
        await message.answer(f"❌ Минимальная ставка — {SECTOR_MIN_BET} ⭐", parse_mode="HTML")
        return
    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно ⭐! Баланс: {balances[uid]} ⭐", parse_mode="HTML")
        return
    await state.update_data(bet=bet)
    await state.set_state(SectorGame.choosing_game)
    await message.answer(
        f"📊 Сектор  |  Ставка: {bet} ⭐\n\nВыбери сектор:",
        reply_markup=sector_game_keyboard(),
        parse_mode="HTML",
    )

@dp.callback_query(F.data.startswith("sec_bet_"), SectorGame.choosing_bet)
async def sec_bet_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    bet = int(cb.data.split("_")[2])
    if balances[uid] < bet:
        await cb.answer(f"Недостаточно ⭐! Баланс: {balances[uid]} ⭐", show_alert=True)
        return
    await state.update_data(bet=bet)
    await state.set_state(SectorGame.choosing_game)
    await cb.message.edit_text(
        f"📊 Сектор  |  Ставка: {bet} ⭐\n\nВыбери сектор:",
        reply_markup=sector_game_keyboard(),
        parse_mode="HTML",
    )
    await cb.answer()

@dp.callback_query(F.data.startswith("sec_game_"), SectorGame.choosing_game)
async def sec_game_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    data = await state.get_data()
    bet = data.get("bet")
    if not bet:
        await cb.answer("Сессия истекла, начни заново.", show_alert=True)
        await state.clear()
        return
    if balances[uid] < bet:
        await cb.answer("Недостаточно ⭐!", show_alert=True)
        return

    sector = int(cb.data.removeprefix("sec_game_"))  # 1, 2 или 3
    SECTOR_MAP = {1: (1, 2), 2: (3, 4), 3: (5, 6)}
    winning_vals = SECTOR_MAP[sector]

    balances[uid] -= bet
    await state.set_state(SectorGame.choosing_bet)
    await cb.answer()

    try:
        await cb.message.delete()
    except Exception:
        pass

    replay_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🔄  Ещё раз", callback_data="play_sector"),
        InlineKeyboardButton(text="◀️  Игры",    callback_data="games_menu"),
    ]])

    msg = await bot.send_dice(uid, emoji="🎲")
    await asyncio.sleep(4)
    val = msg.dice.value
    result = val in winning_vals
    coef = 2.70

    outcome_line = f"Результат: {val} — Сектор {'1–2' if val in (1,2) else '3–4' if val in (3,4) else '5–6'}"

    if result:
        win = round(bet * coef, 2)
        balances[uid] += win
        record_bet(uid, bet, win)
        await log_bet(uid, usernames.get(uid, "—"), f"🤖 Сектор ({winning_vals[0]}-{winning_vals[1]})", bet, "Победа", win)
        text = (
            f"✅ Победа!\n"
            f"{outcome_line} ✅\n\n"
            f"Ставка: {bet} ⭐  →  Выигрыш: +{win} ⭐\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )
    else:
        record_bet(uid, bet, 0)
        await log_bet(uid, usernames.get(uid, "—"), f"🤖 Сектор ({winning_vals[0]}-{winning_vals[1]})", bet, "Проигрыш")
        text = (
            f"❌ Проигрыш\n"
            f"{outcome_line} ❌\n\n"
            f"Ставка {bet} ⭐ сгорела.\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )

    await bot.send_message(uid, text, reply_markup=replay_kb, parse_mode="HTML")

# ================================================
#               ИГРА КРАШ 🚀
# ================================================
# Логика: бот генерирует случайный краш-поинт (от 1.00 до ~500x).
# Игрок видит растущий множитель и должен нажать "Забрать" ДО краша.

CRASH_BET_PRESETS = [5, 10, 25, 50, 100]
CRASH_MIN_BET     = 5


def _crash_point() -> float:
    """Генерирует краш-поинт с house edge. Макс: x5."""
    r = random.random()
    if r < 0.60:
        return round(random.uniform(1.00, 1.80), 2)
    elif r < 0.85:
        return round(random.uniform(1.81, 2.99), 2)
    elif r < 0.97:
        return round(random.uniform(3.00, 4.49), 2)
    else:
        return round(random.uniform(4.50, 5.00), 2)


def _crash_step_for(mult: float) -> tuple[float, float]:
    """Возвращает (delay_sec, increment) для текущего множителя."""
    if mult < 2.0:
        return 0.8, 0.10
    elif mult < 4.0:
        return 1.0, 0.15
    elif mult < 8.0:
        return 1.2, 0.25
    else:
        return 1.5, 0.50


def crash_bet_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{b} ⭐", callback_data=f"crash_bet_{b}") for b in CRASH_BET_PRESETS],
        [InlineKeyboardButton(text="✏️  Своя сумма", callback_data="crash_custom_bet")],
        [InlineKeyboardButton(text="◀️  Назад",      callback_data="games_menu")],
    ])


def crash_playing_keyboard(mult: float, crashed: bool = False) -> InlineKeyboardMarkup:
    if crashed:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔄  Играть снова", callback_data="play_crash")],
            [InlineKeyboardButton(text="◀️  Игры",         callback_data="games_menu")],
        ])
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"💰  Забрать  ×{mult:.2f}", callback_data="crash_cashout")],
        [InlineKeyboardButton(text="🚪  Выйти (потерять ставку)", callback_data="crash_forfeit")],
    ])


@dp.callback_query(F.data == "play_crash")
async def on_play_crash(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    await state.set_state(CrashGame.choosing_bet)
    await cb.message.edit_text(
        "🚀 Краш\n"
        "<blockquote>"
        "Ракета взлетает — множитель растёт.\n"
        "Нажми «Забрать» пока ракета не рухнула.\n"
        "Упустил момент — ставка сгорает.\n"
        "Чем дольше ждёшь — тем выше риск и кэф."
        "</blockquote>\n\n"
        f"⭐  Баланс: {balances[uid]} ⭐  ·  Мин. ставка: {CRASH_MIN_BET} ⭐\n\n"
        "Выбери ставку:",
        reply_markup=crash_bet_keyboard(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.callback_query(F.data == "crash_custom_bet", CrashGame.choosing_bet)
async def crash_custom_bet(cb: types.CallbackQuery, state: FSMContext) -> None:
    await cb.message.edit_text(
        f"🚀 Краш — своя ставка\n\n"
        f"💼 Баланс: {balances[cb.from_user.id]} ⭐\n\n"
        f"Введи сумму ставки (мин. {CRASH_MIN_BET} ⭐):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад", callback_data="play_crash")]
        ]),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.message(CrashGame.choosing_bet)
async def crash_bet_text_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    usernames[uid] = message.from_user.username or message.from_user.first_name
    try:
        bet = int(message.text.strip())
        if bet < CRASH_MIN_BET:
            raise ValueError
    except ValueError:
        await message.answer(f"❌ Введи целое число, минимум {CRASH_MIN_BET} ⭐")
        return
    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно ⭐! Баланс: {balances[uid]} ⭐")
        return
    await _crash_start_msg(message, uid, bet, state)


@dp.callback_query(F.data.startswith("crash_bet_"), CrashGame.choosing_bet)
async def crash_bet_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    usernames[uid] = cb.from_user.username or cb.from_user.first_name
    bet = int(cb.data.split("_")[2])
    if balances[uid] < bet:
        await cb.answer(f"Недостаточно ⭐! Баланс: {balances[uid]} ⭐", show_alert=True)
        return
    await cb.answer()
    await _crash_start_cb(cb.message, uid, bet, state)


async def _crash_init(uid: int, bet: int, state: FSMContext) -> dict:
    """Инициализирует сессию краша."""
    balances[uid] -= bet
    crash_point = _crash_point()
    sess = {
        "bet":        bet,
        "multiplier": 1.00,
        "crash_at":   crash_point,
        "crashed":    False,
        "cashed_out": False,
        "msg_id":     None,
        "chat_id":    None,
        "task":       None,
    }
    crash_sessions[uid] = sess
    await state.set_state(CrashGame.playing)
    return sess


async def _crash_start_msg(message: types.Message, uid: int, bet: int, state: FSMContext) -> None:
    sess = await _crash_init(uid, bet, state)
    text = (
        f"🚀 Краш — ракета взлетает!\n\n"
        f"Ставка: {bet} ⭐\n"
        f"Множитель: ×1.00\n\n"
        f"<i>Жди... или забирай сейчас!</i>"
    )
    sent = await message.answer(text, reply_markup=crash_playing_keyboard(1.00), parse_mode="HTML")
    sess["msg_id"]  = sent.message_id
    sess["chat_id"] = sent.chat.id
    sess["task"]    = asyncio.create_task(_crash_ticker(uid))


async def _crash_start_cb(message: types.Message, uid: int, bet: int, state: FSMContext) -> None:
    sess = await _crash_init(uid, bet, state)
    text = (
        f"🚀 Краш — ракета взлетает!\n\n"
        f"Ставка: {bet} ⭐\n"
        f"Множитель: ×1.00\n\n"
        f"<i>Жди... или забирай сейчас!</i>"
    )
    sent = await message.edit_text(text, reply_markup=crash_playing_keyboard(1.00), parse_mode="HTML")
    sess["msg_id"]  = sent.message_id
    sess["chat_id"] = sent.chat.id
    sess["task"]    = asyncio.create_task(_crash_ticker(uid))


async def _crash_ticker(uid: int) -> None:
    """Фоновая задача: обновляет множитель, краш при достижении crash_at."""
    await asyncio.sleep(1.5)

    while True:
        sess = crash_sessions.get(uid)
        if not sess or sess.get("cashed_out") or sess.get("crashed"):
            return

        delay, step = _crash_step_for(sess["multiplier"])
        await asyncio.sleep(delay)

        sess = crash_sessions.get(uid)
        if not sess or sess.get("cashed_out") or sess.get("crashed"):
            return

        new_mult = round(sess["multiplier"] + step, 2)
        bet      = sess["bet"]
        chat_id  = sess["chat_id"]
        msg_id   = sess["msg_id"]

        if new_mult >= sess["crash_at"]:
            sess["crashed"] = True
            crash_at = sess["crash_at"]
            crash_sessions.pop(uid, None)

            record_bet(uid, bet, 0)
            asyncio.ensure_future(log_bet(uid, usernames.get(uid, "—"), "🚀 Краш", bet, f"Краш на ×{crash_at:.2f}"))

            text = (
                f"💥 КРАШ на ×{crash_at:.2f}!\n\n"
                f"Ставка: {bet} ⭐ — сгорела.\n"
                f"⭐  Баланс: {balances[uid]} ⭐\n\n"
                f"<i>Не повезло — попробуй снова!</i>"
            )
            try:
                await bot.edit_message_text(
                    text, chat_id=chat_id, message_id=msg_id,
                    reply_markup=crash_playing_keyboard(crash_at, crashed=True),
                    parse_mode="HTML",
                )
            except Exception:
                pass
            return

        sess["multiplier"] = new_mult
        text = (
            f"🚀 Краш — полёт!\n\n"
            f"Ставка: {bet} ⭐\n"
            f"Множитель: ×{new_mult:.2f}\n"
            f"Можно забрать: {round(bet * new_mult, 2)} ⭐\n\n"
            f"<i>Держи... или забирай!</i>"
        )
        try:
            await bot.edit_message_text(
                text, chat_id=chat_id, message_id=msg_id,
                reply_markup=crash_playing_keyboard(new_mult),
                parse_mode="HTML",
            )
        except Exception:
            pass


@dp.callback_query(F.data == "crash_cashout", CrashGame.playing)
async def crash_cashout(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid  = cb.from_user.id
    sess = crash_sessions.get(uid)
    if not sess:
        await cb.answer("Игра уже завершена!", show_alert=True)
        return
    if sess.get("cashed_out") or sess.get("crashed"):
        await cb.answer("Уже!", show_alert=True)
        return

    sess["cashed_out"] = True
    if sess.get("task") and not sess["task"].done():
        sess["task"].cancel()

    mult = sess["multiplier"]
    bet  = sess["bet"]
    win  = round(bet * mult, 2)
    crash_sessions.pop(uid, None)

    balances[uid] += win
    record_bet(uid, bet, win)
    await log_bet(uid, usernames.get(uid, "—"), "🚀 Краш", bet, f"Кэшаут ×{mult:.2f}", win)
    await state.set_state(CrashGame.choosing_bet)

    await cb.message.edit_text(
        f"✅ Забрал на ×{mult:.2f}!\n\n"
        f"Ставка: {bet} ⭐  →  Выигрыш: +{win} ⭐\n"
        f"⭐  Баланс: {balances[uid]} ⭐",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔄  Играть снова", callback_data="play_crash")],
            [InlineKeyboardButton(text="◀️  Игры",         callback_data="games_menu")],
        ]),
        parse_mode="HTML",
    )
    await cb.answer(f"✅ +{win} ⭐")


@dp.callback_query(F.data == "crash_forfeit", CrashGame.playing)
async def crash_forfeit(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid  = cb.from_user.id
    sess = crash_sessions.get(uid)
    if sess:
        sess["cashed_out"] = True
        if sess.get("task") and not sess["task"].done():
            sess["task"].cancel()
        bet = sess["bet"]
        crash_sessions.pop(uid, None)
        record_bet(uid, bet, 0)
        await log_bet(uid, usernames.get(uid, "—"), "🚀 Краш", bet, "Досрочный выход")
    await state.set_state(CrashGame.choosing_bet)
    await cb.message.edit_text(
        f"🚪 Вышел из игры.\n⭐  Баланс: {balances[uid]} ⭐",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔄  Играть снова", callback_data="play_crash")],
            [InlineKeyboardButton(text="◀️  Игры",         callback_data="games_menu")],
        ]),
        parse_mode="HTML",
    )
    await cb.answer()


# ================================================
#               ИГРА БЛЭКДЖЕК 🃏
# ================================================
# Классический блэкджек против дилера.
# Туз = 11 или 1, Картинки = 10.
# Дилер берёт до 17+.
# Победа ×2.0 | Блэкджек (21 с 2 карт) ×2.5 | Ничья — ставка возвращается.

BJ_BET_PRESETS = [5, 10, 25, 50, 100]
BJ_MIN_BET     = 5

_SUITS = ["♠️", "♥️", "♦️", "♣️"]
_RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]


def _make_deck() -> list[str]:
    deck = [f"{r}{s}" for s in _SUITS for r in _RANKS]
    random.shuffle(deck)
    return deck


def _card_value(card: str) -> int:
    # масть — последние 2 символа (emoji)
    rank = card[:-2]
    if rank in ("J", "Q", "K"):
        return 10
    if rank == "A":
        return 11
    return int(rank)


def _hand_total(hand: list[str]) -> int:
    total = sum(_card_value(c) for c in hand)
    aces  = sum(1 for c in hand if c[:-2] == "A")
    while total > 21 and aces:
        total -= 10
        aces  -= 1
    return total


def _hand_str(hand: list[str], hide_second: bool = False) -> str:
    if hide_second and len(hand) >= 2:
        return f"{hand[0]}  🂠"
    return "  ".join(hand)


def _is_blackjack(hand: list[str]) -> bool:
    return len(hand) == 2 and _hand_total(hand) == 21


def bj_bet_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{b} ⭐", callback_data=f"bj_bet_{b}") for b in BJ_BET_PRESETS],
        [InlineKeyboardButton(text="✏️  Своя сумма", callback_data="bj_custom_bet")],
        [InlineKeyboardButton(text="◀️  Назад",      callback_data="games_menu")],
    ])


def bj_action_keyboard(can_double: bool = False) -> InlineKeyboardMarkup:
    rows = [[
        InlineKeyboardButton(text="👊  Ещё (Hit)",   callback_data="bj_hit"),
        InlineKeyboardButton(text="✋  Хватит (Stand)", callback_data="bj_stand"),
    ]]
    if can_double:
        rows.append([InlineKeyboardButton(text="✌️  Удвоить (Double Down)", callback_data="bj_double")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def bj_replay_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄  Играть снова", callback_data="play_blackjack")],
        [InlineKeyboardButton(text="◀️  Игры",         callback_data="games_menu")],
    ])


def _bj_table_text(player: list, dealer: list, bet: int,
                   hide_dealer: bool = True, result_line: str = "") -> str:
    p_total = _hand_total(player)
    d_total = _hand_total([dealer[0]]) if hide_dealer else _hand_total(dealer)
    d_str   = _hand_str(dealer, hide_second=hide_dealer)
    d_total_str = "?" if hide_dealer else str(d_total)
    text = (
        f"🃏 Блэкджек\n\n"
        f"🎩 Дилер: {d_str}  ({d_total_str})\n"
        f"🧑 Ты:    {'  '.join(player)}  ({p_total})\n\n"
        f"💰 Ставка: {bet} ⭐"
    )
    if result_line:
        text += f"\n\n{result_line}"
    return text


async def _bj_resolve(uid: int, cb: types.CallbackQuery, state: FSMContext) -> None:
    """Дилер добирает карты, определяем победителя."""
    sess   = blackjack_sessions[uid]
    deck   = sess["deck"]
    dealer = sess["dealer"]
    player = sess["player"]
    bet    = sess["bet"]

    while _hand_total(dealer) < 17:
        dealer.append(deck.pop())

    p_total = _hand_total(player)
    d_total = _hand_total(dealer)
    p_bj    = _is_blackjack(player)

    if p_total > 21:
        result_line = f"💥 Перебор! ({p_total}) — ставка сгорела."
        win = 0; result_str = f"Перебор ({p_total})"
    elif d_total > 21:
        mult = 2.5 if p_bj else 2.0
        result_line = f"{'🃏 БЛЭКДЖЕК!' if p_bj else '✅ Победа!'} Дилер перебрал ({d_total}). ×{mult}"
        win = round(bet * mult, 2); result_str = f"Победа (дилер перебрал) ×{mult}"
    elif p_bj and not _is_blackjack(dealer):
        result_line = "🃏 БЛЭКДЖЕК!  ×2.5"
        win = round(bet * 2.5, 2); result_str = "Блэкджек ×2.5"
    elif p_total > d_total:
        result_line = f"✅ Победа! ({p_total} vs {d_total})  ×2.0"
        win = round(bet * 2.0, 2); result_str = f"Победа {p_total} vs {d_total}"
    elif p_total == d_total:
        result_line = f"🤝 Ничья ({p_total}) — ставка возвращена."
        win = bet; result_str = f"Ничья {p_total}"
    else:
        result_line = f"❌ Проигрыш ({p_total} vs {d_total})"
        win = 0; result_str = f"Проигрыш {p_total} vs {d_total}"

    balances[uid] += win
    blackjack_sessions.pop(uid, None)
    record_bet(uid, bet, win)
    await log_bet(uid, usernames.get(uid, "—"), "🃏 Блэкджек", bet, result_str, win if win > 0 else 0)
    await state.set_state(BlackjackGame.choosing_bet)

    text = _bj_table_text(player, dealer, bet, hide_dealer=False, result_line=result_line)
    text += f"\n⭐  Баланс: {balances[uid]} ⭐"
    await cb.message.edit_text(text, reply_markup=bj_replay_keyboard(), parse_mode="HTML")
    await cb.answer()


@dp.callback_query(F.data == "play_blackjack")
async def on_play_blackjack(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    await state.set_state(BlackjackGame.choosing_bet)
    await cb.message.edit_text(
        "🃏 Блэкджек\n"
        "<blockquote>"
        "Набери 21 или больше дилера — не перебрав.\n"
        "Туз = 11 или 1  ·  J Q K = 10\n"
        "Блэкджек (21 с 2 карт) = ×2.5  ·  Победа = ×2\n"
        "Ничья — ставка возвращается.\n"
        "Дилер берёт карты до 17+."
        "</blockquote>\n\n"
        f"⭐  Баланс: {balances[uid]} ⭐  ·  Мин. ставка: {BJ_MIN_BET} ⭐\n\n"
        "Выбери ставку:",
        reply_markup=bj_bet_keyboard(),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.callback_query(F.data == "bj_custom_bet", BlackjackGame.choosing_bet)
async def bj_custom_bet(cb: types.CallbackQuery, state: FSMContext) -> None:
    await cb.message.edit_text(
        f"🃏 Блэкджек — своя ставка\n\n"
        f"💼 Баланс: {balances[cb.from_user.id]} ⭐\n\n"
        f"Введи сумму ставки (мин. {BJ_MIN_BET} ⭐):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад", callback_data="play_blackjack")]
        ]),
        parse_mode="HTML",
    )
    await cb.answer()


@dp.message(BlackjackGame.choosing_bet)
async def bj_bet_text_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    usernames[uid] = message.from_user.username or message.from_user.first_name
    try:
        bet = int(message.text.strip())
        if bet < BJ_MIN_BET:
            raise ValueError
    except ValueError:
        await message.answer(f"❌ Введи целое число, минимум {BJ_MIN_BET} ⭐")
        return
    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно ⭐! Баланс: {balances[uid]} ⭐")
        return
    await _bj_deal(uid, bet, state, send_fn=message.answer)


@dp.callback_query(F.data.startswith("bj_bet_"), BlackjackGame.choosing_bet)
async def bj_bet_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    usernames[uid] = cb.from_user.username or cb.from_user.first_name
    bet = int(cb.data.split("_")[2])
    if balances[uid] < bet:
        await cb.answer(f"Недостаточно ⭐! Баланс: {balances[uid]} ⭐", show_alert=True)
        return
    await cb.answer()
    await _bj_deal(uid, bet, state, send_fn=cb.message.edit_text)


async def _bj_deal(uid: int, bet: int, state: FSMContext, send_fn) -> None:
    """Раздаёт карты, отображает начальный стол."""
    balances[uid] -= bet
    deck   = _make_deck()
    player = [deck.pop(), deck.pop()]
    dealer = [deck.pop(), deck.pop()]

    blackjack_sessions[uid] = {"bet": bet, "player": player, "dealer": dealer, "deck": deck}
    await state.set_state(BlackjackGame.playing)

    # Мгновенный блэкджек
    if _is_blackjack(player):
        d_bj = _is_blackjack(dealer)
        if d_bj:
            result_line = "🤝 Оба с блэкджеком — ничья! Ставка возвращена."
            win = bet
        else:
            result_line = "🃏 БЛЭКДЖЕК!  ×2.5"
            win = round(bet * 2.5, 2)
        balances[uid] += win
        blackjack_sessions.pop(uid, None)
        record_bet(uid, bet, win)
        await log_bet(uid, usernames.get(uid, "—"), "🃏 Блэкджек", bet,
                      "Блэкджек ×2.5" if not d_bj else "Ничья (оба BJ)", win)
        await state.set_state(BlackjackGame.choosing_bet)
        text = _bj_table_text(player, dealer, bet, hide_dealer=False, result_line=result_line)
        text += f"\n⭐  Баланс: {balances[uid]} ⭐"
        await send_fn(text, reply_markup=bj_replay_keyboard(), parse_mode="HTML")
        return

    can_double = balances[uid] >= bet
    text = _bj_table_text(player, dealer, bet, hide_dealer=True)
    text += "\n\n<i>Твой ход — Hit или Stand?</i>"
    await send_fn(text, reply_markup=bj_action_keyboard(can_double), parse_mode="HTML")


@dp.callback_query(F.data == "bj_hit", BlackjackGame.playing)
async def bj_hit(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid  = cb.from_user.id
    sess = blackjack_sessions.get(uid)
    if not sess:
        await cb.answer("Нет активной игры.", show_alert=True)
        return

    sess["player"].append(sess["deck"].pop())
    p_total = _hand_total(sess["player"])
    bet     = sess["bet"]

    if p_total > 21:
        # Перебор
        dealer  = sess["dealer"]
        d_total = _hand_total(dealer)
        blackjack_sessions.pop(uid, None)
        record_bet(uid, bet, 0)
        await log_bet(uid, usernames.get(uid, "—"), "🃏 Блэкджек", bet, f"Перебор ({p_total})")
        await state.set_state(BlackjackGame.choosing_bet)
        text = _bj_table_text(sess["player"], dealer, bet, hide_dealer=False,
                               result_line=f"💥 Перебор! ({p_total}) — ставка сгорела.")
        text += f"\n⭐  Баланс: {balances[uid]} ⭐"
        await cb.message.edit_text(text, reply_markup=bj_replay_keyboard(), parse_mode="HTML")
        await cb.answer("💥 Перебор!")
        return

    if p_total == 21:
        await cb.answer("21 — стенд автоматически!")
        await _bj_resolve(uid, cb, state)
        return

    can_double = balances[uid] >= bet
    text = _bj_table_text(sess["player"], sess["dealer"], bet, hide_dealer=True)
    text += "\n\n<i>Ещё карту или хватит?</i>"
    await cb.message.edit_text(text, reply_markup=bj_action_keyboard(can_double), parse_mode="HTML")
    await cb.answer()


@dp.callback_query(F.data == "bj_stand", BlackjackGame.playing)
async def bj_stand(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    if uid not in blackjack_sessions:
        await cb.answer("Нет активной игры.", show_alert=True)
        return
    await _bj_resolve(uid, cb, state)


@dp.callback_query(F.data == "bj_double", BlackjackGame.playing)
async def bj_double(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid  = cb.from_user.id
    sess = blackjack_sessions.get(uid)
    if not sess:
        await cb.answer("Нет активной игры.", show_alert=True)
        return
    bet = sess["bet"]
    if balances[uid] < bet:
        await cb.answer("Недостаточно ⭐ для удвоения!", show_alert=True)
        return

    balances[uid] -= bet
    sess["bet"]    = bet * 2
    sess["player"].append(sess["deck"].pop())
    p_total = _hand_total(sess["player"])
    await cb.answer(f"✌️ Удвоено! Ставка {bet * 2} ⭐")

    if p_total > 21:
        double_bet = sess["bet"]
        dealer     = sess["dealer"]
        d_total    = _hand_total(dealer)
        blackjack_sessions.pop(uid, None)
        record_bet(uid, double_bet, 0)
        await log_bet(uid, usernames.get(uid, "—"), "🃏 Блэкджек", double_bet, f"Перебор после Double ({p_total})")
        await state.set_state(BlackjackGame.choosing_bet)
        text = _bj_table_text(sess["player"], dealer, double_bet, hide_dealer=False,
                               result_line=f"💥 Перебор после Double Down ({p_total}) — ставка сгорела.")
        text += f"\n⭐  Баланс: {balances[uid]} ⭐"
        await cb.message.edit_text(text, reply_markup=bj_replay_keyboard(), parse_mode="HTML")
        return

    # После Double Down — обязательный стенд
    await _bj_resolve(uid, cb, state)


# ================================================
#               УГАДАЙКА (кубик 1–6, x5.7)
# ================================================

def guess_number_keyboard() -> InlineKeyboardMarkup:
    row = [InlineKeyboardButton(text=str(n), callback_data=f"guess_num_{n}") for n in range(1, 7)]
    return InlineKeyboardMarkup(inline_keyboard=[
        row,
        [InlineKeyboardButton(text="◀️  Назад", callback_data="games_menu")],
    ])


def guess_replay_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎲  Сыграть ещё", callback_data="play_guess"),
            InlineKeyboardButton(text="◀️  Игры",         callback_data="games_menu"),
        ],
    ])


@dp.callback_query(F.data == "play_guess")
async def on_play_guess(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.set_state(GuessGame.choosing_bet)
    uid = cb.from_user.id
    ensure_user(uid)
    await cb.message.edit_text(
        "🎲 Угадайка\n"
        "Угадай число, которое выпадет на кубике (1–6).\n"
        "Угадал — получаешь <b>×5.7</b> от ставки.\n"
        "Не угадал — ставка сгорает.\n\n"
        f"⭐  Баланс: {balances[uid]} ⭐\n\n"
        "Введи сумму ставки:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️  Назад", callback_data="games_menu")]
        ]),
    )
    await cb.answer()


@dp.message(GuessGame.choosing_bet)
async def guess_bet_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    usernames[uid] = message.from_user.username or message.from_user.first_name

    try:
        bet = int(message.text.strip())
        if bet <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введи целое положительное число.")
        return

    if bet < 5:
        await message.answer("❌ Минимальная ставка — 5 ⭐.")
        return

    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно средств. Баланс: {balances[uid]} ⭐")
        return

    await state.update_data(bet=bet)
    await state.set_state(GuessGame.choosing_number)
    await message.answer(
        f"🎲 Угадайка\n"
        f"⭐  Ставка: {bet} ⭐\n\n"
        "Выбери число от 1 до 6:",
        reply_markup=guess_number_keyboard(),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("guess_num_"), GuessGame.choosing_number)
async def guess_number_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    usernames[uid] = cb.from_user.username or cb.from_user.first_name

    data = await state.get_data()
    bet = data.get("bet")
    if not bet:
        await cb.answer("Сессия истекла, начни заново.", show_alert=True)
        await state.clear()
        return

    if balances[uid] < bet:
        await cb.answer("Недостаточно ⭐!", show_alert=True)
        return

    chosen = int(cb.data.split("_")[2])

    balances[uid] -= bet
    await state.set_state(GuessGame.choosing_bet)
    await cb.answer()

    # Отправляем анимированный кубик
    dice_msg = await cb.message.answer_dice(emoji="🎲")
    rolled = dice_msg.dice.value

    # Ждём завершения анимации кубика (3 сек)
    await asyncio.sleep(3)

    DICE_FACES = {1: "1️⃣", 2: "2️⃣", 3: "3️⃣", 4: "4️⃣", 5: "5️⃣", 6: "6️⃣"}

    if chosen == rolled:
        win = round(bet * 5.7, 2)
        balances[uid] += win
        record_bet(uid, bet, win)
        await log_bet(uid, usernames.get(uid, "—"), "🎲 Угадайка", bet, f"Угадал {rolled}", win)
        result_text = (
            f"🎲 Угадайка\n"
            f"Твой выбор: {DICE_FACES[chosen]}  |  Выпало: {DICE_FACES[rolled]}\n\n"
            f"🎉 Угадал! Выигрыш: +{win} ⭐  (×5.7)\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )
    else:
        record_bet(uid, bet, 0)
        await log_bet(uid, usernames.get(uid, "—"), "🎲 Угадайка", bet, f"Не угадал (выпало {rolled})")
        result_text = (
            f"🎲 Угадайка\n"
            f"Твой выбор: {DICE_FACES[chosen]}  |  Выпало: {DICE_FACES[rolled]}\n\n"
            f"😔 Не угадал. Ставка {bet} ⭐ сгорела.\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )

    await cb.message.answer(result_text, reply_markup=guess_replay_keyboard(), parse_mode="HTML")


# ================================================
#               ДАРТС 🎯
# ================================================
# sendDice emoji="🎯": значения 1–6
#   1     → мимо (полный промах)
#   2,3,4 → белое (среднее кольцо)
#   5,6   → красное (внешнее + внутреннее красное)
#   НО: 6 = точное попадание в центр (bulls-eye)
#
# Итого:
#   мимо   = 1
#   белое  = 2, 3, 4
#   красное = 5  (не центр)
#   центр  = 6

_DARTS_ZONES = {
    "miss":   "🚫 Мимо",
    "white":  "⬜ Белое",
    "red":    "🔴 Красное",
    "center": "🎯 Центр",
}

_DARTS_COEFS = {
    "miss":   5.7,
    "white":  2.3,
    "red":    1.92,
    "center": 5.7,
}

def _dart_random_zone() -> str:
    """Зона определяется случайно, независимо от анимации кубика.
    Вероятности обратно пропорциональны коэффициентам."""
    return random.choices(
        ["red", "white", "center", "miss"],
        weights=[52, 43, 3, 2],
        k=1
    )[0]


def darts_zone_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔴 Красное  ×1.92", callback_data="darts_zone_red"),
            InlineKeyboardButton(text="⬜ Белое  ×2.3",    callback_data="darts_zone_white"),
        ],
        [
            InlineKeyboardButton(text="🎯 Центр  ×5.7",   callback_data="darts_zone_center"),
            InlineKeyboardButton(text="🚫 Мимо  ×5.7",    callback_data="darts_zone_miss"),
        ],
        [InlineKeyboardButton(text="◀️  Назад", callback_data="games_menu")],
    ])


def darts_replay_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎯  Сыграть ещё", callback_data="play_darts"),
            InlineKeyboardButton(text="◀️  Игры",         callback_data="games_menu"),
        ],
    ])


@dp.callback_query(F.data == "play_darts")
async def on_play_darts(cb: types.CallbackQuery, state: FSMContext) -> None:
    await state.set_state(DartsGame.choosing_bet)
    uid = cb.from_user.id
    ensure_user(uid)
    await cb.message.edit_text(
        "🎯 Дартс\n"
        "Брось дротик и угадай зону попадания!\n\n"
        "<blockquote>"
        "🔴 Красное — ×1.92\n"
        "⬜ Белое — ×2.3\n"
        "🎯 Центр — ×5.7\n"
        "🚫 Мимо — ×5.7"
        "</blockquote>\n\n"
        f"⭐  Баланс: {balances[uid]} ⭐\n\n"
        "Введи сумму ставки:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️  Назад", callback_data="games_menu")]
        ]),
    )
    await cb.answer()


@dp.message(DartsGame.choosing_bet)
async def darts_bet_input(message: types.Message, state: FSMContext) -> None:
    uid = message.from_user.id
    ensure_user(uid)
    usernames[uid] = message.from_user.username or message.from_user.first_name

    try:
        bet = int(message.text.strip())
        if bet <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введи целое положительное число.")
        return

    if bet < 5:
        await message.answer("❌ Минимальная ставка — 5 ⭐.")
        return

    if balances[uid] < bet:
        await message.answer(f"❌ Недостаточно средств. Баланс: {balances[uid]} ⭐")
        return

    await state.update_data(bet=bet)
    await state.set_state(DartsGame.choosing_zone)
    await message.answer(
        f"🎯 Дартс\n"
        f"⭐  Ставка: {bet} ⭐\n\n"
        "Выбери зону:",
        reply_markup=darts_zone_keyboard(),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("darts_zone_"), DartsGame.choosing_zone)
async def darts_zone_chosen(cb: types.CallbackQuery, state: FSMContext) -> None:
    uid = cb.from_user.id
    ensure_user(uid)
    usernames[uid] = cb.from_user.username or cb.from_user.first_name

    data = await state.get_data()
    bet = data.get("bet")
    if not bet:
        await cb.answer("Сессия истекла, начни заново.", show_alert=True)
        await state.clear()
        return

    if balances[uid] < bet:
        await cb.answer("Недостаточно ⭐!", show_alert=True)
        return

    chosen_zone = cb.data.split("_")[2]   # red / white / center / miss

    balances[uid] -= bet
    await state.set_state(DartsGame.choosing_bet)
    await cb.answer()

    # Бросаем дартс 🎯 — анимация визуальная, зона определяется случайно
    await bot.send_dice(uid, emoji="🎯")
    await asyncio.sleep(3)

    hit_zone     = _dart_random_zone()          # независимо от кубика
    chosen_label = _DARTS_ZONES[chosen_zone]
    hit_label    = _DARTS_ZONES[hit_zone]
    coef         = _DARTS_COEFS[hit_zone]       # коэф от ВЫПАВШЕЙ зоны, не от выбора

    if chosen_zone == hit_zone:
        win = round(bet * coef, 2)
        balances[uid] += win
        record_bet(uid, bet, win)
        await log_bet(uid, usernames.get(uid, "—"), "🎯 Дартс", bet, f"Победа ({hit_label})", win)
        result_text = (
            f"🎯 Дартс\n"
            f"Твоя ставка: {chosen_label}  |  Попал: {hit_label}\n\n"
            f"🎉 Угадал! Выигрыш: +{win} ⭐  (×{coef})\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )
    else:
        record_bet(uid, bet, 0)
        await log_bet(uid, usernames.get(uid, "—"), "🎯 Дартс", bet, f"Проигрыш (попал в {hit_label})")
        result_text = (
            f"🎯 Дартс\n"
            f"Твоя ставка: {chosen_label}  |  Попал: {hit_label}\n\n"
            f"😔 Не угадал. Ставка {bet} ⭐ сгорела.\n"
            f"⭐  Баланс: {balances[uid]} ⭐"
        )

    await bot.send_message(uid, result_text, reply_markup=darts_replay_keyboard(), parse_mode="HTML")


# ================================================
#              РЕФЕРАЛЬНАЯ СИСТЕМА
# ================================================

BOT_USERNAME: str = ""  # заполняется автоматически при старте

def ref_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💸  Вывести реф-заработок", callback_data="ref_withdraw")],
        [InlineKeyboardButton(text="◀️  Главное меню",          callback_data="back_main")],
    ])


@dp.callback_query(F.data == "referral")
async def on_referral(cb: types.CallbackQuery) -> None:
    uid = cb.from_user.id
    ensure_user(uid)

    invited_total = len(ref_invited.get(uid, []))
    earned = ref_earned.get(uid, 0.0)

    today = datetime.now().strftime("%Y-%m-%d")
    today_data = ref_today.get(uid, {})
    today_count = today_data.get("count", 0) if today_data.get("date") == today else 0

    ref_link = f"https://t.me/{BOT_USERNAME}?start={uid}"

    text = (
        "👥 Реферальная программа\n"
        f"🆔  ID: <code>{uid}</code>\n"
        f"🔗  Твоя ссылка:\n<code>{ref_link}</code>\n\n"
        f"👥  Приглашено всего: {invited_total}  "
        f"(сегодня: +{today_count})\n"
        f"⭐  Реф-заработок: {earned:.5f} ⭐\n\n"
        "<blockquote>Ты получаешь 25% от каждого проигрыша своего реферала автоматически.</blockquote>"
    )
    await cb.message.edit_text(text, reply_markup=ref_menu(), parse_mode="HTML")
    await cb.answer()


@dp.callback_query(F.data == "ref_withdraw")
async def on_ref_withdraw(cb: types.CallbackQuery) -> None:
    global ref_withdraw_counter
    uid = cb.from_user.id
    earned = ref_earned.get(uid, 0.0)

    if earned < REF_MIN_WITHDRAW:
        await cb.answer(
            f"❌ Минимум для вывода — {REF_MIN_WITHDRAW} ⭐. У вас {earned:.5f} ⭐",
            show_alert=True,
        )
        return

    amount = int(earned)
    ref_withdraw_counter += 1
    req_id = ref_withdraw_counter
    ref_withdraw_requests[req_id] = {
        "uid": uid,
        "amount": amount,
        "username": usernames.get(uid, "—"),
    }
    ref_earned[uid] = round(earned - amount, 5)

    # Логируем в топик вывода с пометкой «Рефералы»
    await log_ref_withdraw_request(req_id, uid, usernames.get(uid, "—"), amount)

    await cb.answer(
        f"✅ Заявка на вывод {amount} ⭐ с рефералов отправлена! Ожидайте.",
        show_alert=True,
    )


async def main() -> None:
    global BOT_USERNAME
    me = await bot.get_me()
    BOT_USERNAME = me.username or ""
    print(f"DiamondCasino bot запущен... @{BOT_USERNAME}")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
