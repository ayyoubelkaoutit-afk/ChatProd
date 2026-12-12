import os
import sys

# Permet de lancer uvicorn depuis backend/ ou depuis la racine du projet
sys.path.append(os.path.dirname(__file__))

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from auth import create_token, get_current_user, hash_password, verify_password, verify_token
from database import (
    create_message,
    create_task,
    create_user,
    delete_task,
    get_conversation_messages,
    get_conversation_tasks,
    get_other_users,
    get_task_by_id,
    get_user_by_id,
    get_user_by_username,
    init_db,
    update_task_status,
)

# Initialisation de la base SQLite au démarrage
init_db()

app = FastAPI(title="ChatProd")

# Autorise les appels depuis le navigateur en local
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")

# Stocke les connexions WebSocket actives par user_id
active_connections: dict[int, list[WebSocket]] = {}


async def send_to_user(user_id: int, payload: dict):
    """Envoie un message JSON temps réel à toutes les sessions d'un utilisateur."""
    sockets = active_connections.get(user_id, [])
    for ws in list(sockets):
        try:
            await ws.send_json(payload)
        except Exception:
            if ws in sockets:
                sockets.remove(ws)


# --- Modèles de données reçues par l'API ---

class AuthBody(BaseModel):
    username: str
    password: str


class TaskCreateBody(BaseModel):
    receiver_id: int
    title: str
    date: str = ""


class TaskUpdateBody(BaseModel):
    status: str


# --- Routes pour servir le frontend ---

@app.get("/")
def serve_index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


@app.get("/style.css")
def serve_css():
    return FileResponse(os.path.join(FRONTEND_DIR, "style.css"))


@app.get("/app.js")
def serve_js():
    return FileResponse(os.path.join(FRONTEND_DIR, "app.js"))


# --- Routes d'authentification ---

@app.post("/api/register")
def register(body: AuthBody):
    username = body.username.strip()
    password = body.password.strip()
    if not username or not password:
        raise HTTPException(status_code=400, detail="Nom et mot de passe obligatoires")

    user = create_user(username, hash_password(password))
    if not user:
        raise HTTPException(status_code=400, detail="Ce nom d'utilisateur existe déjà")
    return {"message": "Compte créé avec succès", "user": user}


@app.post("/api/login")
def login(body: AuthBody):
    username = body.username.strip()
    user = get_user_by_username(username)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Identifiants invalides")

    token = create_token(user["id"])
    return {
        "token": token,
        "user": {"id": user["id"], "username": user["username"]},
    }


@app.get("/api/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return current_user


# --- Routes utilisateurs et messages ---

@app.get("/api/users")
def list_users(current_user: dict = Depends(get_current_user)):
    return get_other_users(current_user["id"])


@app.get("/api/messages/{peer_id}")
def list_messages(peer_id: int, current_user: dict = Depends(get_current_user)):
    return get_conversation_messages(current_user["id"], peer_id)


# --- Routes tâches partagées ---

@app.get("/api/tasks/{peer_id}")
def list_tasks(peer_id: int, current_user: dict = Depends(get_current_user)):
    return get_conversation_tasks(current_user["id"], peer_id)


@app.post("/api/tasks")
async def add_task(body: TaskCreateBody, current_user: dict = Depends(get_current_user)):
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Le titre de la tâche est obligatoire")

    task = create_task(current_user["id"], body.receiver_id, title, body.date.strip())
    payload = {"type": "task_created", "task": task}
    await send_to_user(task["sender_id"], payload)
    await send_to_user(task["receiver_id"], payload)
    return task


@app.patch("/api/tasks/{task_id}")
async def patch_task(task_id: int, body: TaskUpdateBody, current_user: dict = Depends(get_current_user)):
    if body.status not in ("To do", "Done"):
        raise HTTPException(status_code=400, detail="Statut invalide (To do ou Done)")

    task = get_task_by_id(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Tâche introuvable")
    if current_user["id"] not in (task["sender_id"], task["receiver_id"]):
        raise HTTPException(status_code=403, detail="Accès refusé")

    updated = update_task_status(task_id, body.status)
    payload = {"type": "task_updated", "task": updated}
    await send_to_user(updated["sender_id"], payload)
    await send_to_user(updated["receiver_id"], payload)
    return updated


@app.delete("/api/tasks/{task_id}")
async def remove_task(task_id: int, current_user: dict = Depends(get_current_user)):
    task = get_task_by_id(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Tâche introuvable")
    if current_user["id"] not in (task["sender_id"], task["receiver_id"]):
        raise HTTPException(status_code=403, detail="Accès refusé")

    delete_task(task_id)
    payload = {
        "type": "task_deleted",
        "task_id": task_id,
        "sender_id": task["sender_id"],
        "receiver_id": task["receiver_id"],
    }
    await send_to_user(task["sender_id"], payload)
    await send_to_user(task["receiver_id"], payload)
    return {"deleted": True, "id": task_id}


# --- WebSocket temps réel protégé par token ---

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    token = websocket.query_params.get("token", "")
    user = verify_token(token)
    if not user:
        await websocket.close(code=1008)
        return

    user_id = user["id"]
    await websocket.accept()
    active_connections.setdefault(user_id, []).append(websocket)

    try:
        while True:
            data = await websocket.receive_json()
            receiver_id = data.get("receiver_id")
            content = str(data.get("content", "")).strip()

            if not receiver_id or not content:
                continue
            if not get_user_by_id(int(receiver_id)):
                continue

            # Sauvegarde en base SQLite puis diffusion aux 2 utilisateurs
            msg = create_message(user_id, int(receiver_id), content)
            payload = {"type": "new_message", "message": msg}
            await send_to_user(user_id, payload)
            if int(receiver_id) != user_id:
                await send_to_user(int(receiver_id), payload)
    except WebSocketDisconnect:
        if websocket in active_connections.get(user_id, []):
            active_connections[user_id].remove(websocket)
