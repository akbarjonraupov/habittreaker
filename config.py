# bot/config.py
from firebase.config import db
import logging

# Настройка базового логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO  # Общий уровень для всех логгеров
)
logger = logging.getLogger(__name__)  # Логгер для твоего модуля

# Отключение логов httpx
logging.getLogger("httpx").setLevel(logging.CRITICAL)  # Логи httpx только для критических ошибок

# Установка уровня WARNING для apscheduler
logging.getLogger("apscheduler").setLevel(logging.WARNING)  # Только предупреждения и ошибки

def load_group_chat_ids():
    """Загружает группы из Firebase."""
    try:
        groups_ref = db.collection("groups").stream()
        group_chat_ids = {}
        for doc in groups_ref:
            doc_data = doc.to_dict()
            chat_id = int(doc.id)
            group_name = doc_data.get("group_name", f"Group_{chat_id}")
            group_chat_ids[chat_id] = group_name
            logger.info(f"Loaded group: {chat_id} - {group_name}")
        if not group_chat_ids:
            logger.info("No groups found in Firebase 'groups' collection.")
        return group_chat_ids
    except Exception as e:
        logger.error(f"Error loading group_chat_ids from Firebase: {e}")
        return {}

def update_group_chat_id(chat_id, group_name):
    """Обновляет или добавляет группу в Firebase."""
    try:
        db.collection("groups").document(str(chat_id)).set({"group_name": group_name})
        logger.info(f"Updated group in Firebase: {chat_id} - {group_name}")
    except Exception as e:
        logger.error(f"Error updating group_chat_id in Firebase: {e}")

def load_user_modes():
    """Загружает режимы пользователей из Firebase."""
    try:
        modes_ref = db.collection("user_modes").stream()
        user_modes = {}
        for doc in modes_ref:
            user_id = int(doc.id)
            mode_data = doc.to_dict()
            user_modes[user_id] = mode_data
            logger.info(f"Loaded user mode: {user_id} - {mode_data}")
        if not user_modes:
            logger.info("No user modes found in Firebase 'user_modes' collection.")
        return user_modes
    except Exception as e:
        logger.error(f"Error loading user_modes from Firebase: {e}")
        return {}

def update_user_mode(user_id, mode_data):
    """Обновляет или добавляет режим пользователя в Firebase."""
    try:
        db.collection("user_modes").document(str(user_id)).set(mode_data)
        logger.info(f"Updated user mode in Firebase: {user_id} - {mode_data}")
    except Exception as e:
        logger.error(f"Error updating user_mode in Firebase: {e}")