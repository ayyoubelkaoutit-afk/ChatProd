// État global simple de l'application
let authMode = "login"; // "login" ou "register"
let token = localStorage.getItem("chatprod_token");
let currentUser = null;
let selectedPeer = null;
let socket = null;

// Récupération des éléments DOM principaux
const authView = document.getElementById("auth-view");
const chatView = document.getElementById("chat-view");
const tabLogin = document.getElementById("tab-login");
const tabRegister = document.getElementById("tab-register");
const authForm = document.getElementById("auth-form");
const authSubmit = document.getElementById("auth-submit");
const authFeedback = document.getElementById("auth-feedback");

const currentUserLabel = document.getElementById("current-user-label");
const logoutBtn = document.getElementById("logout-btn");
const usersList = document.getElementById("users-list");
const chatHeader = document.getElementById("chat-header");
const messagesList = document.getElementById("messages-list");
const messageForm = document.getElementById("message-form");
const messageInput = document.getElementById("message-input");

const tasksSection = document.getElementById("tasks-section");
const showTaskFormBtn = document.getElementById("show-task-form-btn");
const taskForm = document.getElementById("task-form");
const taskTitleInput = document.getElementById("task-title-input");
const taskDateInput = document.getElementById("task-date-input");
const tasksList = document.getElementById("tasks-list");

// --- Basculement Connexion / Inscription ---

tabLogin.addEventListener("click", function () {
    authMode = "login";
    tabLogin.classList.add("active");
    tabRegister.classList.remove("active");
    authSubmit.textContent = "Se connecter";
    authFeedback.textContent = "";
});

tabRegister.addEventListener("click", function () {
    authMode = "register";
    tabRegister.classList.add("active");
    tabLogin.classList.remove("active");
    authSubmit.textContent = "Créer un compte";
    authFeedback.textContent = "";
});

// --- Soumission du formulaire d'authentification ---

authForm.addEventListener("submit", async function (event) {
    event.preventDefault();
    const username = document.getElementById("auth-username").value.trim();
    const password = document.getElementById("auth-password").value.trim();

    const url = authMode === "register" ? "/api/register" : "/api/login";
    const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: username, password: password }),
    });
    const data = await response.json();

    if (!response.ok) {
        authFeedback.className = "feedback error";
        authFeedback.textContent = data.detail || "Erreur";
        return;
    }

    if (authMode === "register") {
        // Après inscription, on bascule sur Connexion pour valider le flux
        authFeedback.className = "feedback success";
        authFeedback.textContent = "Compte créé ! Vous pouvez vous connecter.";
        tabLogin.click();
        return;
    }

    // Sauvegarde du token pour persister la session après rafraîchissement
    token = data.token;
    currentUser = data.user;
    localStorage.setItem("chatprod_token", token);
    enterChat();
});

// --- Déconnexion ---

logoutBtn.addEventListener("click", function () {
    localStorage.removeItem("chatprod_token");
    token = null;
    currentUser = null;
    selectedPeer = null;
    if (socket) {
        socket.close();
        socket = null;
    }
    chatView.classList.add("hidden");
    authView.classList.remove("hidden");
});

// --- Démarrage de l'espace de chat ---

async function enterChat() {
    authView.classList.add("hidden");
    chatView.classList.remove("hidden");
    currentUserLabel.textContent = "Connecté : " + currentUser.username;

    await loadUsers();
    connectWebSocket();
}

// --- Chargement des utilisateurs inscrits (sans soi-même) ---

async function loadUsers() {
    const response = await fetch("/api/users", {
        headers: { Authorization: "Bearer " + token },
    });
    const users = await response.json();

    usersList.innerHTML = "";
    users.forEach(function (user) {
        const li = document.createElement("li");
        li.className = "user-item";
        if (selectedPeer && selectedPeer.id === user.id) {
            li.classList.add("active");
        }
        li.textContent = user.username;
        li.addEventListener("click", function () {
            selectPeer(user);
        });
        usersList.appendChild(li);
    });
}

// --- Sélection d'un interlocuteur 1-à-1 ---

async function selectPeer(peer) {
    selectedPeer = peer;
    chatHeader.textContent = "Conversation avec " + peer.username;
    messageForm.classList.remove("hidden");
    tasksSection.classList.remove("hidden");

    await loadUsers();
    await loadMessages(peer.id);
    await loadTasks(peer.id);
}

// --- Chargement et affichage des messages depuis SQLite ---

async function loadMessages(peerId) {
    const response = await fetch("/api/messages/" + peerId, {
        headers: { Authorization: "Bearer " + token },
    });
    const messages = await response.json();

    messagesList.innerHTML = "";
    messages.forEach(appendMessage);
}

function appendMessage(msg) {
    const isSent = msg.sender_id === currentUser.id;
    const bubble = document.createElement("div");
    bubble.className = "message-bubble " + (isSent ? "message-sent" : "message-received");

    const meta = document.createElement("div");
    meta.className = "message-meta";
    meta.textContent = msg.sender_username + " • " + msg.created_at;

    const text = document.createElement("div");
    text.className = "message-content";
    text.textContent = msg.content;

    // Convertisseur simple message -> tâche en 1 clic
    const toTaskBtn = document.createElement("button");
    toTaskBtn.className = "msg-to-task-btn";
    toTaskBtn.type = "button";
    toTaskBtn.textContent = "+ Tâche";
    toTaskBtn.addEventListener("click", function () {
        createTask(msg.content, "");
    });

    bubble.appendChild(meta);
    bubble.appendChild(text);
    bubble.appendChild(toTaskBtn);
    messagesList.appendChild(bubble);
    messagesList.scrollTop = messagesList.scrollHeight;
}

// --- Envoi d'un message via WebSocket ---

messageForm.addEventListener("submit", function (event) {
    event.preventDefault();
    const content = messageInput.value.trim();
    if (!content || !selectedPeer || !socket) {
        return;
    }

    socket.send(JSON.stringify({
        receiver_id: selectedPeer.id,
        content: content,
    }));
    messageInput.value = "";
});

// --- Gestion des tâches partagées ---

showTaskFormBtn.addEventListener("click", function () {
    taskForm.classList.toggle("hidden");
    taskTitleInput.focus();
});

taskForm.addEventListener("submit", async function (event) {
    event.preventDefault();
    const title = taskTitleInput.value.trim();
    const date = taskDateInput.value;
    if (!title || !selectedPeer) {
        return;
    }

    await createTask(title, date);
    taskTitleInput.value = "";
    taskDateInput.value = "";
    taskForm.classList.add("hidden");
});

async function createTask(title, date) {
    await fetch("/api/tasks", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            Authorization: "Bearer " + token,
        },
        body: JSON.stringify({
            receiver_id: selectedPeer.id,
            title: title,
            date: date,
        }),
    });
}

async function loadTasks(peerId) {
    const response = await fetch("/api/tasks/" + peerId, {
        headers: { Authorization: "Bearer " + token },
    });
    const tasks = await response.json();

    tasksList.innerHTML = "";
    tasks.forEach(renderTask);
}

function renderTask(task) {
    const li = document.createElement("li");
    li.className = "task-item";
    li.id = "task-" + task.id;

    const left = document.createElement("div");
    left.className = "task-left";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = task.status === "Done";
    checkbox.addEventListener("change", function () {
        const newStatus = checkbox.checked ? "Done" : "To do";
        fetch("/api/tasks/" + task.id, {
            method: "PATCH",
            headers: {
                "Content-Type": "application/json",
                Authorization: "Bearer " + token,
            },
            body: JSON.stringify({ status: newStatus }),
        });
    });

    const titleSpan = document.createElement("span");
    titleSpan.textContent = task.title;
    if (task.status === "Done") {
        titleSpan.classList.add("task-done");
    }

    left.appendChild(checkbox);
    left.appendChild(titleSpan);

    if (task.date) {
        const dateSpan = document.createElement("span");
        dateSpan.className = "task-date";
        dateSpan.textContent = "(" + task.date + ")";
        left.appendChild(dateSpan);
    }

    const deleteBtn = document.createElement("button");
    deleteBtn.className = "task-delete-btn";
    deleteBtn.type = "button";
    deleteBtn.textContent = "✕";
    deleteBtn.addEventListener("click", function () {
        fetch("/api/tasks/" + task.id, {
            method: "DELETE",
            headers: { Authorization: "Bearer " + token },
        });
    });

    li.appendChild(left);
    li.appendChild(deleteBtn);
    tasksList.appendChild(li);
}

// --- Connexion WebSocket temps réel ---

function belongsToCurrentChat(senderId, receiverId) {
    if (!selectedPeer || !currentUser) {
        return false;
    }
    return (
        (senderId === currentUser.id && receiverId === selectedPeer.id) ||
        (senderId === selectedPeer.id && receiverId === currentUser.id)
    );
}

function connectWebSocket() {
    const protocol = location.protocol === "https:" ? "wss://" : "ws://";
    socket = new WebSocket(protocol + location.host + "/ws?token=" + token);

    socket.addEventListener("message", function (event) {
        const data = JSON.parse(event.data);

        if (data.type === "new_message") {
            const msg = data.message;
            if (belongsToCurrentChat(msg.sender_id, msg.receiver_id)) {
                appendMessage(msg);
            }
        }

        if (data.type === "task_created") {
            const task = data.task;
            if (belongsToCurrentChat(task.sender_id, task.receiver_id)) {
                renderTask(task);
            }
        }

        if (data.type === "task_updated" || data.type === "task_deleted") {
            const obj = data.task || data;
            if (belongsToCurrentChat(obj.sender_id, obj.receiver_id)) {
                loadTasks(selectedPeer.id);
            }
        }
    });
}

// --- Restauration automatique de la session après rafraîchissement ---

async function initSession() {
    if (!token) {
        return;
    }
    const response = await fetch("/api/me", {
        headers: { Authorization: "Bearer " + token },
    });
    if (!response.ok) {
        localStorage.removeItem("chatprod_token");
        token = null;
        return;
    }
    currentUser = await response.json();
    enterChat();
}

initSession();
