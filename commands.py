from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.error import Forbidden
from datetime import datetime, timezone
from firebase.config import db
from bot.scheduler import get_day_number
from bot.config import load_group_chat_ids, update_group_chat_id, load_user_modes, update_user_mode, logger
import matplotlib.pyplot as plt
import io
import re
import numpy as np
from matplotlib.patches import Rectangle
from matplotlib.colors import LinearSegmentedColormap

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        await update.message.reply_text("⚠️ Этот бот работает только в личных сообщениях для /start!")
        return
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name or "Аноним"

    user_modes = load_user_modes()
    if user_id not in user_modes:
        user_modes[user_id] = {"group_ids": [], "report_mode": "private"}
        update_user_mode(user_id, {"group_ids": [], "report_mode": "private"})

    keyboard = [
        [InlineKeyboardButton("📚 Отслеживать в группах", callback_data="select_groups")],
        [InlineKeyboardButton("📖 Отслеживать в личке", callback_data="start_tracking")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        f"Привет 👋, {user_name}!!!\n\n📖 Добро пожаловать в Reading Tracker Bot!\n"
        "Ваши книги будут храниться на одной полке.\n"
        "Вы можете делиться прогрессом в группах или держать его в личке.\n\n"
        "Выберите опцию ниже:",
        reply_markup=reply_markup
    )

async def welcome_new_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    current_chat_id = update.effective_chat.id
    new_members = update.message.new_chat_members
    if not new_members:
        return

    bot_id = context.bot.id
    group_chat_ids = load_group_chat_ids()

    for member in new_members:
        if member.id == bot_id:
            group_name = update.effective_chat.title or f"Группа_{current_chat_id}"
            update_group_chat_id(current_chat_id, group_name)
            await context.bot.send_message(
                chat_id=current_chat_id,
                text=f"🎉 Меня добавили в {group_name}! Теперь я могу делиться вашим прогрессом чтения здесь."
            )
            logger.info(f"Бот добавлен в группу {group_name} с chat_id: {current_chat_id}")
            return

    if current_chat_id not in group_chat_ids:
        return

    for member in new_members:
        user_name = member.first_name or member.username or "Новый читатель"
        welcome_message = (
            f"🎉 Добро пожаловать в {group_chat_ids[current_chat_id]}, {user_name}! 📚\n"
            "Это Reading Tracker\n"
            "Чтобы начать отслеживать, напишите мне в личку: @SRPHabitTrackerBot!"
        )
        await context.bot.send_message(chat_id=current_chat_id, text=welcome_message)

async def book(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        await update.message.reply_text("⚠️ Этот бот работает только в личных сообщениях!")
        return
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name or "Аноним"
    chat_id = update.effective_chat.id

    user_books_ref = db.collection(f"private/{user_id}/user_books").document(str(user_id))
    user_books_doc = user_books_ref.get()
    user_books = user_books_doc.to_dict() if user_books_doc.exists else {}

    private_books = {k: v for k, v in user_books.items() if v.get("visibility", "private") == "private"}
    public_books = {k: v for k, v in user_books.items() if v.get("visibility") == "public"}

    keyboard = [[InlineKeyboardButton("➕ Добавить книгу", callback_data="add_book")]]
    for sanitized_name, book_data in private_books.items():
        original_name = book_data.get("original_name", sanitized_name)
        keyboard.append([
            InlineKeyboardButton(f"📖 {original_name} (Личная)", callback_data=f"read_{sanitized_name}"),
            InlineKeyboardButton("🏁", callback_data=f"delete_{sanitized_name}")
        ])
    for sanitized_name, book_data in public_books.items():
        original_name = book_data.get("original_name", sanitized_name)
        keyboard.append([
            InlineKeyboardButton(f"📖 {original_name} (Публичная)", callback_data=f"read_{sanitized_name}"),
            InlineKeyboardButton("🏁", callback_data=f"delete_{sanitized_name}")
        ])
    reply_markup = InlineKeyboardMarkup(keyboard)

    await context.bot.send_message(
        chat_id=chat_id,
        text=f"📚 {user_name}, вот ваша книжная полка:",
        reply_markup=reply_markup
    )

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name or "Аноним"
    chat_id = update.effective_chat.id
    user_modes = load_user_modes()
    
    user_data = user_modes.get(user_id, {"group_ids": [], "report_mode": "private"})
    if "group_ids" not in user_data:
        user_data["group_ids"] = []
    if "report_mode" not in user_data:
        user_data["report_mode"] = "private"
    update_user_mode(user_id, user_data)

    user_books_ref = db.collection(f"private/{user_id}/user_books").document(str(user_id))
    user_books_doc = user_books_ref.get()
    user_books = user_books_doc.to_dict() if user_books_doc.exists else {}
    fines_ref = db.collection(f"private/{user_id}/user_fines").document(user_name)
    group_chat_ids = load_group_chat_ids()

    await query.answer()

    if query.data == "select_groups":
        user_data["report_mode"] = "group"
        update_user_mode(user_id, user_data)
        if not group_chat_ids:
            await query.edit_message_text(
                "📚 Сначала добавьте меня в группу, затем выберите эту опцию снова!"
            )
        else:
            user_groups = []
            for gid, group_name in group_chat_ids.items():
                try:
                    chat_member = await context.bot.get_chat_member(chat_id=gid, user_id=user_id)
                    if chat_member.status in ["member", "administrator", "creator"]:
                        user_groups.append([InlineKeyboardButton(f"{group_name}", callback_data=f"add_group_{gid}")])
                except Forbidden as e:
                    logger.error(f"Бот был удален из группы {gid}: {e}")
                    continue
                except Exception as e:
                    logger.error(f"Ошибка при проверке членства в группе {gid}: {e}")
                    continue
            
            if not user_groups:
                await query.edit_message_text(
                    "📚 Вы не состоите в группах, где я добавлен. Сначала добавьте меня в группу!"
                )
            else:
                user_groups.append([InlineKeyboardButton("✅ Подтвердить", callback_data="groups_done")])
                reply_markup = InlineKeyboardMarkup(user_groups)
                await query.edit_message_text(
                    "📚 Выберите группы для отправки прогресса:",
                    reply_markup=reply_markup
                )
    elif query.data.startswith("add_group_"):
        group_id = int(query.data.split("_")[2])
        if group_id not in user_data["group_ids"]:
            user_data["group_ids"].append(group_id)
            update_user_mode(user_id, user_data)
        await query.message.reply_text(
            f"📚 {group_chat_ids[group_id]} - добавлена в ваши группы для отчетов!"
        )
    elif query.data == "groups_done":
        await query.edit_message_text(
            "📖 Отлично! Отчеты теперь будут отправляться в выбранные группы.\n"
            "Используйте /book для управления книжной полкой!"
        )
    elif query.data == "start_tracking":
        user_data["report_mode"] = "private"
        user_data["group_ids"] = []
        update_user_mode(user_id, user_data)
        logger.info(f"Пользователь {user_id} переключился в личный режим")
        await query.edit_message_text(
            "📖 Отлично! Отчеты теперь будут отправляться в ваш личный чат.\n"
            "Используйте /book для управления книжной полкой!"
        )
    elif query.data == "add_book":
        keyboard = [
            [InlineKeyboardButton("🔒 Личная полка", callback_data="visibility_private")],
            [InlineKeyboardButton("🌐 Публичная полка", callback_data="visibility_public")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await context.bot.send_message(
            chat_id=chat_id,
            text="📖 Куда хотите добавить книгу?",
            reply_markup=reply_markup
        )
    elif query.data.startswith("visibility_"):
        visibility = query.data.split("_")[1]
        context.user_data["visibility"] = visibility
        await context.bot.send_message(chat_id=chat_id, text="📖 Введите название книги:")
        context.user_data["adding_book"] = True
        context.user_data["step"] = "title"
    elif query.data.startswith("read_"):
        book_name = query.data[5:]
        await context.bot.send_message(chat_id=chat_id, text=f"📖 Вы выбрали '{book_name}'. Сколько страниц вы прочитали?")
        context.user_data["reading_book"] = book_name
    elif query.data.startswith("delete_"):
        book_name = query.data[7:]
        if book_name in user_books:
            keyboard = [
                [InlineKeyboardButton("✅ Да", callback_data=f"confirm_yes_{book_name}"),
                 InlineKeyboardButton("❌ Нет", callback_data=f"confirm_no_{book_name}")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await context.bot.send_message(
                chat_id=chat_id,
                text=f"{user_name}, вы уверены, что хотите завершить '{book_name}'?",
                reply_markup=reply_markup
            )
    elif query.data.startswith("confirm_yes_"):
        book_name = query.data[12:]
        if book_name in user_books:
            book_data = user_books[book_name]
            completed_books_ref = db.collection(f"private/{user_id}/completed_books").document(str(user_id))
            completed_books_doc = completed_books_ref.get()
            completed_books = completed_books_doc.to_dict() if completed_books_doc.exists else {}
            completed_books[book_name] = {
                "original_name": book_data.get("original_name", book_name),
                "progress": book_data.get("progress", 0),
                "completed_date": datetime.now(timezone.utc).isoformat(),
                "username": user_name,
                "visibility": book_data.get("visibility", "private")
            }
            completed_books_ref.set(completed_books)
            del user_books[book_name]
            user_books_ref.set(user_books)
            await query.message.delete()
            await context.bot.send_message(chat_id=chat_id, text=f"✅ Книга '{book_name}' завершена!")
            await book(update, context)
    elif query.data.startswith("confirm_no_"):
        book_name = query.data[11:]
        await query.message.delete()
        await context.bot.send_message(chat_id=chat_id, text=f"❌ Завершение книги '{book_name}' отменено.")
        await book(update, context)
    elif query.data.startswith("pay_"):
        parts = query.data.split("_")
        if parts[1] == "all":
            fines_doc = fines_ref.get()
            fines = fines_doc.to_dict().get("fines", {}) if fines_doc.exists else {}
            total_amount = sum(fines.values())
            context.user_data["pay_amount"] = total_amount
            context.user_data["pay_dates"] = list(fines.keys())
        else:
            date, amount = parts[1], int(parts[2])
            context.user_data["pay_amount"] = amount
            context.user_data["pay_dates"] = [date]
        await context.bot.send_message(chat_id=chat_id, text="Пожалуйста, отправьте фото квитанции об оплате:")
        context.user_data["awaiting_receipt"] = True

def sanitize_book_name(book_name: str) -> str:
    sanitized = re.sub(r"#", "_sharp", book_name.strip())
    sanitized = re.sub(r"\s+", "_", sanitized)
    return sanitized

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.first_name or "Аноним"
    chat_id = update.effective_chat.id
    user_modes = load_user_modes()
    
    user_data = user_modes.get(user_id, {"group_ids": [], "report_mode": "private"})
    if "group_ids" not in user_data:
        user_data["group_ids"] = []
    if "report_mode" not in user_data:
        user_data["report_mode"] = "private"
    update_user_mode(user_id, user_data)

    user_books_ref = db.collection(f"private/{user_id}/user_books").document(str(user_id))
    user_books_doc = user_books_ref.get()
    user_books = user_books_doc.to_dict() if user_books_doc.exists else {}
    fines_ref = db.collection(f"private/{user_id}/user_fines").document(username)
    group_chat_ids = load_group_chat_ids()

    current_date = datetime.now(timezone.utc)
    current_day_start = current_date.replace(hour=0, minute=0, second=0, microsecond=0)
    daily_pages_key = current_date.strftime('%d.%m.%Y')
    day_count = get_day_number()

    if context.user_data.get("awaiting_receipt") and update.message.photo:
        photo_file_id = update.message.photo[-1].file_id
        fines_doc = fines_ref.get()
        fines = fines_doc.to_dict().get("fines", {}) if fines_doc.exists else {}
        pay_amount = context.user_data["pay_amount"]
        pay_dates = context.user_data["pay_dates"]

        for date in pay_dates:
            if date in fines:
                del fines[date]
        
        total_fines_left = sum(fines.values()) if fines else 0
        fines_ref.set({"fines": fines, "user_name": username, "daily_pages": fines_doc.to_dict().get("daily_pages", 0) if fines_doc.exists else 0})
        
        group_message = (
            f"💸 Отчет об оплате\n\n"
            f"🧑‍💻 {username}\n"
            f"Оплачено: {pay_amount} TJS\n"
            f"Осталось: {total_fines_left} TJS"
        )
        
        if user_data["report_mode"] == "group":
            for group_id in user_data["group_ids"]:
                try:
                    chat_member = await context.bot.get_chat_member(chat_id=group_id, user_id=user_id)
                    if chat_member.status in ["member", "administrator", "creator"]:
                        await context.bot.send_photo(
                            chat_id=group_id,
                            photo=photo_file_id,
                            caption=group_message
                        )
                except Exception as e:
                    logger.error(f"Ошибка при отправке отчета об оплате в группу {group_id}: {e}")
        else:
            await context.bot.send_photo(
                chat_id=chat_id,
                photo=photo_file_id,
                caption=group_message
            )
        
        if total_fines_left == 0:
            await update.message.reply_text("🎉 Поздравляем! Все ваши штрафы оплачены!")
        else:
            await update.message.reply_text(f"✅ Оплата {pay_amount} TJS зафиксирована. Остаток штрафов: {total_fines_left} TJS")
        
        context.user_data.pop("awaiting_receipt", None)
        context.user_data.pop("pay_amount", None)
        context.user_data.pop("pay_dates", None)
        return

    if update.message.text is None:
        return

    text = update.message.text.strip()

    if context.user_data.get("adding_book"):
        if context.user_data.get("step") == "title":
            sanitized_book_name = sanitize_book_name(text)
            if sanitized_book_name in user_books:
                await context.bot.send_message(chat_id=chat_id, text="❌ Эта книга уже есть на вашей полке!")
            else:
                context.user_data["book_title"] = text
                context.user_data["sanitized_book_name"] = sanitized_book_name
                await context.bot.send_message(chat_id=chat_id, text="📑 Сколько страниц в этой книге?")
                context.user_data["step"] = "pages"
        elif context.user_data.get("step") == "pages":
            if text.isdigit() and int(text) > 0:
                total_pages = int(text)
                sanitized_book_name = context.user_data["sanitized_book_name"]
                original_name = context.user_data["book_title"]
                visibility = context.user_data.get("visibility", "private")
                user_books[sanitized_book_name] = {
                    "original_name": original_name,
                    "total_pages": total_pages,
                    "progress": 0,
                    "username": username,
                    "visibility": visibility
                }
                user_books_ref.set(user_books)
                visibility_text = "личная" if visibility == "private" else "публичная"
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=f"✅ Книга '{original_name}' с {total_pages} страницами добавлена на вашу {visibility_text} полку!"
                )
                await book(update, context)
                context.user_data.pop("adding_book", None)
                context.user_data.pop("step", None)
                context.user_data.pop("book_title", None)
                context.user_data.pop("sanitized_book_name", None)
                context.user_data.pop("visibility", None)
            else:
                await context.bot.send_message(chat_id=chat_id, text="❌ Пожалуйста, введите корректное количество страниц!")
        return

    elif "reading_book" in context.user_data:
        book_name = sanitize_book_name(context.user_data["reading_book"])
        range_match = re.match(r"(\d+)-(\d+)", text)
        if range_match:
            start_page, end_page = map(int, range_match.groups())
            pages_read = end_page - start_page + 1 if start_page <= end_page else 0
            if not pages_read:
                await context.bot.send_message(chat_id=chat_id, text="❌ Начальная страница не может быть больше конечной!")
                return
        elif text.isdigit():
            pages_read = int(text)
        else:
            await context.bot.send_message(chat_id=chat_id, text="❌ Введите число или диапазон (например, '1-10')!")
            return

        if pages_read <= 0:
            await context.bot.send_message(chat_id=chat_id, text="❌ Количество страниц должно быть положительным!")
            return

        if book_name in user_books:
            book_data = user_books[book_name]
            total_pages = book_data.get("total_pages", 0)
            current_progress = book_data.get("progress", 0)
            new_progress = current_progress + pages_read
            
            book_data["progress"] = new_progress
            book_data["original_name"] = book_data.get("original_name", book_name)
            last_timestamp_str = book_data.get("timestamp")
            if last_timestamp_str:
                last_timestamp = datetime.fromisoformat(last_timestamp_str)
                if last_timestamp < current_day_start:
                    book_data["daily_pages"] = pages_read
                else:
                    book_data["daily_pages"] = book_data.get("daily_pages", 0) + pages_read
            else:
                book_data["daily_pages"] = pages_read
            book_data["timestamp"] = current_date.isoformat()
            book_data["username"] = username
            user_books_ref.update({book_name: book_data})
            
            percentage = (new_progress / total_pages) * 100 if total_pages > 0 else 0
            
            progress_message = (
                f"📖 Прогресс обновлен: {book_data['original_name']} - "
                f"{new_progress}/{total_pages} ({percentage:.1f}%)"
            )
            if percentage > 100:
                progress_message += " (Вау, вы вышли за пределы книги! 📈)"
            await context.bot.send_message(chat_id=chat_id, text=progress_message)

            visibility = book_data.get("visibility", "private")

            async def send_or_update_report(target_chat_id, is_group=False):
                report_id = f"{username}_{daily_pages_key}_{target_chat_id}"
                daily_report_ref = db.collection(f"private/{user_id}/daily_reports").document(report_id)
                daily_report_doc = daily_report_ref.get()
                daily_report = daily_report_doc.to_dict() if daily_report_doc.exists else {
                    "books": {},
                    "total_pages": 0,
                    "message_id": None,
                    "chat_id": target_chat_id,
                    "date": daily_pages_key
                }

                existing_reports = db.collection(f"private/{user_id}/daily_reports").where("date", "==", daily_pages_key).where("chat_id", "==", target_chat_id).stream()
                for report in existing_reports:
                    if report.id != report_id:
                        logger.warning(f"Удаление дублирующего отчета {report.id} для пользователя {user_id}, чат {target_chat_id}, дата {daily_pages_key}")
                        db.collection(f"private/{user_id}/daily_reports").document(report.id).delete()

                daily_report["books"][book_data["original_name"]] = book_data["daily_pages"]
                daily_report["total_pages"] = sum(daily_report["books"].values())

                report_message = f"{daily_pages_key} Проверка {day_count}\n\n"
                report_message += f"🧑‍💻 {username}\n"
                report_message += f"📚 Прочитанные книги сегодня:\n\n"
                for b_name, pages in daily_report["books"].items():
                    sanitized_b_name = sanitize_book_name(b_name)
                    if sanitized_b_name in user_books:
                        book_visibility = user_books[sanitized_b_name].get("visibility", "private")
                        book_progress = user_books[sanitized_b_name]["progress"]
                        total_book_pages = user_books[sanitized_b_name]["total_pages"]
                        if book_visibility == "private":
                            report_message += f"📖 x(личная): {pages} страниц {book_progress}/{total_book_pages}\n"
                        else:
                            report_message += f"📖 {b_name}: {pages} страниц {book_progress}/{total_book_pages}\n"
                report_message += f"\n📑 Всего страниц: {daily_report['total_pages']}\n"

                message_id = daily_report.get("message_id")
                message_exists = False
                if message_id:
                    try:
                        await context.bot.get_chat(target_chat_id)
                        message_exists = True
                        logger.info(f"Найден существующий message_id {message_id} для чата {target_chat_id}, пользователь {user_id}")
                    except Exception as e:
                        logger.error(f"Message_id {message_id} недействителен или чат {target_chat_id} недоступен: {e}")
                        daily_report["message_id"] = None
                        message_id = None

                if message_exists and message_id:
                    try:
                        await context.bot.edit_message_text(
                            chat_id=target_chat_id,
                            message_id=message_id,
                            text=report_message
                        )
                        logger.info(f"Успешно обновлено сообщение отчета в {'группе' if is_group else 'личке'} чат {target_chat_id} для пользователя {user_id}, message_id: {message_id}")
                        daily_report_ref.set(daily_report)
                        logger.info(f"Сохранен ежедневный отчет в Firebase для пользователя {user_id}, чат {target_chat_id}, дата: {daily_pages_key}, report_id: {report_id}")
                        return True
                    except Exception as e:
                        logger.error(f"Не удалось обновить сообщение в {'группе' if is_group else 'личке'} чат {target_chat_id}, message_id: {message_id}, ошибка: {e}")
                        daily_report["message_id"] = None

                try:
                    message = await context.bot.send_message(chat_id=target_chat_id, text=report_message)
                    daily_report["message_id"] = message.message_id
                    daily_report_ref.set(daily_report)
                    logger.info(f"Отправлено новое сообщение отчета в {'группе' if is_group else 'личке'} чат {target_chat_id} для пользователя {user_id}, новый message_id: {message.message_id}")
                    return True
                except Exception as e:
                    logger.error(f"Не удалось отправить новое сообщение в {'группе' if is_group else 'личке'} чат {target_chat_id}: {e}")
                    return False

            if user_data["report_mode"] == "group":
                for group_id in user_data["group_ids"]:
                    try:
                        chat_member = await context.bot.get_chat_member(chat_id=group_id, user_id=user_id)
                        if chat_member.status in ["member", "administrator", "creator"]:
                            await send_or_update_report(str(group_id), is_group=True)
                    except Exception as e:
                        logger.error(f"Ошибка при проверке членства в группе {group_id}: {e}")
            else:
                await send_or_update_report(str(chat_id), is_group=False)

        context.user_data.pop("reading_book", None)

    elif context.user_data.get("setting_habitread"):
        if re.match(r"^\d{2}:\d{2}$", text):
            hour, minute = map(int, text.split(":"))
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                db.collection("user_habits").document(str(user_id)).set({
                    "reminder_time": text,
                    "user_name": username,
                    "timezone": "Asia/Dushanbe"
                })
                await update.message.reply_text(f"✅ Напоминание установлено на {text} (Asia/Dushanbe)!")
                from bot.scheduler import schedule_reading_reminders
                schedule_reading_reminders(context.application)
            else:
                await update.message.reply_text("❌ Время должно быть в диапазоне 00:00-23:59!")
        else:
            await update.message.reply_text("❌ Используйте формат ЧЧ:ММ (например, 18:30)!")
        context.user_data["setting_habitread"] = False

async def page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        await update.message.reply_text("⚠️ Этот бот работает только в личных сообщениях!")
        return
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name or "Аноним"

    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("❌ Укажите количество прочитанных страниц! Использование: /page <страницы>")
        return
    
    pages_read = int(context.args[0])
    timestamp = datetime.now(timezone.utc)
    db.collection(f"private/{user_id}/reading_progress").add({
        "user_id": user_id,
        "name": user_name,
        "pages_read": pages_read,
        "timestamp": timestamp.isoformat(),
    })
    await update.message.reply_text(f"✅ Сохранено: {pages_read} страниц.")

async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        await update.message.reply_text("⚠️ Этот бот работает только в личных сообщениях!")
        return
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name or "Аноним"
    chat_id = update.effective_chat.id

    user_books_ref = db.collection(f"private/{user_id}/user_books").document(str(user_id))
    user_books_doc = user_books_ref.get()
    if not user_books_doc.exists:
        await context.bot.send_message(chat_id=chat_id, text="❌ На вашей полке пока нет книг!")
        return
    
    user_books = user_books_doc.to_dict()
    total_books = len(user_books)
    total_pages_read = total_pages_all = 0
    books_list = []
    progress_data = {}
    for book_key, book_data in user_books.items():
        original_name = book_data.get("original_name", book_key)
        progress = book_data.get("progress", 0)
        total_pages = book_data.get("total_pages", 0)
        percentage = (progress / total_pages) * 100 if total_pages > 0 else 0
        books_list.append(f"📚 {original_name} - {progress}/{total_pages} ({percentage:.1f}%)")
        total_pages_read += progress
        total_pages_all += total_pages
        progress_data[original_name] = {"progress": progress, "total_pages": total_pages}

    completed_books_ref = db.collection(f"private/{user_id}/completed_books").document(str(user_id))
    completed_books_doc = completed_books_ref.get()
    completed_books_message = "📖 Нет завершенных книг."
    total_completed = 0
    if completed_books_doc.exists:
        completed_books = completed_books_doc.to_dict()
        total_completed = len(completed_books)
        completed_list = [f"📚 {data.get('original_name', key)} - {data.get('progress', 0)} стр." 
                         for key, data in completed_books.items()]
        completed_books_message = "Завершенные:\n" + "\n".join(completed_list)

    fines_ref = db.collection(f"private/{user_id}/user_fines").document(user_name)
    fines_doc = fines_ref.get()
    fines_message = "\nШтрафы: Отсутствуют"
    if fines_doc.exists and "fines" in fines_doc.to_dict():
        fines = fines_doc.to_dict()["fines"]
        total_fines = sum(fines.values())
        fines_list = "\n".join([f"📅 {date}: {amount} TJS" for date, amount in fines.items()])
        fines_message = f"\n\nШтрафы:\n{fines_list}\nИтого: {total_fines} TJS"

    total_percentage = (total_pages_read / total_pages_all) * 100 if total_pages_all > 0 else 0
    progress_message = (
        f"{user_name}, ваш профиль:\n\n"
        f"Книжная полка:\n" + "\n".join(books_list) +
        f"\n\nВсего книг: {total_books}\n"
        f"Страниц: {total_pages_read}/{total_pages_all} ({total_percentage:.1f}%)\n\n"
        f"{completed_books_message}\n"
        f"Завершено: {total_completed}"
        f"{fines_message}"
    )

    progress_chart = generate_progress_chart(progress_data, user_name)
    if not progress_chart:
        await context.bot.send_message(chat_id=chat_id, text="❌ Нет книг для отображения!")
        return

    if len(progress_message) > 1024:
        progress_message = progress_message[:1020] + "..."

    await context.bot.send_photo(
        chat_id=chat_id,
        photo=progress_chart,
        caption=progress_message
    )

def generate_progress_chart(user_progress, user_name):
    sorted_books = sorted(
        user_progress.items(),
        key=lambda x: x[1]["progress"] / x[1]["total_pages"] if x[1]["total_pages"] > 0 else 0,
        reverse=True
    )
    num_books = len(sorted_books)
    if num_books == 0:
        return None

    book_names = [book for book, _ in sorted_books]
    pages = [data["progress"] for _, data in sorted_books]
    total_pages = [data["total_pages"] for _, data in sorted_books]
    max_pages = max(total_pages) if total_pages else 1

    fig, ax = plt.subplots(figsize=(14, 9), facecolor='#F5F5F5')
    ax.set_facecolor('#F5F5F5')

    shelf_width = 14
    shelf_height = 6
    wood_color = '#8B4513'
    ax.add_patch(Rectangle((0, 0), shelf_width, 0.3, color=wood_color, alpha=0.9))
    ax.add_patch(Rectangle((0, shelf_height), shelf_width, 0.3, color=wood_color, alpha=0.9))
    ax.add_patch(Rectangle((0, 0), 0.3, shelf_height + 0.3, color=wood_color, alpha=0.9))
    ax.add_patch(Rectangle((shelf_width - 0.3, 0), 0.3, shelf_height + 0.3, color=wood_color, alpha=0.9))

    glow_cmap = LinearSegmentedColormap.from_list("glow", ['#FF8C00', '#FFA500'])
    for i in np.linspace(0, 1, 50):
        ax.add_patch(Rectangle((0, i * shelf_height), shelf_width, 0.02 * shelf_height,
                               color=glow_cmap(i), alpha=0.5, zorder=0))

    book_colors = ['#FFD700', '#C0C0C0', '#CD7F32', '#F5F5DC']
    page_cmap = LinearSegmentedColormap.from_list("pages", ['#FFF8DC', '#D3D3D3'])

    book_width = 3.0
    side_width = 0.2
    min_book_height = 4
    max_extra_height = 1.5

    total_book_width = num_books * (book_width + side_width) + (num_books - 1) * 0.2
    start_x = (shelf_width - total_book_width) / 2

    for i, (book_name, data) in enumerate(sorted_books):
        page_count = data["progress"]
        total_page_count = data["total_pages"]
        x = start_x + i * (book_width + side_width + 0.2)
        height_scale = page_count / max_pages
        book_height = min_book_height + (max_extra_height * height_scale)
        depth_scale = min(page_count / max_pages, 1.0)

        book_color = book_colors[min(i, len(book_colors) - 1)]
        ax.add_patch(Rectangle((x, 0.3), book_width, book_height,
                               facecolor=book_color, edgecolor='black', linewidth=0.5,
                               alpha=0.9, zorder=2, joinstyle='round', capstyle='round'))

        percentage = (page_count / total_page_count) if total_page_count > 0 else 0
        progress_height = book_height * min(percentage / 100, 1.0)
        if percentage > 100:
            progress_height = book_height
        progress_width = book_width * 0.2
        progress_x = x + book_width - progress_width

        ax.add_patch(Rectangle((progress_x, 0.3), progress_width, book_height,
                               facecolor='gray', edgecolor='black', linewidth=0.5,
                               alpha=0.3, zorder=3))

        progress_color = 'red' if percentage < 20 else 'green' if percentage > 80 else 'yellow'
        ax.add_patch(Rectangle((progress_x, 0.3), progress_width, progress_height,
                               facecolor=progress_color, edgecolor='black', linewidth=0.5,
                               alpha=0.8, zorder=4))

        if progress_height > 0.5:
            ax.text(progress_x + progress_width / 2, 0.3 + progress_height / 2,
                    f"{int(percentage)}%", color='white', ha='center', va='center', fontsize=10, weight='bold',
                    zorder=5)

        page_color = page_cmap(depth_scale)
        ax.add_patch(Rectangle((x + book_width, 0.3), side_width, book_height,
                               facecolor=page_color, edgecolor='black', linewidth=0.5,
                               alpha=0.9, zorder=1, joinstyle='round', capstyle='round'))

        num_lines = min(int(depth_scale * 10), 10)
        if num_lines > 1:
            for line in range(num_lines):
                x_pos = x + book_width + (side_width * (line + 1) / (num_lines + 1))
                ax.plot([x_pos, x_pos], [0.3, book_height + 0.3],
                        color='black', alpha=1.0, linewidth=0.5, zorder=1.5)

        ax.add_patch(Rectangle((x + 0.05, 0.25), book_width, book_height,
                               facecolor='black', alpha=0.15, zorder=0.5))

        wrapped_name = "\n".join([book_name[j:j+8] for j in range(0, len(book_name), 8)])
        ax.text(x + book_width / 2, book_height / 2 + 0.3, f"{wrapped_name}\n{pages[i]}/{total_pages[i]} стр.\n({percentage*100:.1f}%)",
                color='black', ha='center', va='center', fontsize=14, weight='bold',
                bbox=dict(facecolor=(1, 1, 1, 0.5), edgecolor='none', pad=2), zorder=5)

    ax.set_xlim(-0.5, shelf_width + 0.5)
    ax.set_ylim(0, shelf_height + 1.5)
    ax.axis('off')

    ax.text(shelf_width / 2, shelf_height + 1, f"{user_name}, Ваш прогресс на полке",
            color='black', fontsize=25, ha='center', weight='bold',
            bbox=dict(facecolor=(1, 1, 1, 0.5), edgecolor='#FFD700', pad=5))

    buf = io.BytesIO()
    plt.savefig(buf, format='png', bbox_inches='tight', dpi=120, facecolor='#F5F5F5')
    buf.seek(0)
    plt.close()

    return buf

async def habitread(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        await update.message.reply_text("⚠️ Этот бот работает только в личных сообщениях!")
        return
    user_name = update.effective_user.first_name or "Аноним"
    await update.message.reply_text(f"⏰ {user_name}, установите время напоминания (ЧЧ:ММ, например, 07:00):")
    context.user_data["setting_habitread"] = True

async def help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        await update.message.reply_text("⚠️ Этот бот работает только в личных сообщениях!")
        return
    user_name = update.effective_user.first_name or "Аноним"
    help_text = (
        f"📚 Привет, {user_name}! Вот как мной пользоваться:\n\n"
        "📖 /start - Начните свое путешествие.\n"
        "📚 /book - Управляйте книжной полкой.\n"
        "👤 /profile - Посмотрите свою статистику.\n"
        "⏰ /habitread - Установите напоминание о чтении.\n"
        "💸 /penalty - Оплатите штрафы.\n"
        "ℹ️ /help - Показать это сообщение.\n\n"
        "Ваш прогресс будет делиться в группах, в которых вы состоите!"
    )
    await update.message.reply_text(help_text)

async def penalty(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        await update.message.reply_text("⚠️ Этот бот работает только в личных сообщениях!")
        return
    user_id = update.effective_user.id
    user_name = update.effective_user.first_name or "Аноним"
    fines_ref = db.collection(f"private/{user_id}/user_fines").document(user_name)

    fines_doc = fines_ref.get()
    if not fines_doc.exists or "fines" not in fines_doc.to_dict() or not fines_doc.to_dict()["fines"]:
        await update.message.reply_text("🎉 Нет штрафов для оплаты!")
        return
    
    fines = fines_doc.to_dict()["fines"]
    keyboard = [[InlineKeyboardButton(f"📅 {date}: {amount} TJS", callback_data=f"pay_{date}_{amount}")] for date, amount in fines.items()]
    total_fines = sum(fines.values())
    keyboard.append([InlineKeyboardButton(f"💸 Оплатить все ({total_fines} TJS)", callback_data="pay_all")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("Выберите штраф для оплаты:", reply_markup=reply_markup)