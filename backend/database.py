import os
import sqlite3
from datetime import datetime

# Chemin absolu vers chatprod.db dans le dossier backend/
DB_PATH = os.path.join(os.path.dirname(__file__), "chatprod.db")


def get_connection():
    """Ouvre une connexion SQLite avec accès aux colonnes par nom."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Crée les 3 tables (users, messages, tasks) si elles n'existent pas."""
    conn = get_connection()
    cursor = conn.cursor()

    # Table des comptes utilisateurs
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    # Table des messages 1-à-1
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    # Table des tâches partagées entre deux utilisateurs
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'To do',
            date TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()


# --- Fonctions utilisateurs ---

def create_user(username: str, password_hash: str):
    """Insère un nouvel utilisateur. Retourne None si le nom existe déjà."""
    conn = get_connection()
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        cursor = conn.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, password_hash, created_at),
        )
        conn.commit()
        return {"id": cursor.lastrowid, "username": username, "created_at": created_at}
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()


def get_user_by_username(username: str):
    """Récupère un utilisateur par son nom (pour la connexion)."""
    conn = get_connection()
    row = conn.execute(
        "SELECT id, username, password_hash, created_at FROM users WHERE username = ?",
        (username,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_user_by_id(user_id: int):
    """Récupère un utilisateur par son id (sans le mot de passe)."""
    conn = get_connection()
    row = conn.execute(
        "SELECT id, username, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_other_users(current_user_id: int):
    """Liste tous les utilisateurs inscrits sauf l'utilisateur connecté."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, username FROM users WHERE id != ? ORDER BY username ASC",
        (current_user_id,),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


# --- Fonctions messages ---

def create_message(sender_id: int, receiver_id: int, content: str):
    """Enregistre un message dans SQLite et retourne ses infos complètes."""
    conn = get_connection()
    created_at = datetime.now().strftime("%H:%M")
    cursor = conn.execute(
        "INSERT INTO messages (sender_id, receiver_id, content, created_at) VALUES (?, ?, ?, ?)",
        (sender_id, receiver_id, content, created_at),
    )
    conn.commit()
    msg_id = cursor.lastrowid

    # On joint avec users pour récupérer le nom de l'expéditeur
    row = conn.execute(
        """
        SELECT m.id, m.sender_id, m.receiver_id, m.content, m.created_at, u.username AS sender_username
        FROM messages m
        JOIN users u ON m.sender_id = u.id
        WHERE m.id = ?
        """,
        (msg_id,),
    ).fetchone()
    conn.close()
    return dict(row)


def get_conversation_messages(user1_id: int, user2_id: int):
    """Charge l'historique 1-à-1 entre user1 et user2 dans l'ordre chronologique."""
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT m.id, m.sender_id, m.receiver_id, m.content, m.created_at, u.username AS sender_username
        FROM messages m
        JOIN users u ON m.sender_id = u.id
        WHERE (m.sender_id = ? AND m.receiver_id = ?)
           OR (m.sender_id = ? AND m.receiver_id = ?)
        ORDER BY m.id ASC
        """,
        (user1_id, user2_id, user2_id, user1_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


# --- Fonctions tâches partagées ---

def create_task(sender_id: int, receiver_id: int, title: str, date: str = ""):
    """Crée une tâche partagée avec le statut initial 'To do'."""
    conn = get_connection()
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor = conn.execute(
        """
        INSERT INTO tasks (sender_id, receiver_id, title, status, date, created_at)
        VALUES (?, ?, ?, 'To do', ?, ?)
        """,
        (sender_id, receiver_id, title, date, created_at),
    )
    conn.commit()
    task_id = cursor.lastrowid
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    conn.close()
    return dict(row)


def get_conversation_tasks(user1_id: int, user2_id: int):
    """Récupère les tâches liées à la conversation entre deux utilisateurs."""
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT * FROM tasks
        WHERE (sender_id = ? AND receiver_id = ?)
           OR (sender_id = ? AND receiver_id = ?)
        ORDER BY id ASC
        """,
        (user1_id, user2_id, user2_id, user1_id),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_task_by_id(task_id: int):
    """Récupère une tâche par son id."""
    conn = get_connection()
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_task_status(task_id: int, status: str):
    """Met à jour le statut ('To do' ou 'Done') d'une tâche."""
    conn = get_connection()
    conn.execute("UPDATE tasks SET status = ? WHERE id = ?", (status, task_id))
    conn.commit()
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_task(task_id: int):
    """Supprime une tâche par son id."""
    conn = get_connection()
    cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    conn.commit()
    conn.close()
    return cursor.rowcount > 0
