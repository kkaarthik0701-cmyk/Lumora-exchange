
/* =====================================================
   LUMORA EXCHANGE
   AI DOUBT ASSISTANT
   Backend-integrated (scoped conversations + multimodal)
===================================================== */


/* =========================================
   01. STATE
========================================= */

let conversations = [];
let activeConversation = null;
let currentConversationId = null;
let isResponding = false;
let activeAbortController = null;
let lastFailedPayload = null;

// Selected files waiting to be sent.
let pendingAttachments = [];

// Capabilities synced from /api/ai/capabilities
let aiCapabilities = {
    provider: "demo",
    demoMode: true,
    maxFileBytes: 20 * 1024 * 1024,
    maxRequestBytes: 25 * 1024 * 1024,
    maxAttachments: 10,
    supportedDocuments: [
        ".pdf", ".docx", ".pptx", ".xlsx", ".csv", ".txt", ".md", ".markdown",
        ".rtf", ".json", ".xml", ".html", ".htm", ".css", ".py", ".js", ".mjs",
        ".ts", ".tsx", ".jsx", ".java", ".c", ".h", ".cpp", ".hpp", ".cs",
        ".go", ".rs", ".sql", ".sh", ".yaml", ".yml", ".toml", ".ini", ".log"
    ],
    supportedImages: [".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"],
    supportedAudio: [".webm", ".ogg", ".m4a", ".mp4", ".mp3", ".wav"]
};

// Voice recording & dictation variables.
let mediaRecorder = null;
let recordingChunks = [];
let microphoneStream = null;
let speechRecognition = null;
let isDictating = false;
let dictationBaseText = "";

const $ = id => document.getElementById(id);


/* =========================================
   02. ERROR BANNER & API HELPERS
========================================= */

function showErrorBanner(message, canRetry = false) {
    const banner = $("aiErrorBanner");
    const textEl = $("aiErrorText");
    const retryBtn = $("retryMessageBtn");
    if (!banner || !textEl) return;
    textEl.textContent = message;
    if (retryBtn) retryBtn.hidden = !canRetry;
    banner.hidden = false;
}

function hideErrorBanner() {
    const banner = $("aiErrorBanner");
    if (banner) banner.hidden = true;
}

function handleApiError(error, canRetry = false) {
    console.error("Lumora AI API error:", error);
    showErrorBanner(
        error && error.message
            ? error.message
            : "Unable to reach the server. Please try again.",
        canRetry
    );
}

async function loadCapabilities() {
    try {
        const caps = await LumoraAPI.get("/api/ai/capabilities");
        if (caps && typeof caps === "object") {
            aiCapabilities = Object.assign({}, aiCapabilities, caps);
        }
    } catch (_err) {
        // Keep safe defaults if capabilities endpoint is temporarily unavailable
    }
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
   05. SAFE MARKDOWN & MESSAGE DISPLAY
========================================= */

function appendInlineFormatted(parent, text) {
    const tokenRe = /(\*\*[^*]+\*\*|`[^`]+`)/g;
    let lastIndex = 0;
    let match;
    while ((match = tokenRe.exec(text)) !== null) {
        if (match.index > lastIndex) {
            parent.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
        }
        const tok = match[0];
        if (tok.startsWith("**") && tok.endsWith("**")) {
            const strong = document.createElement("strong");
            strong.textContent = tok.slice(2, -2);
            parent.appendChild(strong);
        } else if (tok.startsWith("`") && tok.endsWith("`")) {
            const code = document.createElement("code");
            code.className = "inline-code";
            code.textContent = tok.slice(1, -1);
            parent.appendChild(code);
        }
        lastIndex = tokenRe.lastIndex;
    }
    if (lastIndex < text.length) {
        parent.appendChild(document.createTextNode(text.slice(lastIndex)));
    }
}

function createCodeBlockElement(lang, codeText) {
    const wrap = document.createElement("div");
    wrap.className = "code-block-wrap";

    const header = document.createElement("div");
    header.className = "code-block-header";

    const langLabel = document.createElement("span");
    langLabel.textContent = lang || "code";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "code-copy-btn";
    copyBtn.textContent = "Copy";
    copyBtn.addEventListener("click", async () => {
        try {
            await navigator.clipboard.writeText(codeText);
            copyBtn.textContent = "Copied";
            setTimeout(() => { copyBtn.textContent = "Copy"; }, 1500);
        } catch (_err) {
            copyBtn.textContent = "Copy failed";
        }
    });

    header.append(langLabel, copyBtn);

    const pre = document.createElement("pre");
    const code = document.createElement("code");
    code.textContent = codeText;
    pre.appendChild(code);

    wrap.append(header, pre);
    return wrap;
}

function renderFormattedText(container, text) {
    const raw = String(text || "");
    const fenceRe = /```([a-zA-Z0-9_+#.-]*)\n([\s\S]*?)```/g;
    let lastIndex = 0;
    let match;

    const renderPlainSegment = segment => {
        const lines = segment.split(/\r?\n/);
        let listEl = null;
        let listTag = null;

        const flushList = () => {
            if (listEl) {
                container.appendChild(listEl);
                listEl = null;
                listTag = null;
            }
        };

        for (const line of lines) {
            const trimmed = line.trim();
            if (!trimmed) {
                flushList();
                continue;
            }
            const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
            if (headingMatch) {
                flushList();
                const h = document.createElement(headingMatch[1].length <= 2 ? "h3" : "h4");
                appendInlineFormatted(h, headingMatch[2]);
                container.appendChild(h);
                continue;
            }
            const ulMatch = trimmed.match(/^[-*•]\s+(.+)$/);
            if (ulMatch) {
                if (listTag !== "ul") {
                    flushList();
                    listTag = "ul";
                    listEl = document.createElement("ul");
                }
                const li = document.createElement("li");
                appendInlineFormatted(li, ulMatch[1]);
                listEl.appendChild(li);
                continue;
            }
            const olMatch = trimmed.match(/^\d+\.\s+(.+)$/);
            if (olMatch) {
                if (listTag !== "ol") {
                    flushList();
                    listTag = "ol";
                    listEl = document.createElement("ol");
                }
                const li = document.createElement("li");
                appendInlineFormatted(li, olMatch[1]);
                listEl.appendChild(li);
                continue;
            }
            flushList();
            const p = document.createElement("p");
            appendInlineFormatted(p, line);
            container.appendChild(p);
        }
        flushList();
    };

    while ((match = fenceRe.exec(raw)) !== null) {
        if (match.index > lastIndex) {
            renderPlainSegment(raw.slice(lastIndex, match.index));
        }
        container.appendChild(createCodeBlockElement(match[1], match[2].replace(/\n$/, "")));
        lastIndex = fenceRe.lastIndex;
    }
    if (lastIndex < raw.length) {
        renderPlainSegment(raw.slice(lastIndex));
    }
}

function renderMessage(message) {

    const wrapper = document.createElement("article");

    wrapper.className = "message " +
        (message.role === "user" ? "user" : "assistant");

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = message.role === "user" ? "🧑" : "🤖";

    const content = document.createElement("div");
    content.className = "message-content";

    if (message.role === "assistant") {
        renderFormattedText(content, message.content);
    } else {
        const paragraph = document.createElement("p");
        paragraph.textContent = message.content;
        content.appendChild(paragraph);
    }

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
            hideErrorBanner();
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

    hideErrorBanner();

    if (message.length > 2000) {
        showErrorBanner("Your message cannot exceed 2000 characters.");
        return;
    }

    if (pendingAttachments.length > aiCapabilities.maxAttachments) {
        showErrorBanner(`You can attach at most ${aiCapabilities.maxAttachments} files per message.`);
        return;
    }

    const totalAttachmentBytes = pendingAttachments.reduce((acc, item) => acc + (item.size || 0), 0);
    if (totalAttachmentBytes > aiCapabilities.maxRequestBytes) {
        const mb = (aiCapabilities.maxRequestBytes / (1024 * 1024)).toFixed(0);
        showErrorBanner(
            `Combined attachments exceed the ${mb} MB request limit. Please upload fewer or smaller files at once.`
        );
        return;
    }

    lastFailedPayload = {
        text: message,
        attachments: pendingAttachments.slice()
    };

    isResponding = true;
    activeAbortController = new AbortController();
    $("sendBtn").disabled = true;
    $("typingIndicator").hidden = false;
    if ($("typingStatusText")) {
        $("typingStatusText").textContent = pendingAttachments.length > 0
            ? "Uploading, extracting & analysing..."
            : "Lumora is thinking...";
    }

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
                formData,
                { signal: activeAbortController.signal }
            );
        } else {
            data = await LumoraAPI.post(
                "/api/ai/conversations/" + encodeURIComponent(conversationId) + "/messages",
                { content: message },
                { signal: activeAbortController.signal }
            );
        }

        if (activeConversation && activeConversation.id === conversationId) {
            activeConversation.messages.push(
                data.userMessage,
                data.assistantMessage
            );
            activeConversation.title = data.conversationTitle || activeConversation.title;
        }

        lastFailedPayload = null;
        clearPendingAttachments();

        $("messageInput").value = "";
        updateCharacterCount();
        autoResizeInput();

        await refreshConversations();
        renderEverything();

    } catch (error) {
        if (error && error.name === "AbortError") {
            showErrorBanner("Request cancelled.", true);
        } else {
            handleApiError(error, true);
        }
    } finally {
        isResponding = false;
        activeAbortController = null;
        $("sendBtn").disabled = false;
        $("typingIndicator").hidden = true;
    }

}


/* =========================================
   09. NEW CONVERSATION
========================================= */

$("newChatBtn").addEventListener("click", async () => {

    if (isResponding) return;
    hideErrorBanner();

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
   13. FORM SUBMISSION, CANCEL & RETRY
========================================= */

$("chatForm").addEventListener("submit", event => {
    event.preventDefault();
    if (isDictating) stopDictation();
    sendMessage($("messageInput").value);
});

$("messageInput").addEventListener("keydown", event => {

    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        $("chatForm").requestSubmit();
    }

});

if ($("cancelRequestBtn")) {
    $("cancelRequestBtn").addEventListener("click", () => {
        if (activeAbortController) {
            activeAbortController.abort();
        }
    });
}

if ($("retryMessageBtn")) {
    $("retryMessageBtn").addEventListener("click", () => {
        if (!lastFailedPayload || isResponding) return;
        const textToRetry = lastFailedPayload.text;
        sendMessage(textToRetry);
    });
}

if ($("dismissErrorBtn")) {
    $("dismissErrorBtn").addEventListener("click", hideErrorBanner);
}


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

if ($("chooseAudioBtn")) {
    $("chooseAudioBtn").addEventListener("click", () => {
        attachmentMenu.hidden = true;
        $("audioInput").click();
    });
}


/* =========================================
   14B. FILE VALIDATION AND SELECTION
========================================= */

function getFileExtension(filename) {
    const idx = filename.lastIndexOf(".");
    return idx >= 0 ? filename.slice(idx).toLowerCase() : "";
}

function addSelectedFiles(fileList, kind) {

    const files = Array.from(fileList);
    hideErrorBanner();

    for (const file of files) {

        if (pendingAttachments.length >= aiCapabilities.maxAttachments) {
            showErrorBanner(`You can attach at most ${aiCapabilities.maxAttachments} files per message.`);
            break;
        }

        if (file.size === 0) {
            showErrorBanner(`"${file.name}" is empty (0 bytes) and cannot be uploaded.`);
            continue;
        }

        if (file.size > aiCapabilities.maxFileBytes) {
            const mb = (aiCapabilities.maxFileBytes / (1024 * 1024)).toFixed(0);
            showErrorBanner(
                `"${file.name}" exceeds the ${mb} MB upload limit. Please split it or upload the relevant pages.`
            );
            continue;
        }

        const alreadyAdded = pendingAttachments.some(
            item =>
                item.name === file.name &&
                item.size === file.size &&
                item.type === file.type
        );

        if (alreadyAdded) continue;

        const ext = getFileExtension(file.name);
        let resolvedKind = kind;
        if (resolvedKind === "document" && aiCapabilities.supportedAudio.includes(ext)) {
            resolvedKind = "audio";
        }
        if (resolvedKind === "document") {
            if ([".doc", ".ppt", ".xls"].includes(ext)) {
                const modern = ext === ".doc" ? ".docx" : ext === ".ppt" ? ".pptx" : ".xlsx";
                showErrorBanner(
                    `"${file.name}" uses a legacy ${ext} format. Please save it as ${modern} or .pdf and upload again.`
                );
                continue;
            }
            if (!aiCapabilities.supportedDocuments.includes(ext)) {
                showErrorBanner(
                    `"${file.name}" is not a supported document type. Supported: PDF, DOCX, PPTX, XLSX, CSV, TXT, MD, and code files.`
                );
                continue;
            }
        }
        if (resolvedKind === "audio" && ext && !aiCapabilities.supportedAudio.includes(ext)) {
            showErrorBanner(
                `"${file.name}" is not a supported audio format. Supported: MP3, WAV, M4A, MP4, OGG, WEBM.`
            );
            continue;
        }

        pendingAttachments.push({
            file,
            name: file.name,
            type: file.type || "application/octet-stream",
            size: file.size,
            kind: resolvedKind,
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

if ($("audioInput")) {
    $("audioInput").addEventListener("change", event => {
        addSelectedFiles(event.target.files, "audio");
        event.target.value = "";
    });
}


/* =========================================
   14B2. INLINE SPEECH-TO-TEXT DICTATION
========================================= */

function setDictateUI(active) {
    isDictating = active;
    const btn = $("dictateBtn");
    if (!btn) return;
    btn.classList.toggle("dictating", active);
    btn.setAttribute("aria-pressed", String(active));
    btn.title = active ? "Stop dictation" : "Dictate with your microphone";
}

function stopDictation() {
    if (speechRecognition) {
        try {
            speechRecognition.stop();
        } catch (_err) {
            // Ignore already-stopped state
        }
    }
    setDictateUI(false);
}

if ($("dictateBtn")) {
    $("dictateBtn").addEventListener("click", () => {
        hideErrorBanner();
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

        if (!SpeechRecognition) {
            // Browser lacks live Web Speech API -> fall back to audio recording attachment
            $("voiceRecordBtn").click();
            return;
        }

        if (isDictating) {
            stopDictation();
            return;
        }

        const input = $("messageInput");
        dictationBaseText = input.value.trim();

        speechRecognition = new SpeechRecognition();
        speechRecognition.lang = navigator.language || "en-US";
        speechRecognition.interimResults = true;
        speechRecognition.continuous = true;

        speechRecognition.onstart = () => {
            setDictateUI(true);
            input.focus();
        };

        speechRecognition.onresult = event => {
            let finalPart = "";
            let interimPart = "";
            for (let i = 0; i < event.results.length; i++) {
                const transcript = event.results[i][0].transcript;
                if (event.results[i].isFinal) {
                    finalPart += transcript + " ";
                } else {
                    interimPart += transcript;
                }
            }
            const spoken = (finalPart + interimPart).trim();
            const combined = dictationBaseText
                ? (spoken ? dictationBaseText + " " + spoken : dictationBaseText)
                : spoken;
            input.value = combined.slice(0, 2000);
            updateCharacterCount();
            autoResizeInput();
        };

        speechRecognition.onerror = event => {
            setDictateUI(false);
            if (event.error === "not-allowed" || event.error === "service-not-allowed") {
                showErrorBanner("Microphone permission was denied. Please allow microphone access to dictate.");
            } else if (event.error !== "aborted" && event.error !== "no-speech") {
                showErrorBanner("Voice dictation encountered an error (" + event.error + "). You can also record an audio note from +.");
            }
        };

        speechRecognition.onend = () => {
            setDictateUI(false);
        };

        try {
            speechRecognition.start();
        } catch (err) {
            setDictateUI(false);
            showErrorBanner("Could not start voice dictation. Please try again.");
        }
    });
}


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
        showErrorBanner(
            "Voice recording is not supported in this browser. Please use an updated browser and a secure connection."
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
        showErrorBanner(
            "Microphone access was denied or unavailable. Please allow microphone permission and try again."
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

        await Promise.all([
            loadCapabilities(),
            refreshConversations()
        ]);

        if (conversations.length > 0) {
            currentConversationId = conversations[0].id;
            await loadConversation(currentConversationId);
        }

        renderEverything();
        updateCharacterCount();

    } catch (error) {
        handleApiError(error);
    }

}

initializeAssistant();
