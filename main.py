from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters
from bot.commands import start, book, button_handler, text_handler, profile, page, habitread, help, penalty, welcome_new_member 
from bot.scheduler import schedule_daily_report, schedule_reading_reminders
import os
from dotenv import load_dotenv

load_dotenv()

# BOT TOKEN
TOKEN = "7844888217:AAEs_j0N__eR7f8rsUw-rJZF2toSR6ZpHq8"

def main():
    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("book", book))
    application.add_handler(CommandHandler("page", page))
    application.add_handler(CallbackQueryHandler(button_handler)) 
    application.add_handler(CommandHandler("profile", profile))
    application.add_handler(CommandHandler("habitread", habitread))
    application.add_handler(CommandHandler("help", help))
    application.add_handler(CommandHandler("penalty", penalty))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND | filters.PHOTO, text_handler))
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_member))

    # Планируем задачи
    schedule_daily_report(application)
    schedule_reading_reminders(application)

    # Запускаем бота
    application.run_polling()

if __name__ == "__main__":
    print("=" * 50)
    print("БОТ ЗАПУЩЕН | INC SILK ROAD PROFESSIONALS")
    print("=" * 50)
    main()