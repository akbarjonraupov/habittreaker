from bot.config import db, load_group_chat_ids, logger

def migrate_group_data():
    group_chat_ids = load_group_chat_ids()
    for group_id in group_chat_ids:
        # Миграция книг
        user_books_ref = db.collection(f"groups/{group_id}/user_books").stream()
        for doc in user_books_ref:
            user_id = doc.id
            user_books = doc.to_dict()
            if user_books:
                private_books_ref = db.collection(f"private/{user_id}/user_books").document(user_id)
                private_books_doc = private_books_ref.get()
                private_books = private_books_doc.to_dict() or {}
                private_books.update(user_books)
                private_books_ref.set(private_books)
                logger.info(f"Migrated books for user {user_id} from group {group_id} to private")
            # Удаляем старый документ
            db.collection(f"groups/{group_id}/user_books").document(user_id).delete()
            logger.info(f"Deleted old books document for user {user_id} in group {group_id}")

        # Миграция штрафов
        user_fines_ref = db.collection(f"groups/{group_id}/user_fines").stream()
        for doc in user_fines_ref:
            username = doc.id
            user_fines = doc.to_dict()
            if user_fines:
                # Предполагаем, что user_id можно получить из user_fines или нужно сопоставить
                # Если user_id неизвестен, нужно дополнительно хранить user_id в user_fines
                for private_user_id in db.collection("private").stream():
                    private_user_id = private_user_id.id
                    private_fines_ref = db.collection(f"private/{private_user_id}/user_fines").document(username)
                    private_fines_doc = private_fines_ref.get()
                    if private_fines_doc.exists and private_fines_doc.to_dict().get("user_name") == username:
                        private_fines = private_fines_doc.to_dict() or {}
                        private_fines.update(user_fines)
                        private_fines_ref.set(private_fines)
                        logger.info(f"Migrated fines for user {username} from group {group_id} to private/{private_user_id}")
                        break
            # Удаляем старый документ
            db.collection(f"groups/{group_id}/user_fines").document(username).delete()
            logger.info(f"Deleted old fines document for user {username} in group {group_id}")

        # Миграция завершенных книг
        completed_books_ref = db.collection(f"groups/{group_id}/completed_books").stream()
        for doc in completed_books_ref:
            user_id = doc.id
            completed_books = doc.to_dict()
            if completed_books:
                private_completed_ref = db.collection(f"private/{user_id}/completed_books").document(user_id)
                private_completed_doc = private_completed_ref.get()
                private_completed = private_completed_doc.to_dict() or {}
                private_completed.update(completed_books)
                private_completed_ref.set(private_completed)
                logger.info(f"Migrated completed books for user {user_id} from group {group_id} to private")
            # Удаляем старый документ
            db.collection(f"groups/{group_id}/completed_books").document(user_id).delete()
            logger.info(f"Deleted old completed books document for user {user_id} in group {group_id}")

if __name__ == "__main__":
    migrate_group_data()