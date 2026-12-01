
const loginScreen = document.getElementById("login-screen");
const chatScreen = document.getElementById("chat-screen");

const loginForm = document.getElementById("login-form");
const usernameInput = document.getElementById("username");
const loginError = document.getElementById("login-error");
const joinButton = document.getElementById("join-button");

const messagesContainer = document.getElementById("messages");
const messageForm = document.getElementById("message-form");
const messageInput = document.getElementById("message-input");
const sendButton = document.getElementById("send-button");

const displayUsername = document.getElementById("display-username");
const userAvatar = document.getElementById("user-avatar");

const connectionLabel = document.getElementById("connection-label");
const statusIndicator = document.getElementById("status-indicator");

let socket = null;
let currentUsername = "";
let joined = false;


// Update the connection indicator
function updateConnectionStatus(status, connected) {
    connectionLabel.textContent = status;

    statusIndicator.classList.toggle(
        "disconnected",
        !connected
    );
}


// Display an error on the login screen
function showLoginError(message) {
    loginError.textContent = message;
    joinButton.disabled = false;
}


// Switch from login screen to chat screen
function showChatScreen() {
    loginScreen.hidden = true;
    chatScreen.hidden = false;

    displayUsername.textContent = currentUsername;

    userAvatar.textContent = currentUsername
        .charAt(0)
        .toUpperCase();

    messageInput.disabled = false;
    sendButton.disabled = false;

    messageInput.focus();

    updateConnectionStatus("Connected", true);
}


// Remove the empty conversation placeholder
function removeEmptyState() {
    const emptyState = messagesContainer.querySelector(
        ".empty-state"
    );

    if (emptyState) {
        emptyState.remove();
    }
}


// Display system notifications
function displaySystemMessage(message) {
    removeEmptyState();

    const systemMessage = document.createElement("div");

    systemMessage.className = "system-message";
    systemMessage.textContent = message;

    messagesContainer.appendChild(systemMessage);

    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}


// Display ordinary chat messages
function displayChatMessage(username, text) {
    removeEmptyState();

    const messageElement = document.createElement("div");

    messageElement.className = "message";

    if (username === currentUsername) {
        messageElement.classList.add("own");
    }

    const messageMeta = document.createElement("div");

    messageMeta.className = "message-meta";
    messageMeta.textContent = username;

    const messageBubble = document.createElement("div");

    messageBubble.className = "message-bubble";
    messageBubble.textContent = text;

    messageElement.appendChild(messageMeta);
    messageElement.appendChild(messageBubble);

    messagesContainer.appendChild(messageElement);

    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}


// Handle messages received from the server
function handleServerMessage(payload) {

    if (payload.type === "error") {

        if (!joined) {
            showLoginError(payload.text);
            socket.close();
        } else {
            displaySystemMessage("Error: " + payload.text);
        }

        return;
    }


    if (payload.type === "system") {

        // The welcome message confirms successful registration
        if (!joined && payload.text.startsWith("Welcome, ")) {

            joined = true;

            showChatScreen();

            displaySystemMessage(payload.text);

        } else if (joined) {

            displaySystemMessage(payload.text);
        }

        return;
    }


    if (payload.type === "message" && joined) {

        displayChatMessage(
            payload.username,
            payload.text
        );
    }
}


// Connect to the WebSocket gateway
loginForm.addEventListener("submit", function(event) {

    event.preventDefault();

    const username = usernameInput.value.trim();

    loginError.textContent = "";

    if (!username || username.length > 20) {
        showLoginError(
            "Username must contain between 1 and 20 characters."
        );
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

    currentUsername = username;
    joined = false;

    joinButton.disabled = true;

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    socket = new WebSocket(`${protocol}//${window.location.hostname}:8765`);
    socket.addEventListener("open", function() {

        console.log("Connected to WebSocket gateway.");

        socket.send(JSON.stringify({
            type: "join",
            username: currentUsername
        }));

    });


    socket.addEventListener("message", function(event) {

        try {

            const payload = JSON.parse(event.data);

            handleServerMessage(payload);

        } catch (error) {

            console.error("Invalid server message:", error);
        }

    });


    socket.addEventListener("error", function() {

        if (!joined) {
            loginError.textContent =
                "Could not connect. Check that both servers are running.";
        }

    });


    socket.addEventListener("close", function() {

        if (joined) {

            updateConnectionStatus("Disconnected", false);

            messageInput.disabled = true;
            sendButton.disabled = true;

            displaySystemMessage(
                "Your connection to the chat server has closed."
            );

        } else {

            joinButton.disabled = false;
        }

    });

});


// Send a message to the TCP server through WebSocket
messageForm.addEventListener("submit", function(event) {

    event.preventDefault();

    const message = messageInput.value.trim();

    if (!message) {
        return;
    }

    if (
        !socket ||
        socket.readyState !== WebSocket.OPEN ||
        !joined
    ) {
        displaySystemMessage(
            "You are not connected to the chat server."
        );
        return;
    }

    if (message.length > 1000) {
        displaySystemMessage(
            "Messages cannot exceed 1000 characters."
        );
        return;
    }

    socket.send(JSON.stringify({
        type: "message",
        text: message
    }));

    messageInput.value = "";
    messageInput.focus();

});
