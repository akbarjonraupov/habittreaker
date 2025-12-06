from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from telegram.error import Forbidden
from bot.config import db, load_group_chat_ids, update_user_mode, logger, load_user_modes

def get_day_number() -> str:
    start_date = "2025-02-26"
    start_day = 176
    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    today_dt = datetime.today()
    delta_days = (today_dt - start_dt).days
    current_day_number = start_day + delta_days
    return f"#ДЕНЬ{current_day_number}"

async def send_daily_report(context):
    now = datetime.now(ZoneInfo("Asia/Dushanbe"))
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end_of_day = start_of_day + timedelta(days=1)
    day_count = get_day_number()
    group_chat_ids = load_group_chat_ids()
    user_modes = load_user_modes()

    logger.info(f"Начало генерации ежедневного отчета в {now}")
    logger.info(f"Временной диапазон для сегодня: {start_of_day} до {end_of_day}")
    logger.info(f"Загружено {len(group_chat_ids)} групп: {group_chat_ids}")
    logger.info(f"Загружено {len(user_modes)} режимов пользователей: {user_modes}")

    user_group_data = {}
    processed_users = set()

    private_users = set(doc.id for doc in db.collection("private").stream())
    group_users = set()
    for group_id in group_chat_ids:
        group_books_ref = db.collection(f"groups/{group_id}/user_books").stream()
        for doc in group_books_ref:
            group_users.add(doc.id)
            logger.info(f"Найден пользователь {doc.id} в группе {group_id}")

    all_users = private_users | group_users
    logger.info(f"Всего пользователей для обработки: {len(all_users)}: {all_users}")
    if not all_users:
        logger.warning("Пользователи не найдены в коллекциях private или group.")

    for user_id in all_users:
        user_id = str(user_id)
        if user_id in processed_users:
            logger.warning(f"Пользователь {user_id} уже обработан, пропускаем для избежания дублирования")
            continue

        user_data = user_modes.get(int(user_id), {"group_ids": [], "report_mode": "private"})
        if "group_ids" not in user_data:
            user_data["group_ids"] = []
        if "report_mode" not in user_data:
            user_data["report_mode"] = "private"
        update_user_mode(int(user_id), user_data)

        total_pages_today = 0
        username = None

        user_books_ref = db.collection(f"private/{user_id}/user_books").document(user_id)
        user_books = user_books_ref.get().to_dict() or {}
        logger.info(f"Личные книги пользователя {user_id}: {list(user_books.keys())}")
        for book_name, book_data in user_books.items():
            username = book_data.get("username", f"Пользователь_{user_id}")
            timestamp_str = book_data.get("timestamp")
            daily_pages = book_data.get("daily_pages", 0)
            if timestamp_str:
                try:
                    timestamp = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Dushanbe"))
                    if start_of_day.date() == timestamp.date():
                        total_pages_today += daily_pages
                        logger.info(f"Пользователь {user_id} прочитал {daily_pages} страниц в личной книге {book_name} сегодня")
                    else:
                        logger.info(f"Личная книга {book_name} имеет метку времени {timestamp}, вне сегодняшней даты")
                except ValueError as e:
                    logger.error(f"Недействительная метка времени в личной книге {book_name} для пользователя {user_id}: {e}")

        for group_id in user_data["group_ids"]:
            group_books_ref = db.collection(f"groups/{group_id}/user_books").document(user_id)
            group_books = group_books_ref.get().to_dict() or {}
            logger.info(f"Книги группы {group_id} для пользователя {user_id}: {list(group_books.keys())}")
            for book_name, book_data in group_books.items():
                username = book_data.get("username", f"Пользователь_{user_id}")
                timestamp_str = book_data.get("timestamp")
                daily_pages = book_data.get("daily_pages", 0)
                if timestamp_str:
                    try:
                        timestamp = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Dushanbe"))
                        if start_of_day.date() == timestamp.date():
                            total_pages_today += daily_pages
                            logger.info(f"Пользователь {user_id} прочитал {daily_pages} страниц в книге группы {group_id} {book_name} сегодня")
                        else:
                            logger.info(f"Книга группы {book_name} имеет метку времени {timestamp}, вне сегодняшней даты")
                    except ValueError as e:
                        logger.error(f"Недействительная метка времени в книге группы {book_name} для пользователя {user_id}: {e}")

        reading_progress_ref = db.collection(f"private/{user_id}/reading_progress").stream()
        for doc in reading_progress_ref:
            progress_data = doc.to_dict()
            pages_read = progress_data.get("pages_read", 0)
            timestamp_str = progress_data.get("timestamp")
            try:
                timestamp = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Dushanbe"))
                if start_of_day.date() == timestamp.date():
                    total_pages_today += pages_read
                    logger.info(f"Добавлено {pages_read} страниц из reading_progress для пользователя {user_id} на {timestamp}")
                else:
                    logger.info(f"Метка времени reading_progress {timestamp} вне сегодняшней даты")
            except ValueError as e:
                logger.error(f"Недействительная метка времени в reading_progress для пользователя {user_id}: {e}")

        if total_pages_today == 0:
            for book_name, book_data in user_books.items():
                timestamp_str = book_data.get("timestamp")
                if timestamp_str:
                    try:
                        timestamp = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Dushanbe"))
                        if timestamp.date() < start_of_day.date():
                            book_data["daily_pages"] = 0
                            user_books_ref.update({book_name: book_data})
                            logger.info(f"Сброшено daily_pages для личной книги {book_name} пользователя {user_id}")
                    except ValueError as e:
                        logger.error(f"Недействительная метка времени для сброса личной книги {book_name}: {e}")
            for group_id in user_data["group_ids"]:
                group_books_ref = db.collection(f"groups/{group_id}/user_books").document(user_id)
                group_books = group_books_ref.get().to_dict() or {}
                for book_name, book_data in group_books.items():
                    timestamp_str = book_data.get("timestamp")
                    if timestamp_str:
                        try:
                            timestamp = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Dushanbe"))
                            if timestamp.date() < start_of_day.date():
                                book_data["daily_pages"] = 0
                                group_books_ref.update({book_name: book_data})
                                logger.info(f"Сброшено daily_pages для книги группы {group_id} {book_name} пользователя {user_id}")
                        except ValueError as e:
                            logger.error(f"Недействительная метка времени для сброса книги группы {book_name}: {e}")

        logger.info(f"Всего страниц сегодня для пользователя {user_id} ({username}): {total_pages_today}")

        fines_ref = db.collection(f"private/{user_id}/user_fines")
        user_fines = fines_ref.document(username).get().to_dict() or {"fines": {}, "user_name": username, "daily_pages": 0}
        user_fines["daily_pages"] = total_pages_today
        fines_ref.document(username).set(user_fines)

        report = "Ежедневный отчет о чтении\n\n"
        report += f"📅 Дата: {start_of_day.strftime('%d.%m.%Y')} | {day_count}\n\n"
        if total_pages_today > 0:
            report += f"✅ {username}: {total_pages_today} страниц\n"
        else:
            fine_date = start_of_day.strftime('%Y-%m-%d')
            user_fines["fines"][fine_date] = user_fines["fines"].get(fine_date, 0) + 10
            user_fines["daily_pages"] = 0
            fines_ref.document(username).set(user_fines)
            report += f"❌ {username}\n"
            report += f"Отладка: Сегодня не записано страниц. Проверьте /profile или Firebase.\n"

        if user_data["report_mode"] == "private":
            try:
                await context.bot.send_message(chat_id=user_id, text=report)
                logger.info(f"Отправлен личный ежедневный отчет пользователю {user_id}")
            except Exception as e:
                logger.error(f"Не удалось отправить личный ежедневный отчет пользователю {user_id}: {e}")
        else:
            logger.info(f"Пропуск личного отчета для пользователя {user_id}, так как режим group")

        user_group_data[user_id] = {
            "username": username,
            "group_ids": user_data["group_ids"],
            "total_pages_today": total_pages_today,
            "report_mode": user_data["report_mode"]
        }
        processed_users.add(user_id)

    for group_id, group_name in group_chat_ids.copy().items():
        try:
            await context.bot.get_chat(group_id)
        except Forbidden:
            logger.error(f"Бот был удален из группы {group_name} (ID: {group_id})")
            group_chat_ids.pop(group_id, None)
            db.collection("groups").document(str(group_id)).delete()
            continue
        except Exception as e:
            logger.error(f"Ошибка при проверке группы {group_id}: {e}")
            continue

        logger.info(f"Генерация сводного отчета для группы {group_name} (ID: {group_id})")
        report = f"Ежедневный отчет о чтении для {group_name}\n\n"
        report += f"📅 Дата: {start_of_day.strftime('%d.%m.%Y')} | {day_count}\n\n"
        readers_today = []
        non_readers = []

        for user_id, data in user_group_data.items():
            if data["report_mode"] == "group" and str(group_id) in [str(gid) for gid in data["group_ids"]]:
                try:
                    chat_member = await context.bot.get_chat_member(chat_id=group_id, user_id=int(user_id))
                    if chat_member.status in ["member", "administrator", "creator"]:
                        username = data["username"]
                        total_pages = data["total_pages_today"]
                        if total_pages > 0:
                            readers_today.append(f"✅ {username}: {total_pages} страниц")
                        else:
                            non_readers.append(f"❌ {username}")
                        logger.info(f"Пользователь {user_id} ({username}) включен в сводный отчет для группы {group_id}: {total_pages} страниц")
                except Exception as e:
                    logger.error(f"Ошибка при проверке членства для пользователя {user_id} в группе {group_id}: {e}")

        if readers_today:
            report += "Читатели сегодня:\n" + "\n".join(readers_today) + "\n"
        else:
            report += "Сегодня нет читателей.\n"
        if non_readers:
            report += "\nНе читали сегодня:\n" + "\n".join(non_readers) + "\n"
        if not readers_today and not non_readers:
            report += "😔 Сегодня нет активности.\n"

        try:
            await context.bot.send_message(chat_id=group_id, text=report)
            logger.info(f"Сводный отчет отправлен в группу {group_name} (ID: {group_id})")
        except Exception as e:
            logger.error(f"Не удалось отправить сводный отчет в группу {group_id}: {e}")

async def send_fines_report(context):
    now = datetime.now(ZoneInfo("Asia/Dushanbe"))
    report_date = now.strftime('%d.%m.%Y')
    day_count = get_day_number()
    group_chat_ids = load_group_chat_ids()
    user_modes = load_user_modes()

    for group_id, group_name in group_chat_ids.copy().items():
        try:
            await context.bot.get_chat(group_id)
        except Forbidden:
            logger.error(f"Бот был удален из группы {group_name} (ID: {group_id})")
            group_chat_ids.pop(group_id, None)
            db.collection("groups").document(str(group_id)).delete()
            continue
        except Exception as e:
            logger.error(f"Ошибка при проверке группы {group_id}: {e}")
            continue

        fines_report = f"Ежедневный отчет о штрафах для {group_name}\n\n"
        fines_report += f"📅 Дата: {report_date} | {day_count}\n\n"
        users_with_fines = False
        for user_id, user_data in user_modes.items():
            if user_data.get("report_mode", "private") == "group":
                if "group_ids" not in user_data:
                    user_data["group_ids"] = []
                    update_user_mode(user_id, user_data)
                try:
                    chat_member = await context.bot.get_chat_member(chat_id=group_id, user_id=user_id)
                    if chat_member.status in ["member", "administrator", "creator"] and group_id in user_data["group_ids"]:
                        fines_ref = db.collection(f"private/{user_id}/user_fines")
                        fines_docs = fines_ref.stream()
                        for doc in fines_docs:
                            user_fines = doc.to_dict()
                            username = user_fines.get("user_name", "Неизвестный")
                            fines = user_fines.get("fines", {})
                            if fines:
                                total_fines = sum(fines.values())
                                fines_report += f"❌ {username}: -{total_fines} TJS\n"
                                users_with_fines = True
                except Exception as e:
                    logger.error(f"Ошибка при проверке членства для пользователя {user_id} в группе {group_id}: {e}")
        if not users_with_fines:
            fines_report += "🎉 Сегодня нет неоплаченных штрафов!\n"
        try:
            await context.bot.send_message(chat_id=group_id, text=fines_report)
            logger.info(f"Отчет о штрафах отправлен в группу {group_name} (ID: {group_id})")
        except Exception as e:
            logger.error(f"Не удалось отправить отчет о штрафах в группу {group_id}: {e}")

    private_users = set(doc.id for doc in db.collection("private").stream())
    for user_id in private_users:
        user_data = user_modes.get(int(user_id), {"group_ids": [], "report_mode": "private"})
        if user_data.get("report_mode", "private") == "private":
            fines_report = "Ежедневный отчет о штрафах (Личный)\n\n"
            fines_report += f"📅 Дата: {report_date} | {day_count}\n\n"
            fines_ref = db.collection(f"private/{user_id}/user_fines")
            fines_doc = fines_ref.stream()
            users_with_fines = False
            for doc in fines_doc:
                user_fines = doc.to_dict()
                username = user_fines.get("user_name", "Неизвестный")
                fines = user_fines.get("fines", {})
                if fines:
                    total_fines = sum(fines.values())
                    fines_report += f"❌ {username}: -{total_fines} TJS\n"
                    users_with_fines = True
            if not users_with_fines:
                fines_report += "🎉 Сегодня нет неоплаченных штрафов!\n"
            try:
                await context.bot.send_message(chat_id=user_id, text=fines_report)
                logger.info(f"Отчет о штрафах отправлен пользователю {user_id}")
            except Exception as e:
                logger.error(f"Не удалось отправить отчет о штрафах пользователю {user_id}: {e}")

async def send_reading_reminder(context):
    job = context.job
    user_id = job.data["user_id"]
    username = job.data["username"]

    try:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"⏰ {username}, Пора читать! Прочитайте книгу и обновите прогресс с помощью /book 📚"
        )
        logger.info(f"Отправлено напоминание о чтении пользователю {user_id} в личный чат")
    except Exception as e:
        logger.error(f"Не удалось отправить напоминание о чтении пользователю {user_id} в личный чат: {e}")

def schedule_daily_report(application):
    tajikistan_tz = ZoneInfo("Asia/Dushanbe")
    application.job_queue.run_daily(
        send_daily_report,
        time=time(16, 20, tzinfo=tajikistan_tz),
    )
    application.job_queue.run_daily(
        send_fines_report,
        time=time(16, 21, tzinfo=tajikistan_tz),
    )

def schedule_reading_reminders(application):
    tajikistan_tz = ZoneInfo("Asia/Dushanbe")
    current_jobs = application.job_queue.get_jobs_by_name("reading_reminder")
    for job in current_jobs:
        job.schedule_removal()

    user_habits_docs = db.collection("user_habits").stream()
    for doc in user_habits_docs:
        user_id = doc.id
        habit_data = doc.to_dict()
        reminder_time = habit_data.get("reminder_time")
        username = habit_data.get("user_name", f"Пользователь_{user_id}")
        
        if reminder_time:
            try:
                hour, minute = map(int, reminder_time.split(":"))
                scheduled_time = time(hour=hour, minute=minute, tzinfo=tajikistan_tz)
                application.job_queue.run_daily(
                    send_reading_reminder,
                    scheduled_time,
                    name="reading_reminder",
                    data={"user_id": user_id, "username": username},
                )
                logger.info(f"Запланировано напоминание о чтении для пользователя {user_id} на {reminder_time}")
            except ValueError as e:
                logger.error(f"Недействительный формат времени напоминания для пользователя {user_id}: {reminder_time}, ошибка: {e}")