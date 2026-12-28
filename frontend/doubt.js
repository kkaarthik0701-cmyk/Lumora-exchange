
/* =====================================================
   LUMORA EXCHANGE
   AI DOUBT ASSISTANT
   Backend-integrated (scoped conversations + attachments)
===================================================== */


/* =========================================
   01. STATE
========================================= */

let conversations = [];
let activeConversation = null;
let currentConversationId = null;
let isResponding = false;

// Selected files waiting to be sent.
let pendingAttachments = [];

// Maximum 10 attachments per message.
const MAX_ATTACHMENTS = 10;

// Voice recording variables.
let mediaRecorder = null;
let recordingChunks = [];
let microphoneStream = null;

const $ = id => document.getElementById(id);


/* =========================================
   02. API HELPERS
========================================= */

function handleApiError(error) {
    console.error("Lumora AI API error:", error);
    window.alert(
        error && error.message
            ? error.message
            : "Unable to reach the server. Please try again."
    );
}


/* =========================================
   03. CONVERSATION LOADING
========================================= */

async function refreshConversations() {
    const data = await LumoraAPI.get("/api/ai/conversations");
    conversations = data.conversations || [];
}

async function loadConversation(id) {
    const data = await LumoraAPI.get(
        "/api/ai/conversations/" + encodeURIComponent(id)
    );
    activeConversation = data.conversation || null;
    currentConversationId = activeConversation ? activeConversation.id : null;
}

async function createConversation() {
    const data = await LumoraAPI.post("/api/ai/conversations", {
        title: "New conversation"
    });
    const conversation = data.conversation;
    conversations.unshift({
        id: conversation.id,
        title: conversation.title,
        updatedAt: conversation.updatedAt,
        messageCount: 0
    });
    activeConversation = conversation;
    currentConversationId = conversation.id;
    return conversation;
}


/* =========================================
   04. DATE AND MESSAGE HELPERS
========================================= */

function getTime(isoString) {
    if (!isoString) return "";
    return new Date(isoString).toLocaleTimeString("en-IN", {
        hour: "2-digit",
        minute: "2-digit"
    });
}


/* =========================================
   05. SAFE MESSAGE DISPLAY
========================================= */

function renderMessage(message) {

    const wrapper = document.createElement("article");

    wrapper.className = "message " +
        (message.role === "user" ? "user" : "assistant");

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = message.role === "user" ? "🧑" : "🤖";

    const content = document.createElement("div");
    content.className = "message-content";

    const paragraph = document.createElement("p");
    paragraph.textContent = message.content;
    content.appendChild(paragraph);

    // Display attached files stored on the server.
    if (message.attachments && message.attachments.length > 0) {

        const attachmentList = document.createElement("div");
        attachmentList.className = "message-attachments";

        message.attachments.forEach(file => {

            const item = document.createElement("div");
            item.className = "message-attachment";

            const icon = document.createElement("span");
            icon.textContent =
                file.kind === "image" ? "🖼️" :
                file.kind === "audio" ? "🎙️" : "📄";

            const name = document.createElement("span");
            name.textContent =
                file.name + " (" +
                (file.size / (1024 * 1024)).toFixed(2) +
                " MB)";

            if (file.url) {
                const link = document.createElement("a");
                link.href = file.url;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                link.append(icon, name);
                item.appendChild(link);
            } else {
                item.append(icon, name);
            }

            attachmentList.appendChild(item);

        });

        content.appendChild(attachmentList);
    }

    const time = document.createElement("small");
    time.className = "message-time";
    time.textContent = getTime(message.createdAt);

    content.appendChild(time);

    wrapper.append(avatar, content);

    return wrapper;
}


/* =========================================
   06. CONVERSATION HISTORY
========================================= */

function renderHistory() {
    const history = $("historyList");

    history.replaceChildren();

    if (conversations.length === 0) {
        const empty = document.createElement("p");
        empty.className = "history-empty";
        empty.textContent = "No conversations yet.";
        history.appendChild(empty);
        return;
    }

    conversations.forEach(conversation => {

        const item = document.createElement("div");
        item.className = "history-item";

        const selectButton = document.createElement("button");
        selectButton.type = "button";
        selectButton.className = "history-select";
        selectButton.textContent = conversation.title;
        selectButton.classList.toggle(
            "active",
            conversation.id === currentConversationId
        );

        selectButton.addEventListener("click", async () => {
            if (isResponding || conversation.id === currentConversationId) return;
            try {
                await loadConversation(conversation.id);
                renderEverything();
            } catch (error) {
                handleApiError(error);
            }
        });

        const deleteButton = document.createElement("button");
        deleteButton.type = "button";
        deleteButton.className = "delete-history";
        deleteButton.textContent = "×";
        deleteButton.setAttribute("aria-label", "Delete conversation");
        deleteButton.addEventListener("click", () => {
            deleteConversation(conversation.id);
        });

        item.append(selectButton, deleteButton);
        history.appendChild(item);
    });
}


/* =========================================
   07. RENDER ALL INTERFACE ELEMENTS
========================================= */

function renderMessages() {

    const messageList = $("messageList");
    const welcomeScreen = $("welcomeScreen");
    const messages = (activeConversation && activeConversation.messages) || [];

    messageList.replaceChildren();

    if (messages.length === 0) {
        messageList.hidden = true;
        welcomeScreen.hidden = false;
        return;
    }

    welcomeScreen.hidden = true;
    messageList.hidden = false;

    messages.forEach(message => {
        messageList.appendChild(renderMessage(message));
    });

    messageList.scrollTop = messageList.scrollHeight;
}

function renderEverything() {
    renderHistory();
    renderMessages();
}


/* =========================================
   08. SEND MESSAGE
========================================= */

async function sendMessage(text) {

    const message = text.trim();

    if (!message && pendingAttachments.length === 0) {
        $("messageInput").focus();
        return;
    }

    if (isResponding) return;

    if (message.length > 2000) {
        window.alert("Your message cannot exceed 2000 characters.");
        return;
    }

    if (pendingAttachments.length > MAX_ATTACHMENTS) {
        window.alert(`You can attach at most ${MAX_ATTACHMENTS} files per message.`);
        return;
    }

    isResponding = true;
    $("sendBtn").disabled = true;
    $("typingIndicator").hidden = false;

    try {

        if (!activeConversation) {
            await createConversation();
        }

        const conversationId = activeConversation.id;
        let data;

        if (pendingAttachments.length > 0) {
            const formData = new FormData();
            formData.append("content", message);

            pendingAttachments.forEach(item => {
                formData.append("attachments", item.file, item.name);
            });

            data = await LumoraAPI.upload(
                "/api/ai/conversations/" + encodeURIComponent(conversationId) + "/messages",
                formData
            );
        } else {
            data = await LumoraAPI.post(
                "/api/ai/conversations/" + encodeURIComponent(conversationId) + "/messages",
                { content: message }
            );
        }

        if (activeConversation && activeConversation.id === conversationId) {
            activeConversation.messages.push(
                data.userMessage,
                data.assistantMessage
            );
            activeConversation.title = data.conversationTitle || activeConversation.title;
        }

        clearPendingAttachments();

        $("messageInput").value = "";
        updateCharacterCount();
        autoResizeInput();

        await refreshConversations();
        renderEverything();

    } catch (error) {
        handleApiError(error);
    } finally {
        isResponding = false;
        $("sendBtn").disabled = false;
        $("typingIndicator").hidden = true;
    }

}


/* =========================================
   09. NEW CONVERSATION
========================================= */

$("newChatBtn").addEventListener("click", async () => {

    if (isResponding) return;

    try {
        await createConversation();
        await refreshConversations();
        renderEverything();
        $("messageInput").focus();
    } catch (error) {
        handleApiError(error);
    }

});


/* =========================================
   10. CLEAR CURRENT CONVERSATION
========================================= */

$("clearChatBtn").addEventListener("click", async () => {

    if (isResponding || !activeConversation) return;

    if (!window.confirm("Clear all messages in this conversation?")) return;

    try {
        const data = await LumoraAPI.delete(
            "/api/ai/conversations/" +
            encodeURIComponent(activeConversation.id) +
            "/messages"
        );

        activeConversation = data.conversation;
        await refreshConversations();
        renderEverything();
    } catch (error) {
        handleApiError(error);
    }

});


/* =========================================
   11. DELETE CONVERSATION
========================================= */

async function deleteConversation(id) {

    if (isResponding) return;

    if (!window.confirm(
        "Delete this conversation permanently from the server?"
    )) return;

    try {
        await LumoraAPI.delete(
            "/api/ai/conversations/" + encodeURIComponent(id)
        );

        if (currentConversationId === id) {
            activeConversation = null;
            currentConversationId = null;
        }

        await refreshConversations();

        if (currentConversationId) {
            await loadConversation(currentConversationId);
        }

        renderEverything();
    } catch (error) {
        handleApiError(error);
    }

}


/* =========================================
   12. INPUT AND CHARACTER COUNT
========================================= */

function updateCharacterCount() {
    $("characterCount").textContent =
        $("messageInput").value.length + " / 2000";
}

function autoResizeInput() {
    const input = $("messageInput");
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 120) + "px";
}

$("messageInput").addEventListener("input", () => {
    updateCharacterCount();
    autoResizeInput();
});


/* =========================================
   13. FORM SUBMISSION
========================================= */

$("chatForm").addEventListener("submit", event => {
    event.preventDefault();
    sendMessage($("messageInput").value);
});

$("messageInput").addEventListener("keydown", event => {

    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        $("chatForm").requestSubmit();
    }

});


/* =========================================
   14. SUGGESTED PROMPTS
========================================= */

document.querySelectorAll(".suggestion-card").forEach(button => {
    button.addEventListener("click", () => {
        sendMessage(button.dataset.prompt);
    });
});


/* =========================================
   14A. ATTACHMENT MENU
========================================= */

const attachmentBtn = $("attachmentBtn");
const attachmentMenu = $("attachmentMenu");

attachmentBtn.addEventListener("click", () => {

    const isOpening = attachmentMenu.hidden;
    attachmentMenu.hidden = !isOpening;
    attachmentBtn.setAttribute("aria-expanded", String(isOpening));

});

document.addEventListener("click", event => {

    if (!event.target.closest(".attachment-wrapper")) {
        attachmentMenu.hidden = true;
        attachmentBtn.setAttribute("aria-expanded", "false");
    }

});

$("chooseFilesBtn").addEventListener("click", () => {
    attachmentMenu.hidden = true;
    $("fileInput").click();
});

$("chooseImagesBtn").addEventListener("click", () => {
    attachmentMenu.hidden = true;
    $("imageInput").click();
});


/* =========================================
   14B. FILE VALIDATION AND SELECTION
========================================= */

function addSelectedFiles(fileList, kind) {

    const files = Array.from(fileList);

    for (const file of files) {

        if (pendingAttachments.length >= MAX_ATTACHMENTS) {
            window.alert(`You can attach at most ${MAX_ATTACHMENTS} files per message.`);
            break;
        }

        const alreadyAdded = pendingAttachments.some(
            item =>
                item.name === file.name &&
                item.size === file.size &&
                item.type === file.type
        );

        if (alreadyAdded) continue;

        pendingAttachments.push({
            file,
            name: file.name,
            type: file.type || "application/octet-stream",
            size: file.size,
            kind,
            previewUrl: URL.createObjectURL(file)
        });

    }

    renderAttachmentPreviews();
}

$("fileInput").addEventListener("change", event => {
    addSelectedFiles(event.target.files, "document");
    event.target.value = "";
});

$("imageInput").addEventListener("change", event => {
    addSelectedFiles(event.target.files, "image");
    event.target.value = "";
});


/* =========================================
   14C. ATTACHMENT PREVIEW
========================================= */

function clearPendingAttachments() {
    pendingAttachments.forEach(item => URL.revokeObjectURL(item.previewUrl));
    pendingAttachments = [];
    renderAttachmentPreviews();
}

function renderAttachmentPreviews() {

    const container = $("attachmentPreview");

    container.replaceChildren();
    container.hidden = pendingAttachments.length === 0;

    pendingAttachments.forEach((attachment, index) => {

        const card = document.createElement("div");
        card.className = "attachment-card";

        if (attachment.kind === "image") {
            const thumbnail = document.createElement("img");
            thumbnail.className = "attachment-thumbnail";
            thumbnail.src = attachment.previewUrl;
            thumbnail.alt = attachment.name;
            card.appendChild(thumbnail);
        } else {
            const icon = document.createElement("div");
            icon.className = "attachment-icon";
            icon.textContent = attachment.kind === "audio" ? "🎙️" : "📄";
            card.appendChild(icon);
        }

        const info = document.createElement("div");
        info.className = "attachment-info";

        const name = document.createElement("strong");
        name.textContent = attachment.name;

        const size = document.createElement("small");
        size.textContent = (attachment.size / (1024 * 1024)).toFixed(2) + " MB";

        info.append(name, size);

        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "remove-attachment";
        remove.textContent = "×";
        remove.setAttribute("aria-label", "Remove attachment");
        remove.addEventListener("click", () => {
            URL.revokeObjectURL(pendingAttachments[index].previewUrl);
            pendingAttachments.splice(index, 1);
            renderAttachmentPreviews();
        });

        card.append(info, remove);
        container.appendChild(card);
    });

}


/* =========================================
   14D. VOICE RECORDING
========================================= */

$("voiceRecordBtn").addEventListener("click", async () => {

    attachmentMenu.hidden = true;

    if (!navigator.mediaDevices ||
        !navigator.mediaDevices.getUserMedia ||
        !window.MediaRecorder) {
        window.alert(
            "Voice recording is not supported in this browser. " +
            "Please use an updated browser and a secure connection."
        );
        return;
    }

    try {

        microphoneStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        recordingChunks = [];

        const preferredTypes = ["audio/webm", "audio/ogg", "audio/mp4"];
        const mimeType = preferredTypes.find(type => MediaRecorder.isTypeSupported(type));

        mediaRecorder = mimeType
            ? new MediaRecorder(microphoneStream, { mimeType })
            : new MediaRecorder(microphoneStream);

        mediaRecorder.ondataavailable = event => {
            if (event.data.size > 0) recordingChunks.push(event.data);
        };

        mediaRecorder.onstop = () => {

            const audioBlob = new Blob(recordingChunks, {
                type: mediaRecorder.mimeType || "audio/webm"
            });

            if (audioBlob.size > 0) {
                const extension =
                    audioBlob.type.includes("mp4") ? "m4a" :
                    audioBlob.type.includes("ogg") ? "ogg" :
                    "webm";

                const audioFile = new File(
                    [audioBlob],
                    "Lumora-Voice-Question-" + Date.now() + "." + extension,
                    { type: audioBlob.type }
                );

                addSelectedFiles([audioFile], "audio");
            }

            microphoneStream.getTracks().forEach(track => track.stop());
            microphoneStream = null;
            mediaRecorder = null;
            recordingChunks = [];

            $("recordingPanel").hidden = true;
            $("voiceRecordBtn").disabled = false;
        };

        mediaRecorder.start();

        $("recordingPanel").hidden = false;
        $("voiceRecordBtn").disabled = true;
        $("recordingText").textContent = "Recording your voice...";

    } catch (error) {
        console.error("Microphone error:", error);
        window.alert(
            "Microphone access was denied or unavailable. " +
            "Please allow microphone permission and try again."
        );
        if (microphoneStream) {
            microphoneStream.getTracks().forEach(track => track.stop());
            microphoneStream = null;
        }
    }

});

$("stopRecordingBtn").addEventListener("click", () => {
    if (mediaRecorder && mediaRecorder.state === "recording") {
        mediaRecorder.stop();
        $("recordingText").textContent = "Processing your recording...";
    }
});


/* =========================================
   15. INITIALIZE APPLICATION
========================================= */

async function initializeAssistant() {

    try {
        const user = await LumoraAPI.requireAuth();

        if (!user) return;

        if ($("logoutBtn")) {
            $("logoutBtn").addEventListener(
                "click",
                () => LumoraAPI.logout("index.html")
            );
        }

        await refreshConversations();

        if (conversations.length > 0) {
            currentConversationId = conversations[0].id;
            await loadConversation(currentConversationId);
        }

        renderEverything();
        updateCharacterCount();

        console.log("Lumora AI Doubt Assistant initialized successfully.");
    } catch (error) {
        handleApiError(error);
    }

}

initializeAssistant();
