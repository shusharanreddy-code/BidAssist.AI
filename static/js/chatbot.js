/* BidAssist AI Frontend Controller */

(() => {
  "use strict";

  const state = {
    conversationId: null,
    tenderId: window.BIDASSIST_CONFIG?.activeTenderId || null,
    language: "en",
    isSending: false,
    conversations: [],
  };

  const els = {
    sidebar: document.getElementById("chatSidebar"),
    backdrop: document.getElementById("sidebarBackdrop"),
    btnToggleSidebar: document.getElementById("btnToggleSidebar"),
    tenderSelect: document.getElementById("tenderSelect"),
    btnLangEn: document.getElementById("btnLangEn"),
    btnLangKn: document.getElementById("btnLangKn"),
    btnNewChat: document.getElementById("btnNewChat"),
    btnClearAll: document.getElementById("btnClearAll"),
    btnClearCurrent: document.getElementById("btnClearCurrent"),
    btnUploadTrigger: document.getElementById("btnUploadTrigger"),
    btnComposerUpload: document.getElementById("btnComposerUpload"),
    tenderFileInput: document.getElementById("tenderFileInput"),
    uploadStatusBar: document.getElementById("uploadStatusBar"),
    uploadStatusText: document.getElementById("uploadStatusText"),
    uploadSpinner: document.getElementById("uploadSpinner"),
    btnViewSources: document.getElementById("btnViewSources"),
    sourcesModalBody: document.getElementById("sourcesModalBody"),
    conversationList: document.getElementById("conversationList"),
    activeChatTitle: document.getElementById("activeChatTitle"),
    chatMessages: document.getElementById("chatMessages"),
    typingIndicator: document.getElementById("typingIndicator"),
    suggestionsContainer: document.getElementById("suggestionsContainer"),
    btnToggleSuggestions: document.getElementById("btnToggleSuggestions"),
    chatForm: document.getElementById("chatForm"),
    questionInput: document.getElementById("questionInput"),
    btnSend: document.getElementById("btnSend"),
    btnSummarizeDocs: document.getElementById("btnSummarizeDocs"),
    btnExportTxt: document.getElementById("btnExportTxt"),
    btnExportJson: document.getElementById("btnExportJson"),
  };

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str ?? "";
    return div.innerHTML;
  }

  function statusBadgeClass(statusText) {
    const s = (statusText || "").toLowerCase();
    if (s.includes("non-compliant") || s.includes("non_compliant")) return "bg-danger";
    if (s.includes("compliant")) return "bg-success";
    if (s.includes("missing")) return "bg-warning text-dark";
    if (s.includes("manual review")) return "bg-info text-dark";
    return "bg-secondary";
  }

  function formatAiContent(rawText) {
    const text = rawText || "";
    const headings = [
      "Answer",
      "Tender Requirement",
      "Current Status",
      "Recommendation",
      "Source",
      "Important",
    ];
    const pattern = new RegExp(`^(${headings.join("|")})(?:\\s*\\([^)]+\\))?:\\s*$`, "im");

    const lines = text.split(/\r?\n/);
    const sections = [];
    let current = null;

    for (const line of lines) {
      if (pattern.test(line.trim())) {
        if (current) sections.push(current);
        current = { title: line.trim().replace(/:$/, ""), lines: [] };
      } else if (current) {
        current.lines.push(line);
      } else {
        if (!sections.length) current = { title: "", lines: [line] };
        else current.lines.push(line);
      }
    }
    if (current) sections.push(current);

    if (sections.length <= 1 && !sections[0]?.title) {
      return `<div class="compliance-section-body">${escapeHtml(text)}</div>`;
    }

    return sections
      .map((sec) => {
        const body = sec.lines.join("\n").trim();
        const isStatus = sec.title.toLowerCase().startsWith("current status");
        const renderedBody = isStatus
          ? `<span class="badge ${statusBadgeClass(body)}">${escapeHtml(body)}</span>`
          : `<div class="compliance-section-body">${escapeHtml(body)}</div>`;

        return `
          ${sec.title ? `<div class="compliance-section-title">${escapeHtml(sec.title)}</div>` : ""}
          ${renderedBody}
        `;
      })
      .join("");
  }

  function renderWelcomeCard() {
    const greeting =
      state.language === "kn"
        ? "ನಮಸ್ಕಾರ! ನಾನು BidAssist AI — ನಿಮ್ಮ ಟೆಂಡರ್, ಕಾನೂನು ಮತ್ತು ಬಿಡ್ ಅನುಸರಣೆ ಸಹಾಯಕ."
        : "Hello! I am BidAssist AI — your intelligent Tender, Legal & Bid Compliance Assistant.";
    const subtext =
      state.language === "kn"
        ? "ಟೆಂಡರ್ PDF/DOCX ದಾಖಲೆಗಳನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಅಥವಾ ಅರ್ಹತೆ, EMD, ವಹಿವಾಟು, ಕಾನೂನು ಷರತ್ತುಗಳು ಮತ್ತು ಅನುಸರಣೆ ಸ್ಥಿತಿಯ ಬಗ್ಗೆ ಪ್ರಶ್ನೆ ಕೇಳಿ."
        : "Upload your tender PDF or DOCX documents, or ask about eligibility, turnover, EMD, legal clauses, missing documents, and your compliance score.";

    els.chatMessages.innerHTML = `
      <div class="card border-primary-subtle shadow-sm mx-auto my-3" style="max-width: 720px;">
        <div class="card-body p-4">
          <div class="d-flex align-items-center gap-3 mb-3">
            <div class="chat-avatar ai" style="width:44px;height:44px;font-size:1.2rem;">
              <i class="bi bi-shield-check"></i>
            </div>
            <div>
              <h2 class="h5 mb-0 text-primary fw-bold">BidAssist AI</h2>
              <small class="text-muted">Tender • Financial • Technical • Legal • Compliance</small>
            </div>
          </div>
          <p class="mb-2 fw-medium">${escapeHtml(greeting)}</p>
          <p class="text-muted small mb-3">${escapeHtml(subtext)}</p>
          <div class="row g-2 small">
            <div class="col-sm-6">
              <div class="p-2 rounded bg-light border">
                <i class="bi bi-file-earmark-check text-primary me-1"></i>
                <strong>Document RAG:</strong> Cites exact page &amp; section
              </div>
            </div>
            <div class="col-sm-6">
              <div class="p-2 rounded bg-light border">
                <i class="bi bi-database-check text-primary me-1"></i>
                <strong>MySQL Sync:</strong> Live compliance &amp; missing docs
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function appendMessageBubble(msg) {
    const existingWelcome = els.chatMessages.querySelector(".card.border-primary-subtle");
    if (existingWelcome) existingWelcome.remove();

    const isUser = msg.role === "user";
    const row = document.createElement("div");
    row.className = `chat-row ${isUser ? "user" : "assistant"}`;

    const avatarHtml = isUser
      ? `<div class="chat-avatar user"><i class="bi bi-person-fill"></i></div>`
      : `<div class="chat-avatar ai"><i class="bi bi-robot"></i></div>`;

    const bodyHtml = isUser
      ? `<div class="compliance-section-body">${escapeHtml(msg.content)}</div>`
      : formatAiContent(msg.content);

    let sourcesHtml = "";
    if (!isUser && Array.isArray(msg.sources) && msg.sources.length > 0) {
      const chips = msg.sources
        .map((s) => {
          const pageLabel = s.page_number ? `Page ${s.page_number}` : s.section_title || "Section";
          return `<span class="source-chip" title="${escapeHtml(s.excerpt || "")}">
            <i class="bi bi-file-earmark-text"></i>
            ${escapeHtml(s.document_name)} (${escapeHtml(pageLabel)})
          </span>`;
        })
        .join(" ");
      sourcesHtml = `<div class="mt-2 pt-2 border-top d-flex flex-wrap gap-1">${chips}</div>`;
    }

    const actionsHtml = !isUser
      ? `<div class="d-flex justify-content-end mt-2">
           <button type="button" class="btn btn-link btn-sm p-0 text-decoration-none text-muted copy-btn" title="Copy response">
             <i class="bi bi-clipboard me-1"></i>Copy
           </button>
         </div>`
      : "";

    const bubble = `
      <div class="chat-bubble ${isUser ? "user" : "assistant"}">
        ${bodyHtml}
        ${sourcesHtml}
        ${actionsHtml}
      </div>
    `;

    row.innerHTML = isUser ? `${bubble}${avatarHtml}` : `${avatarHtml}${bubble}`;

    if (!isUser) {
      const copyBtn = row.querySelector(".copy-btn");
      copyBtn?.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(msg.content || "");
          copyBtn.innerHTML = `<i class="bi bi-check2 text-success me-1"></i>Copied`;
          setTimeout(() => {
            copyBtn.innerHTML = `<i class="bi bi-clipboard me-1"></i>Copy`;
          }, 1800);
        } catch {
          // Clipboard fallback ignored cleanly
        }
      });
    }

    els.chatMessages.appendChild(row);
    els.chatMessages.scrollTop = els.chatMessages.scrollHeight;
  }

  function renderConversationsList(conversations) {
    state.conversations = conversations || [];
    if (!state.conversations.length) {
      els.conversationList.innerHTML = `<div class="text-center text-muted small py-4">No conversations yet.<br/>Click "New Conversation" or ask a question.</div>`;
      return;
    }

    els.conversationList.innerHTML = state.conversations
      .map((c) => {
        const active = Number(c.id) === Number(state.conversationId) ? "active" : "";
        return `
          <div class="conversation-item ${active}" data-conv-id="${c.id}">
            <div class="fw-semibold text-truncate small text-dark">${escapeHtml(c.title || "Conversation")}</div>
            <div class="d-flex justify-content-between align-items-center mt-1">
              <span class="badge bg-primary-subtle text-primary-emphasis" style="font-size:0.7rem;">
                ${c.language === "kn" ? "ಕನ್ನಡ" : "EN"}
              </span>
              <small class="text-muted" style="font-size:0.72rem;">${c.message_count ?? 0} msgs</small>
            </div>
          </div>
        `;
      })
      .join("");

    els.conversationList.querySelectorAll(".conversation-item").forEach((el) => {
      el.addEventListener("click", async () => {
        const convId = Number(el.dataset.convId);
        await loadHistory(convId);
        closeSidebarMobile();
      });
    });
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, {
      credentials: "same-origin",
      ...options,
    });
    const contentType = res.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await res.json() : null;
    if (!res.ok) {
      if (res.status === 401 && data?.login_url) {
        window.location.href = data.login_url;
      }
      throw new Error(data?.error || `Request failed (${res.status})`);
    }
    return data;
  }

  async function loadConversations() {
    const params = state.tenderId ? `?tender_id=${encodeURIComponent(state.tenderId)}` : "";
    const data = await apiFetch(`/chatbot/conversations${params}`);
    renderConversationsList(data.conversations);
  }

  async function loadHistory(conversationId = null) {
    const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : "";
    const data = await apiFetch(`/chatbot/history${query}`);
    renderConversationsList(data.conversations);

    if (data.conversation) {
      state.conversationId = data.conversation.id;
      els.activeChatTitle.textContent = data.conversation.title || "BidAssist Conversation";
      renderConversationsList(data.conversations);
    } else {
      state.conversationId = null;
      els.activeChatTitle.textContent = "New BidAssist Conversation";
    }

    els.chatMessages.innerHTML = "";
    if (!data.messages || !data.messages.length) {
      renderWelcomeCard();
    } else {
      data.messages.forEach(appendMessageBubble);
    }
  }

  async function loadSuggestions() {
    const params = new URLSearchParams({ language: state.language });
    if (state.tenderId) params.set("tender_id", state.tenderId);
    const data = await apiFetch(`/chatbot/suggestions?${params.toString()}`);

    els.suggestionsContainer.innerHTML = (data.suggestions || [])
      .map(
        (q) =>
          `<button type="button" class="btn btn-outline-primary btn-sm suggestion-pill">${escapeHtml(q)}</button>`
      )
      .join("");

    els.suggestionsContainer.querySelectorAll(".suggestion-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        els.questionInput.value = btn.textContent;
        sendQuestion(btn.textContent);
      });
    });
  }

  async function createNewConversation() {
    const data = await apiFetch("/chatbot/new", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tender_id: state.tenderId,
        language: state.language,
      }),
    });
    state.conversationId = data.conversation.id;
    els.activeChatTitle.textContent = data.conversation.title || "New BidAssist Conversation";
    els.chatMessages.innerHTML = "";
    renderWelcomeCard();
    await loadConversations();
    closeSidebarMobile();
  }

  async function sendQuestion(rawQuestion) {
    const question = (rawQuestion || "").trim();
    if (!question || state.isSending) return;

    state.isSending = true;
    els.btnSend.disabled = true;
    els.questionInput.value = "";
    autoResizeTextarea();

    appendMessageBubble({ role: "user", content: question });
    els.typingIndicator.classList.remove("d-none");

    try {
      const data = await apiFetch("/chatbot/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          conversation_id: state.conversationId,
          tender_id: state.tenderId,
          language: state.language,
        }),
      });
      state.conversationId = data.conversation_id;
      appendMessageBubble({
        role: "assistant",
        content: data.answer,
        sources: data.sources || [],
      });
      await loadConversations();
      if (state.conversations.length) {
        const current = state.conversations.find((c) => Number(c.id) === Number(state.conversationId));
        if (current) els.activeChatTitle.textContent = current.title;
      }
    } catch (err) {
      appendMessageBubble({
        role: "assistant",
        content: `Error: ${err.message || "Unable to get a response right now."}`,
      });
    } finally {
      state.isSending = false;
      els.btnSend.disabled = false;
      els.typingIndicator.classList.add("d-none");
      els.questionInput.focus();
    }
  }

  async function clearConversation(clearAll = false) {
    const msg = clearAll
      ? "Clear ALL BidAssist AI conversation history?"
      : "Clear the current conversation?";
    if (!window.confirm(msg)) return;

    const query = !clearAll && state.conversationId ? `?conversation_id=${encodeURIComponent(state.conversationId)}` : "";
    await apiFetch(`/chatbot/clear${query}`, { method: "DELETE" });
    state.conversationId = null;
    await loadHistory(null);
  }

  async function handleFileUpload(file) {
    if (!file) return;
    els.uploadStatusBar.classList.remove("d-none", "alert-success", "alert-danger");
    els.uploadStatusBar.classList.add("alert-info", "d-flex");
    els.uploadSpinner.classList.remove("d-none");
    els.uploadStatusText.textContent = `Uploading & indexing "${file.name}" for RAG...`;

    const formData = new FormData();
    formData.append("file", file);
    if (state.tenderId) formData.append("tender_id", String(state.tenderId));

    try {
      const data = await apiFetch("/chatbot/upload", {
        method: "POST",
        body: formData,
      });
      els.uploadStatusBar.classList.remove("alert-info");
      els.uploadStatusBar.classList.add("alert-success");
      els.uploadSpinner.classList.add("d-none");
      els.uploadStatusText.textContent = `Indexed "${data.document_name}" (${data.pages_extracted} pages/sections, ${data.chunks_indexed} chunks${data.ocr_pages ? `, ${data.ocr_pages} OCR pages` : ""}).`;
      setTimeout(() => els.uploadStatusBar.classList.add("d-none"), 6000);
    } catch (err) {
      els.uploadStatusBar.classList.remove("alert-info");
      els.uploadStatusBar.classList.add("alert-danger");
      els.uploadSpinner.classList.add("d-none");
      els.uploadStatusText.textContent = `Upload failed: ${err.message}`;
    } finally {
      els.tenderFileInput.value = "";
    }
  }

  async function openSourcesModal() {
    const modal = new bootstrap.Modal(document.getElementById("sourcesModal"));
    els.sourcesModalBody.innerHTML = `<div class="text-center text-muted py-4">Loading sources...</div>`;
    modal.show();

    const params = new URLSearchParams();
    if (state.conversationId) params.set("conversation_id", String(state.conversationId));
    if (state.tenderId) params.set("tender_id", String(state.tenderId));

    try {
      const data = await apiFetch(`/chatbot/sources?${params.toString()}`);
      const docs = data.documents || [];
      const cited = data.cited_sources || [];

      const docsHtml = docs.length
        ? `<ul class="list-group mb-4">${docs
            .map(
              (d) => `<li class="list-group-item d-flex justify-content-between align-items-center">
                <span><i class="bi bi-file-earmark-pdf text-primary me-2"></i>${escapeHtml(d.file_name || d.document_name || "Document")}</span>
                <span class="badge bg-primary-subtle text-primary-emphasis">${escapeHtml(d.verification_status || "Indexed")}</span>
              </li>`
            )
            .join("")}</ul>`
        : `<p class="text-muted small mb-4">No uploaded tender documents found for this scope yet.</p>`;

      const citedHtml = cited.length
        ? cited
            .map(
              (s) => `<div class="border rounded p-2 mb-2 bg-light">
                <div class="fw-semibold small text-primary">${escapeHtml(s.document_name)} — Page ${escapeHtml(String(s.page_number || "?"))} ${s.section_title ? `(${escapeHtml(s.section_title)})` : ""}</div>
                <div class="small text-muted mt-1">${escapeHtml(s.excerpt || "")}</div>
              </div>`
            )
            .join("")
        : `<p class="text-muted small">No sources cited in the current conversation yet.</p>`;

      els.sourcesModalBody.innerHTML = `
        <h6 class="fw-bold mb-2">Uploaded &amp; Indexed Documents</h6>
        ${docsHtml}
        <h6 class="fw-bold mb-2">Cited Document Excerpts</h6>
        ${citedHtml}
      `;
    } catch (err) {
      els.sourcesModalBody.innerHTML = `<div class="alert alert-danger mb-0">${escapeHtml(err.message)}</div>`;
    }
  }

  function autoResizeTextarea() {
    els.questionInput.style.height = "auto";
    els.questionInput.style.height = `${Math.min(els.questionInput.scrollHeight, 130)}px`;
  }

  function openSidebarMobile() {
    els.sidebar.classList.add("open");
    els.backdrop.classList.remove("d-none");
  }

  function closeSidebarMobile() {
    els.sidebar.classList.remove("open");
    els.backdrop.classList.add("d-none");
  }

  function setLanguage(lang) {
    state.language = lang;
    els.btnLangEn.classList.toggle("active", lang === "en");
    els.btnLangEn.classList.toggle("btn-light", lang === "en");
    els.btnLangEn.classList.toggle("btn-outline-light", lang !== "en");

    els.btnLangKn.classList.toggle("active", lang === "kn");
    els.btnLangKn.classList.toggle("btn-light", lang === "kn");
    els.btnLangKn.classList.toggle("btn-outline-light", lang !== "kn");

    els.questionInput.placeholder =
      lang === "kn"
        ? "ಟೆಂಡರ್ ಅರ್ಹತೆ, ವಹಿವಾಟು, EMD, ಕಾನೂನು ಷರತ್ತುಗಳು ಅಥವಾ ಕೊರತೆ ದಾಖಲೆಗಳ ಬಗ್ಗೆ ಕೇಳಿ..."
        : "Ask about tender eligibility, turnover, EMD, legal clauses, missing documents, or compliance score...";

    loadSuggestions();
    if (!state.conversationId) renderWelcomeCard();
  }

  function exportCurrentConversation(fmt) {
    if (!state.conversationId) {
      window.alert("Start or select a conversation first to export it.");
      return;
    }
    window.location.href = `/chatbot/export?conversation_id=${encodeURIComponent(state.conversationId)}&format=${encodeURIComponent(fmt)}`;
  }

  // Event Bindings
  els.chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    sendQuestion(els.questionInput.value);
  });

  els.questionInput.addEventListener("input", autoResizeTextarea);
  els.questionInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendQuestion(els.questionInput.value);
    }
  });

  els.btnNewChat.addEventListener("click", createNewConversation);
  els.btnClearAll.addEventListener("click", () => clearConversation(true));
  els.btnClearCurrent.addEventListener("click", () => clearConversation(false));
  els.btnUploadTrigger.addEventListener("click", () => els.tenderFileInput.click());
  els.btnComposerUpload.addEventListener("click", () => els.tenderFileInput.click());
  els.tenderFileInput.addEventListener("change", (e) => handleFileUpload(e.target.files?.[0]));
  els.btnViewSources.addEventListener("click", openSourcesModal);
  els.btnLangEn.addEventListener("click", () => setLanguage("en"));
  els.btnLangKn.addEventListener("click", () => setLanguage("kn"));
  els.btnToggleSidebar.addEventListener("click", openSidebarMobile);
  els.backdrop.addEventListener("click", closeSidebarMobile);
  els.btnExportTxt.addEventListener("click", () => exportCurrentConversation("txt"));
  els.btnExportJson.addEventListener("click", () => exportCurrentConversation("json"));

  els.btnSummarizeDocs.addEventListener("click", () => {
    const prompt =
      state.language === "kn"
        ? "ದಯವಿಟ್ಟು ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ಟೆಂಡರ್ ದಾಖಲೆಗಳ ಸಾರಾಂಶ ನೀಡಿ ಮತ್ತು ಮುಖ್ಯ ಕಾನೂನು ಷರತ್ತುಗಳು ಹಾಗೂ ಅಪಾಯಗಳನ್ನು ಗುರುತಿಸಿ."
        : "Summarize the uploaded tender documents, identify important clauses, and highlight legal risks.";
    sendQuestion(prompt);
  });

  els.btnToggleSuggestions.addEventListener("click", () => {
    const hidden = els.suggestionsContainer.classList.toggle("d-none");
    els.btnToggleSuggestions.textContent = hidden ? "Show" : "Hide";
  });

  els.tenderSelect.addEventListener("change", async () => {
    state.tenderId = els.tenderSelect.value ? Number(els.tenderSelect.value) : null;
    await loadSuggestions();
    await loadConversations();
  });

  // Initial Load
  (async function init() {
    try {
      await Promise.all([loadHistory(null), loadSuggestions()]);
    } catch (err) {
      console.error("BidAssist init error:", err);
      renderWelcomeCard();
    }
  })();
})();
