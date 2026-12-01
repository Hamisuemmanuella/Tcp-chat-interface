const loginScreen = document.getElementById("login-screen");
const chatScreen = document.getElementById("chat-screen");

const loginForm = document.getElementById("login-form");
const usernameInput = document.getElementById("username");
const passwordInput = document.getElementById("password");
const loginError = document.getElementById("login-error");
const joinButton = document.getElementById("join-button");
const authToggle = document.getElementById("auth-toggle");

const groupList = document.getElementById("group-list");
const createGroupForm = document.getElementById("create-group-form");
const groupNameInput = document.getElementById("group-name");
const groupMembersInput = document.getElementById("group-members");
const groupError = document.getElementById("group-error");
const activeGroupName = document.getElementById("active-group-name");
const activeGroupHint = document.getElementById("active-group-hint");

const messagesContainer = document.getElementById("messages");
const messageForm = document.getElementById("message-form");
const messageInput = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");
const recordButton = document.getElementById("record-button");

const displayUsername = document.getElementById("display-username");
const userAvatar = document.getElementById("user-avatar");
const logoutButton = document.getElementById("logout-button");
const connectionLabel = document.getElementById("connection-label");
const statusIndicator = document.getElementById("status-indicator");

let socket = null;
let currentUsername = "";
let authMode = "login";
let joined = false;
let groups = [];
let activeGroupId = null;
let mediaRecorder = null;
let recordingStream = null;
let recordingChunks = [];
let recordingStartedAt = 0;
let recordingTimeout = null;
const pendingAudio = new Map();
const audioUrls = [];


function updateConnectionStatus(status, connected) {
    connectionLabel.textContent = status;
    statusIndicator.classList.toggle("disconnected", !connected);
}


function showLoginError(message) {
    loginError.textContent = message;
    joinButton.disabled = false;
}


function showGroupError(message) {
    groupError.textContent = message;
}


function showChatScreen() {
    loginScreen.hidden = true;
    chatScreen.hidden = false;
    displayUsername.textContent = currentUsername;
    userAvatar.textContent = currentUsername.charAt(0).toUpperCase();
    updateConnectionStatus("Connected", true);
}


function clearMessages() {
    messagesContainer.replaceChildren();
}


function showEmptyState(message) {
    clearMessages();
    const emptyState = document.createElement("div");
    emptyState.className = "empty-state";

    const heading = document.createElement("h2");
    heading.textContent = message;
    emptyState.appendChild(heading);
    messagesContainer.appendChild(emptyState);
}


function displaySystemMessage(message) {
    const element = document.createElement("div");
    element.className = "system-message";
    element.textContent = message;
    messagesContainer.appendChild(element);
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}


function displayChatMessage(message) {
    const emptyState = messagesContainer.querySelector(".empty-state");
    if (emptyState) {
        emptyState.remove();
    }

    const messageElement = document.createElement("div");
    messageElement.className = "message";
    if (message.username === currentUsername) {
        messageElement.classList.add("own");
    }

    const messageMeta = document.createElement("div");
    messageMeta.className = "message-meta";
    messageMeta.textContent = message.username;
    messageElement.appendChild(messageMeta);

    if (message.type === "voice_note") {
        const voiceNote = document.createElement("div");
        voiceNote.className = "voice-note";

        const audio = document.createElement("audio");
        audio.controls = true;
        audio.preload = "none";
        audio.hidden = true;
        audio.dataset.voiceId = message.id;

        const loadButton = document.createElement("button");
        loadButton.type = "button";
        loadButton.textContent = `Load voice note (${Math.ceil(message.duration)}s)`;
        loadButton.addEventListener("click", function() {
            requestVoiceAudio(message.id, audio, loadButton);
        });

        voiceNote.appendChild(loadButton);
        voiceNote.appendChild(audio);
        messageElement.appendChild(voiceNote);
    } else {
        const bubble = document.createElement("div");
        bubble.className = "message-bubble";
        bubble.textContent = message.text;
        messageElement.appendChild(bubble);
    }

    messagesContainer.appendChild(messageElement);
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}


function requestVoiceAudio(messageId, audio, loadButton) {
    if (!socket || socket.readyState !== WebSocket.OPEN) {
        displaySystemMessage("Your connection to the chat server is closed.");
        return;
    }

    if (pendingAudio.has(messageId)) {
        return;
    }

    pendingAudio.set(messageId, { audio, loadButton });
    loadButton.disabled = true;
    loadButton.textContent = "Loading voice note...";
    socket.send(JSON.stringify({
        type: "get_voice_note",
        message_id: messageId
    }));
}


function renderGroups() {
    groupList.replaceChildren();
    for (const group of groups) {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = `${group.name} (${group.member_count})`;
        button.className = "group-button";
        button.classList.toggle("selected", group.id === activeGroupId);
        button.addEventListener("click", function() {
            selectGroup(group);
        });
        item.appendChild(button);
        groupList.appendChild(item);
    }
}


function selectGroup(group) {
    activeGroupId = group.id;
    activeGroupName.textContent = group.name;
    activeGroupHint.textContent = `${group.member_count} group member(s)`;
    messageInput.disabled = false;
    sendButton.disabled = false;
    recordButton.disabled = false;
    renderGroups();
    showEmptyState("Loading group messages...");

    if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({
            type: "history",
            group_id: activeGroupId
        }));
    }
}


function handleVoiceAudio(payload) {
    const pending = pendingAudio.get(payload.message_id);
    if (!pending) {
        return;
    }

    try {
        const binary = atob(payload.audio);
        const bytes = new Uint8Array(binary.length);
        for (let index = 0; index < binary.length; index += 1) {
            bytes[index] = binary.charCodeAt(index);
        }

        const blob = new Blob([bytes], { type: payload.mime_type });
        const audioUrl = URL.createObjectURL(blob);
        audioUrls.push(audioUrl);
        pending.audio.src = audioUrl;
        pending.audio.hidden = false;
        pending.loadButton.hidden = true;
        pending.audio.load();
    } catch (error) {
        console.error("Could not load voice note:", error);
        pending.loadButton.disabled = false;
        pending.loadButton.textContent = "Retry voice note";
    } finally {
        pendingAudio.delete(payload.message_id);
    }
}


function handleServerMessage(payload) {
    if (payload.type === "error") {
        if (!joined) {
            showLoginError(payload.text);
            authToggle.disabled = false;
            if (socket && socket.readyState === WebSocket.OPEN) {
                socket.close();
            }
        } else {
            showGroupError(payload.text);
            displaySystemMessage(payload.text);
        }
        return;
    }

    if (payload.type === "auth_ok") {
        joined = true;
        currentUsername = payload.username;
        groups = payload.groups;
        showChatScreen();
        renderGroups();
        if (groups.length > 0) {
            selectGroup(groups[0]);
        }
        return;
    }

    if (payload.type === "group_added") {
        groups = payload.groups;
        renderGroups();
        const addedGroup = groups.find((group) => group.id === payload.group.id);
        if (addedGroup) {
            selectGroup(addedGroup);
        }
        return;
    }

    if (payload.type === "groups") {
        groups = payload.groups;
        renderGroups();
        return;
    }

    if (payload.type === "history") {
        if (payload.group_id !== activeGroupId) {
            return;
        }
        clearMessages();
        if (payload.messages.length === 0) {
            showEmptyState("No messages yet. Start the conversation.");
            return;
        }
        for (const message of payload.messages) {
            displayChatMessage(message);
        }
        return;
    }

    if (payload.type === "message") {
        if (payload.message.group_id === activeGroupId) {
            displayChatMessage(payload.message);
        }
        return;
    }

    if (payload.type === "voice_audio") {
        handleVoiceAudio(payload);
    }
}


function websocketUrl() {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    if (window.location.protocol === "https:") {
        return `${protocol}//${window.location.host}/ws`;
    }
    return `${protocol}//${window.location.hostname}:8765`;
}


authToggle.addEventListener("click", function() {
    authMode = authMode === "login" ? "register" : "login";
    joinButton.innerHTML = authMode === "register"
        ? "Create account <span>→</span>"
        : "Sign in <span>→</span>";
    authToggle.textContent = authMode === "register"
        ? "I already have an account"
        : "Create an account";
    passwordInput.autocomplete = authMode === "register"
        ? "new-password"
        : "current-password";
    loginError.textContent = "";
});


loginForm.addEventListener("submit", function(event) {
    event.preventDefault();
    loginError.textContent = "";

    const username = usernameInput.value.trim();
    const password = passwordInput.value;
    if (!username || username.length > 20) {
        showLoginError("Username must contain between 1 and 20 characters.");
        return;
    }
    if (authMode === "register" && password.length < 8) {
        showLoginError("Password must contain at least 8 characters.");
        return;
    }
    if (!password || password.length > 128) {
        showLoginError("Enter a password of no more than 128 characters.");
        return;
    }
    if (
        socket &&
        (
            socket.readyState === WebSocket.CONNECTING ||
            socket.readyState === WebSocket.OPEN
        )
    ) {
        return;
    }

    joinButton.disabled = true;
    authToggle.disabled = true;
    socket = new WebSocket(websocketUrl());
    socket.addEventListener("open", function() {
        socket.send(JSON.stringify({
            type: authMode,
            username,
            password
        }));
    });

    socket.addEventListener("message", function(event) {
        try {
            handleServerMessage(JSON.parse(event.data));
        } catch (error) {
            console.error("Invalid server message:", error);
        }
    });

    socket.addEventListener("error", function() {
        if (!joined) {
            showLoginError("Could not connect to the chat service.");
        }
    });

    socket.addEventListener("close", function() {
        joined = false;
        updateConnectionStatus("Disconnected", false);
        messageInput.disabled = true;
        sendButton.disabled = true;
        recordButton.disabled = true;
        if (!chatScreen.hidden) {
            displaySystemMessage("Your connection to the chat server has closed.");
        } else {
            joinButton.disabled = false;
            authToggle.disabled = false;
        }
    });
});


logoutButton.addEventListener("click", function() {
    if (mediaRecorder) {
        stopRecording();
    }
    if (socket) {
        socket.close();
        socket = null;
    }
    joined = false;
    groups = [];
    activeGroupId = null;
    pendingAudio.clear();
    for (const audioUrl of audioUrls) {
        URL.revokeObjectURL(audioUrl);
    }
    audioUrls.length = 0;
    passwordInput.value = "";
    groupList.replaceChildren();
    clearMessages();
    chatScreen.hidden = true;
    loginScreen.hidden = false;
    updateConnectionStatus("Disconnected", false);
    joinButton.disabled = false;
    authToggle.disabled = false;
});


createGroupForm.addEventListener("submit", function(event) {
    event.preventDefault();
    groupError.textContent = "";

    if (!socket || socket.readyState !== WebSocket.OPEN || !joined) {
        showGroupError("Sign in before creating a group.");
        return;
    }

    const members = groupMembersInput.value
        .split(",")
        .map((username) => username.trim())
        .filter(Boolean);

    socket.send(JSON.stringify({
        type: "create_group",
        name: groupNameInput.value.trim(),
        members
    }));
    groupNameInput.value = "";
    groupMembersInput.value = "";
});


messageForm.addEventListener("submit", function(event) {
    event.preventDefault();
    const text = messageInput.value.trim();
    if (!text) {
        return;
    }
    if (!socket || socket.readyState !== WebSocket.OPEN || !joined || !activeGroupId) {
        displaySystemMessage("Select a group while connected to send a message.");
        return;
    }

    socket.send(JSON.stringify({
        type: "message",
        group_id: activeGroupId,
        text
    }));
    messageInput.value = "";
    messageInput.focus();
});


function blobToBase64(blob) {
    return new Promise(function(resolve, reject) {
        const reader = new FileReader();
        reader.addEventListener("load", function() {
            resolve(String(reader.result).split(",", 2)[1]);
        });
        reader.addEventListener("error", function() {
            reject(reader.error);
        });
        reader.readAsDataURL(blob);
    });
}


function stopRecording() {
    if (recordingTimeout) {
        window.clearTimeout(recordingTimeout);
        recordingTimeout = null;
    }
    if (mediaRecorder && mediaRecorder.state !== "inactive") {
        mediaRecorder.stop();
    }
}


async function finishRecording() {
    const mimeType = (mediaRecorder && mediaRecorder.mimeType) || "audio/webm";
    const duration = Math.min(
        (Date.now() - recordingStartedAt) / 1000,
        60
    );
    const blob = new Blob(recordingChunks, { type: mimeType });
    recordingChunks = [];

    if (recordingStream) {
        for (const track of recordingStream.getTracks()) {
            track.stop();
        }
        recordingStream = null;
    }

    mediaRecorder = null;
    recordButton.textContent = "Record voice note";
    recordButton.classList.remove("recording");
    if (blob.size === 0 || blob.size > 5 * 1024 * 1024) {
        displaySystemMessage("Voice note must be larger than 0 and no more than 5 MB.");
        return;
    }
    if (duration < 1) {
        displaySystemMessage("Record for at least one second.");
        return;
    }
    if (!socket || socket.readyState !== WebSocket.OPEN || !activeGroupId) {
        displaySystemMessage("Select a group while connected to send a voice note.");
        return;
    }

    try {
        const audio = await blobToBase64(blob);
        socket.send(JSON.stringify({
            type: "voice_note",
            group_id: activeGroupId,
            mime_type: mimeType.split(";")[0],
            duration,
            audio
        }));
    } catch (error) {
        displaySystemMessage("Could not prepare the voice note for sending.");
        console.error("Voice note encoding failed:", error);
    }
}


recordButton.addEventListener("click", async function() {
    if (mediaRecorder) {
        stopRecording();
        return;
    }

    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
        displaySystemMessage("Microphone recording requires HTTPS or localhost.");
        return;
    }
    if (!activeGroupId || !socket || socket.readyState !== WebSocket.OPEN) {
        displaySystemMessage("Connect and select a group before recording.");
        return;
    }
    if (!window.MediaRecorder) {
        displaySystemMessage("This browser does not support audio recording.");
        return;
    }

    try {
        recordingStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const supportedTypes = [
            "audio/webm;codecs=opus",
            "audio/webm",
            "audio/mp4"
        ];
        const preferredType = supportedTypes.find((type) =>
            MediaRecorder.isTypeSupported(type)
        );
        mediaRecorder = preferredType
            ? new MediaRecorder(recordingStream, { mimeType: preferredType })
            : new MediaRecorder(recordingStream);
        recordingChunks = [];
        recordingStartedAt = Date.now();
        mediaRecorder.addEventListener("dataavailable", function(event) {
            if (event.data.size > 0) {
                recordingChunks.push(event.data);
            }
        });
        mediaRecorder.addEventListener("stop", finishRecording, { once: true });
        mediaRecorder.start();
        recordButton.textContent = "Stop & send";
        recordButton.classList.add("recording");
        recordingTimeout = window.setTimeout(stopRecording, 60_000);
    } catch (error) {
        if (recordingStream) {
            for (const track of recordingStream.getTracks()) {
                track.stop();
            }
            recordingStream = null;
        }
        displaySystemMessage("Could not access the microphone. Check browser permission.");
        console.error("Microphone access failed:", error);
    }
});
