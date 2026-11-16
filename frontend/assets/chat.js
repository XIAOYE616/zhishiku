
    const input = document.querySelector("#message-input");
    let conversationLoadSerial = 0, creatingConversation = false, conversationCache = [],voiceInputActive=false;
    window.addEventListener('zhi-voice-state',e=>{voiceInputActive=e.detail.active;});
    function announceConversation() {
      window.dispatchEvent(new CustomEvent('zhi-chat-selected', {detail:{user:window.currentWorkspaceUser,id:currentConversationId}}));
    }
    const splashScreen = document.querySelector("#splash-screen");
    const messages = document.querySelector("#messages");
    const welcome = document.querySelector("#welcome");
    const toast = document.querySelector("#toast");
    const conversationMenu = document.querySelector("#conversation-menu");
    const deleteConversationAction = document.querySelector("#delete-conversation-action");
    const messageMenu = document.querySelector("#message-menu");
    const deleteMessageAction = document.querySelector("#delete-message-action");
    const knowledgeDocumentMenu = document.querySelector("#knowledge-document-menu");
    const deleteKnowledgeDocumentAction = document.querySelector("#delete-knowledge-document-action");
    const title = document.querySelector("#conversation-title");
    const historyList = document.querySelector("#history-list");
    const API_BASE_URL = window.location.protocol === "file:" ? "http://127.0.0.1:8002" : "";
    const authModal = document.querySelector("#auth-modal");
    const loginButton = document.querySelector("#login-button");
    const logoutButton = document.querySelector("#logout-button");
    const loginForm = document.querySelector("#login-form");
    const authError = document.querySelector("#auth-error");
    const authTitle = document.querySelector("#auth-title");
    const authToggle = document.querySelector("#auth-toggle");
    const userName = document.querySelector("#user-name");
    const userAvatar = document.querySelector("#user-avatar");
    const sendButton = document.querySelector(".send-button");
    const knowledgeUploadButton = document.querySelector("#knowledge-upload-button");
    const pdfToWordButton = document.querySelector("#pdf-to-word-button");
    
    
    const knowledgeFileInput = document.querySelector("#knowledge-file-input");
    const pdfToWordFileInput = document.querySelector("#pdf-to-word-file-input");
    const knowledgeUploadStatus = document.querySelector("#knowledge-upload-status");
    const knowledgeList = document.querySelector("#knowledge-list");
    const knowledgeCount = document.querySelector("#knowledge-count");
    const knowledgeTaskPanel = document.querySelector("#knowledge-task-panel");
    const knowledgeTaskIcon = document.querySelector("#knowledge-task-icon");
    const knowledgeTaskTitle = document.querySelector("#knowledge-task-title");
    const knowledgeTaskStage = document.querySelector("#knowledge-task-stage");
    const knowledgeTaskPercent = document.querySelector("#knowledge-task-percent");
    const knowledgeTaskProgress = document.querySelector("#knowledge-task-progress");
    const knowledgeTaskError = document.querySelector("#knowledge-task-error");
    const knowledgeTaskProgressbar = knowledgeTaskPanel?.querySelector('[role="progressbar"]');
    const pdfToWordPanel = document.querySelector("#pdf-to-word-panel");
    const pdfToWordIcon = document.querySelector("#pdf-to-word-icon");
    const pdfToWordTitle = document.querySelector("#pdf-to-word-title");
    const pdfToWordStage = document.querySelector("#pdf-to-word-stage");
    const pdfToWordPercent = document.querySelector("#pdf-to-word-percent");
    const pdfToWordProgress = document.querySelector("#pdf-to-word-progress");
    const pdfToWordMessage = document.querySelector("#pdf-to-word-message");
    const pdfToWordDownload = document.querySelector("#pdf-to-word-download");
    const pdfToWordProgressbar = pdfToWordPanel?.querySelector('[role="progressbar"]');
    const imageCreationButton = document.querySelector("#image-creation-button");
    const imageModal = document.querySelector("#image-modal");
    const imageCloseButton = document.querySelector("#image-close-button");
    const imageForm = document.querySelector("#image-form");
    const imagePrompt = document.querySelector("#image-prompt");
    const imageReferenceInput = document.querySelector("#image-reference-input");
    const imageReferenceHint = document.querySelector("#image-reference-hint");
    const imageGenerateButton = document.querySelector("#image-generate-button");
    const imageStatus = document.querySelector("#image-status");
    const imageResult = document.querySelector("#image-result");
    const generatedImage = document.querySelector("#generated-image");
    const imageOriginalLink = document.querySelector("#image-original-link");
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    const deepThinkingButton = document.querySelector("#deep-thinking-button");
    const deepThinkingStatus = document.querySelector("#deep-thinking-status");
    const webSearchButton = document.querySelector("#web-search-button");
    const webSearchStatus = document.querySelector("#web-search-status");
    const graphRagButton = document.querySelector("#graph-rag-button");
    const docModeButton = document.querySelector("#doc-mode-button");
    const docModeStatus = document.querySelector("#doc-mode-status");
    const graphRagStatus = document.querySelector("#graph-rag-status");
    const memoryEnhancedButton = document.querySelector('#memory-enhanced-button');
    const memoryEnhancedStatus = document.querySelector('#memory-enhanced-status');
    const composer = document.querySelector("#composer");
    const stopGenerationButton = document.querySelector("#stop-generation-button");
    const copyConversationButton = document.querySelector("#copy-conversation-button");
    const exportConversationButton = document.querySelector("#export-conversation-button");
    const knowledgeSearchInput = document.querySelector("#knowledge-search-input");
    const knowledgeTypeFilter = document.querySelector("#knowledge-type-filter");
    const knowledgeStatusFilter = document.querySelector("#knowledge-status-filter");
    const knowledgeDropzone = document.querySelector("#knowledge-dropzone");
    const uploadQueue = document.querySelector("#upload-queue");
    const mobileSidebarButton = document.querySelector("#mobile-sidebar-button");
    const mobileToolsButton = document.querySelector("#mobile-tools-button");
    const workspacePanel = document.querySelector("#workspace-panel");
    const workspaceCloseButton = document.querySelector("#workspace-close-button");
    const workspaceTabs = [...document.querySelectorAll("[data-workspace-tab]")];
    const workspaceViews = [...document.querySelectorAll("[data-workspace-view]")];
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    

    function dismissSplashScreen() {
      if (!splashScreen) return;

      splashScreen.classList.add("is-leaving");
      window.setTimeout(() => splashScreen.remove(), 420);
    }

    const prefersReducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;
    window.addEventListener("load", () => {
      window.setTimeout(
        dismissSplashScreen,
        prefersReducedMotion ? 0 : 680
      );
    }, { once: true });

    const capabilityStatus = document.querySelector(".status");
    capabilityStatus.textContent = "工具按需开启，任务状态在执行时更新。";
    let isSending = false;
    let currentConversationId = null;
    let menuConversation = null;
    let menuMessage = null;
    let menuKnowledgeDocument = null;
    let authMode = "login";
    let chatMode = "normal";
    let useWebSearch = false;
    let uploadMaxBytes=50*1024*1024;
    let useGraphRag = false;
    let memoryEnhanced = false, memoryToggleVersion = 0;
    let docMode = false;
    
    
    
    
    
    
    
    
    
    let activeAbortController = null;
    let knowledgeDocuments = [];
    const knowledgeDocumentStates = new Map();
    let knowledgeSearchTerm = "";
    let knowledgeType = "all";
    let knowledgeStatus = "all";

    

    

    let workspaceTab = "tools";
    let workspaceReturnFocus = null;

    function setWorkspaceOpen(open) {
      const wasOpen = document.body.classList.contains("tools-open");
      const focusWasInside = workspacePanel.contains(document.activeElement);
      if (open && !wasOpen) workspaceReturnFocus = document.activeElement;
      document.body.classList.toggle("tools-open", open);
      mobileToolsButton.setAttribute("aria-expanded", String(open));
      mobileToolsButton.setAttribute("aria-label", open ? "关闭工作区" : "打开工作区");
      mobileToolsButton.title = open ? "关闭工作区" : "打开工作区";
      workspacePanel.toggleAttribute("inert", !open);
      workspacePanel.setAttribute("aria-hidden", String(!open));
      if (open) document.body.classList.remove("sidebar-open");
      if (open && !wasOpen) workspaceCloseButton.focus();
      if (!open && wasOpen && focusWasInside) {
        (workspaceReturnFocus?.isConnected ? workspaceReturnFocus : mobileToolsButton).focus();
      }
    }

    function setWorkspaceTab(tab) {
      workspaceTab = ["tools", "files"].includes(tab) ? tab : "tools";
      workspaceTabs.forEach((button) => {
        const active = button.dataset.workspaceTab === workspaceTab;
        button.classList.toggle("is-active", active);
        if (active) button.setAttribute("aria-current", "page");
        else button.removeAttribute("aria-current");
      });
      workspaceViews.forEach((view) => {
        view.hidden = view.dataset.workspaceView !== workspaceTab;
      });
      
    }

    

    

    

    

    

    

    

    

    

    

    

    

    

    

    function getToken() {
      return localStorage.getItem("access_token");
    }

    async function readApiResponse(response) {
      const contentType = response.headers.get("content-type") || "";
      if (contentType.includes("application/json")) {
        return response.json();
      }

      const text = await response.text();
      return { detail: text || `后端服务错误 (${response.status})` };
    }

    function openLoginModal() {
      authError.textContent = "";
      setAuthMode("login");
      authModal.hidden = false;
      document.querySelector("#login-userid").focus();
    }

    function setAuthMode(mode) {
      authMode = mode;
      const isRegister = mode === "register";
      authTitle.textContent = isRegister ? "注册智识库" : "登录智识库";
      loginForm.querySelector('button[type="submit"]').textContent = isRegister
        ? "注册并开始聊天"
        : "登录并开始聊天";
      authToggle.textContent = isRegister ? "已有账号？去登录" : "没有账号？去注册";
      authError.textContent = "";
    }

    function setChatMode(mode) {
      chatMode = mode;
      const isDeep = mode === "deep";
      deepThinkingButton.classList.toggle("is-active", isDeep);
      deepThinkingButton.setAttribute("aria-pressed", String(isDeep));
      deepThinkingStatus.textContent = isDeep
        ? "已开启深度思考"
        : "启用深度思考分析复杂问题";
    }

    function setWebSearch(enabled) {
      useWebSearch = enabled;
      webSearchButton.classList.toggle("is-active", enabled);
      webSearchButton.setAttribute("aria-pressed", String(enabled));
      webSearchStatus.textContent = enabled
        ? "已开启，天气与新闻自动走快速通道"
        : "使用互联网资料补充回答";
    }

    function setGraphRag(enabled) {
      useGraphRag = enabled;
      graphRagButton.classList.toggle("is-active", enabled);
      graphRagButton.setAttribute("aria-pressed", String(enabled));
      graphRagStatus.textContent = enabled
        ? "已开启，将查询知识关系"
        : "按需查询知识关系";
    }

    function setDocMode(enabled) {
      docMode = enabled;
      docModeButton.classList.toggle("is-active", enabled);
      docModeButton.setAttribute("aria-pressed", String(enabled));
      docModeStatus.textContent = enabled
        ? "已开启，回答将生成为 Word 文档"
        : "生成可下载的 Word 文档";
    }

    function setMemoryEnhanced(enabled, persist = false) {
      memoryEnhanced = Boolean(enabled);
      memoryEnhancedButton.classList.toggle('is-active', memoryEnhanced);
      memoryEnhancedButton.setAttribute('aria-pressed', String(memoryEnhanced));
      memoryEnhancedStatus.textContent = memoryEnhanced ? '已开启，检索相关历史记忆' : '检索相关历史记录，可能增加耗时';
      if (persist && window.currentWorkspaceUser) {
        try { localStorage.setItem(`zhi:memory-enhanced:${window.currentWorkspaceUser}`, String(memoryEnhanced)); } catch {}
      }
    }

    function setLoggedInUser(userid) {
      window.currentWorkspaceUser = userid;
      const ownerToken=getToken();fetch(`${API_BASE_URL}/api/knowledge/capabilities`,{headers:{Authorization:`Bearer ${ownerToken}`}}).then(r=>r.ok?r.json():null).then(c=>{if(ownerToken===getToken()&&c?.max_upload_bytes)uploadMaxBytes=c.max_upload_bytes;}).catch(()=>{});
      memoryToggleVersion++;
      memoryEnhancedButton.disabled = false;
      let savedMemoryMode = false;
      try { savedMemoryMode = localStorage.getItem(`zhi:memory-enhanced:${userid}`) === 'true'; } catch {}
      setMemoryEnhanced(savedMemoryMode);
      window.dispatchEvent(new CustomEvent("workspace-user", { detail: { userid } }));
      userName.textContent = `用户 ${userid}`;
      userAvatar.textContent = String(userid).slice(-1);
      loginButton.hidden = true;
      logoutButton.hidden = false;
    }

    function setLoggedOutUser() {
      window.currentWorkspaceUser = null;
      memoryToggleVersion++;
      memoryEnhancedButton.disabled = false;
      setMemoryEnhanced(false);
      window.dispatchEvent(new CustomEvent("workspace-user", { detail: { userid: null } }));
      userName.textContent = "未登录用户";
      userAvatar.textContent = "?";
      loginButton.hidden = false;
      logoutButton.hidden = true;
    }

    function resetConversationView() {
      conversationLoadSerial++;
      activeAbortController?.abort();
      window.dispatchEvent(new Event("workspace-chat"));
      currentConversationId = null;
      announceConversation();
      messages.innerHTML = "";
      welcome.hidden = false;
      title.textContent = "新对话";
      historyList.querySelectorAll(".history-item").forEach((item) => {
        item.classList.remove("active");
      });
    }

    function renderConversations(conversations) {
      conversationCache = conversations;
      historyList.innerHTML = "";
      const filter = document.querySelector('#conversation-search').value.trim().toLowerCase();
      const groups = new Set();
      conversations.filter(c=>c.title.toLowerCase().includes(filter)).forEach((conversation) => {
        const stamp = new Date(conversation.updated_at || conversation.created_at);
        const age = (Date.now()-stamp.getTime())/86400000;
        const group = age<1?'最近一天':age<7?'最近七天':'更早';
        if(!groups.has(group)){const heading=document.createElement('div');heading.className='history-group';heading.textContent=group;historyList.append(heading);groups.add(group);}
        const row=document.createElement('div');row.className='history-row';
        const item = document.createElement("button");
        item.className = "history-item";
        item.type = "button";
        item.dataset.conversationId = String(conversation.id);
        item.textContent = conversation.title;
        item.title = conversation.title;
        item.classList.toggle("active", conversation.id === currentConversationId);
        const more=document.createElement('details');more.className='conversation-more';
        const summary=document.createElement('summary');summary.textContent='···';summary.setAttribute('aria-label',`管理会话 ${conversation.title}`);
        const menu=document.createElement('div');menu.className='conversation-menu';
        const rename=document.createElement('button');rename.type='button';rename.textContent='重命名';
        rename.onclick=async event=>{event.stopPropagation();more.open=false;const value=prompt('会话名称',conversation.title);if(!value?.trim())return;try{const response=await fetch(`${API_BASE_URL}/api/conversations/${conversation.id}`,{method:'PATCH',headers:{Authorization:`Bearer ${getToken()}`,'Content-Type':'application/json'},body:JSON.stringify({title:value.trim()})});const result=await readApiResponse(response);if(!response.ok)throw new Error(result.detail||'重命名失败');if(currentConversationId===conversation.id)title.textContent=value.trim();await loadConversations();}catch(error){showToast(error.message);}};
        const remove=document.createElement('button');remove.type='button';remove.textContent='删除';remove.onclick=async event=>{event.stopPropagation();more.open=false;if(isSending)return showToast('请先停止当前回答');if(confirm(`删除会话“${conversation.title}”？`))try{await deleteConversation(conversation.id);}catch(error){showToast(error.message);}};
        menu.append(rename,remove);more.append(summary,menu);row.append(item,more);historyList.append(row);
      });
    }
    document.querySelector('#conversation-search').addEventListener('input',()=>renderConversations(conversationCache));

    async function loadConversations() {
      const token = getToken();
      if (!token) {
        historyList.innerHTML = "";
        return;
      }

      try {
        const response = await fetch(`${API_BASE_URL}/api/conversations`, {
          headers: { Authorization: `Bearer ${token}` }
        });
        const data = await readApiResponse(response);
        if (!response.ok) throw new Error(data.detail || "无法加载历史会话");
        renderConversations(data.data);
      } catch (error) {
        historyList.innerHTML = "";
        showToast(error.message || "无法加载历史会话");
      }
    }

    async function createConversation(conversationTitle) {
      const token = getToken();
      const response = await fetch(`${API_BASE_URL}/api/conversations`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ title: conversationTitle })
      });
      const data = await readApiResponse(response);
      if (!response.ok) throw new Error(data.detail || "创建会话失败");

      currentConversationId = data.data.id;
      announceConversation();
      title.textContent = data.data.title;
      await loadConversations();
      return data.data;
    }

    async function deleteConversation(conversationId) {
      const token = getToken();
      const response = await fetch(
        `${API_BASE_URL}/api/conversations/${conversationId}`,
        {
          method: "DELETE",
          headers: { Authorization: `Bearer ${token}` }
        }
      );
      const data = await readApiResponse(response);

      if (!response.ok) {
        throw new Error(data.detail || "删除会话失败");
      }

      if (currentConversationId === conversationId) {
        resetConversationView();
      }

      await loadConversations();
      return data;
    }

    async function deleteMessage(messageId) {
      const token = getToken();
      const response = await fetch(
        `${API_BASE_URL}/api/messages/${messageId}`,
        {
          method: "DELETE",
          headers: { Authorization: `Bearer ${token}` }
        }
      );
      const data = await readApiResponse(response);

      if (!response.ok) {
        throw new Error(data.detail || "删除消息失败");
      }

      return data;
    }

    async function deleteKnowledgeDocument(documentId) {
      const token = getToken();
      const response = await fetch(
        `${API_BASE_URL}/api/knowledge/documents/${documentId}`,
        {
          method: "DELETE",
          headers: { Authorization: `Bearer ${token}` }
        }
      );
      const data = await readApiResponse(response);

      if (!response.ok) {
        throw new Error(data.detail || "删除知识库文件失败");
      }

      await loadKnowledgeDocuments();
      return data;
    }

    async function previewKnowledgeDocument(documentId, filename) {
      const token = getToken();
      const previewTab = window.open("about:blank", "_blank");

      if (!previewTab) {
        showToast("浏览器拦截了预览窗口");
        return;
      }

      previewTab.document.title = filename;

      try {
        const response = await fetch(
          `${API_BASE_URL}/api/knowledge/documents/${documentId}/file`,
          {
            headers: { Authorization: `Bearer ${token}` }
          }
        );

        if (!response.ok) {
          const data = await readApiResponse(response);
          throw new Error(data.detail || "无法打开原文件");
        }

        const isTextFile = filename.toLowerCase().endsWith(".txt");
        let previewBlob;

        if (isTextFile) {
          // 显式写入 UTF-8 meta，避免 Blob URL 预览时浏览器按系统编码猜测。
          const text = await response.text();
          const escapedText = text
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;");
          previewBlob = new Blob(
            [
              "<!doctype html><html><head><meta charset=\"UTF-8\">",
              "<title>", filename, "</title>",
              "<style>body{margin:0;padding:28px;background:#f7f8f5;color:#252a25;",
              "font:15px/1.7 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}",
              "pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}</style>",
              "</head><body><pre>", escapedText, "</pre></body></html>"
            ],
            { type: "text/html; charset=utf-8" }
          );
        } else {
          previewBlob = await response.blob();
        }

        const fileUrl = URL.createObjectURL(previewBlob);
        previewTab.location.href = fileUrl;

        window.setTimeout(() => URL.revokeObjectURL(fileUrl), 120000);
      } catch (error) {
        previewTab.close();
        showToast(error.message || "打开原文件失败");
      }
    }

    async function loadConversation(conversationId, conversationTitle) {
      if(isSending || creatingConversation) return showToast('请先停止当前回答，再切换会话');
      const ticket=++conversationLoadSerial;
      window.dispatchEvent(new Event("workspace-chat"));
      const token = getToken();
      const response = await fetch(
        `${API_BASE_URL}/api/conversations/${conversationId}/messages`,
        { headers: { Authorization: `Bearer ${token}` } }
      );
      const data = await readApiResponse(response);
      if(ticket!==conversationLoadSerial || token!==getToken())return;
      if (!response.ok) throw new Error(data.detail || "无法加载对话消息");

      currentConversationId = conversationId;
      announceConversation();
      messages.innerHTML = "";
      welcome.hidden = true;
      title.textContent = conversationTitle;
      data.data.forEach((message) => {
        const element = createMessage(message.content, message.role, message.id);
        if (message.sources?.length) appendKnowledgeSources(element, message.sources);
      });
      await loadConversations();
    }

    async function syncStreamMessageIds(userMessage, assistantMessage) {
      try {
        const token = getToken();
        const response = await fetch(
          `${API_BASE_URL}/api/conversations/${currentConversationId}/messages`,
          { headers: { Authorization: `Bearer ${token}` } }
        );
        const data = await readApiResponse(response);
        if (!response.ok) return;

        const latestUserMessage = data.data.filter(
          (message) => message.role === "user"
        ).pop();
        const latestAssistantMessage = data.data.filter(
          (message) => message.role === "assistant"
        ).pop();

        if (latestUserMessage && userMessage) {
          userMessage.dataset.messageId = String(latestUserMessage.id);
        }
        if (latestAssistantMessage) {
          assistantMessage.dataset.messageId = String(latestAssistantMessage.id);
        }
      } catch {
        // The visible reply remains usable even if its id cannot be synced yet.
      }
    }

    async function restoreLogin() {
      const token = getToken();
      if (!token) {
        setLoggedOutUser();
        return;
      }

      try {
        const response = await fetch(`${API_BASE_URL}/api/user/me`, {
          headers: { Authorization: `Bearer ${token}` }
        });
        if (!response.ok) throw new Error("登录状态已失效");
        const data = await readApiResponse(response);
        setLoggedInUser(data.userid);
        await loadConversations();
        await loadKnowledgeDocuments();
      } catch (error) {
        localStorage.removeItem("access_token");
        setLoggedOutUser();
        historyList.innerHTML = "";
        renderKnowledgeDocuments([], false);
      }
    }

    function showToast(text) {
      toast.textContent = text;
      toast.classList.add("show");
      window.setTimeout(() => toast.classList.remove("show"), 2200);
    }

    function setKnowledgeUploadState(isUploading) {
      knowledgeUploadButton.disabled = isUploading;
      knowledgeUploadButton.classList.toggle("is-uploading", isUploading);
      knowledgeDropzone.classList.toggle("is-uploading", isUploading);
      knowledgeUploadStatus.textContent = isUploading
        ? "后台处理中..."
        : "支持 TXT、图片、PDF、Word、音频";
    }

    const knowledgeTaskStageLabels = {
      queued: "等待任务开始",
      parsing: "正在解析文件",
      embedding: "正在生成向量",
      graph: "正在构建知识图谱",
      completed: "处理完成",
      failed: "处理失败"
    };

    function renderKnowledgeTask(task, filename = "知识库文件") {
      const progress = Math.max(0, Math.min(100, Number(task.progress) || 0));
      const isFailed = ['failed','cancelled','needs_attention'].includes(task.status);

      knowledgeTaskPanel.hidden = false;
      knowledgeTaskPanel.classList.toggle("is-failed", isFailed);
      knowledgeTaskIcon.textContent = isFailed ? "!" : progress >= 100 ? "✓" : "↗";
      knowledgeTaskTitle.textContent = filename;
      knowledgeTaskStage.textContent = knowledgeTaskStageLabels[task.stage]
        || "正在处理知识库";
      knowledgeTaskPercent.textContent = `${progress}%`;
      knowledgeTaskProgress.style.width = `${progress}%`;
      knowledgeTaskProgressbar?.setAttribute("aria-valuenow", String(progress));
      knowledgeTaskError.hidden = !isFailed;
      knowledgeTaskError.textContent = isFailed
        ? (task.error_message || "后台处理失败，请稍后重试")
        : "";
    }

    async function pollKnowledgeTask(taskId, filename) {
      const token = getToken();

      for (let attempt = 0; attempt < 180; attempt += 1) {
        const response = await fetch(
          `${API_BASE_URL}/api/knowledge/tasks/${taskId}`,
          { headers: { Authorization: `Bearer ${token}` } }
        );
        const task = await readApiResponse(response);

        if (!response.ok) {
          throw new Error(task.detail || "无法读取知识库任务状态");
        }

        renderKnowledgeTask(task, filename);

        if (task.status === "completed") return task;
        if (['failed','cancelled','needs_attention'].includes(task.status)) {
          throw new Error(task.error_message || "知识库后台处理失败");
        }

        await new Promise((resolve) => window.setTimeout(resolve, 1500));
      }

      throw new Error("知识库处理时间过长，请稍后刷新查看");
    }

    function getKnowledgeDocumentStatus(knowledgeDocument) {
      return knowledgeDocumentStates.get(knowledgeDocument.id)
        || (Number(knowledgeDocument.chunk_count) > 0 ? "completed" : "processing");
    }

    function renderKnowledgeDocuments(documents, isLoggedIn = true) {
      knowledgeList.innerHTML = "";
      knowledgeDocuments = isLoggedIn ? documents : [];
      knowledgeCount.textContent = isLoggedIn ? `${documents.length} 个文件` : "未登录";

      if (!isLoggedIn) {
        knowledgeList.innerHTML = '<p class="knowledge-empty">登录后会显示你上传的资料。</p>';
        return;
      }

      const visibleDocuments = documents.filter((knowledgeDocument) => {
        const matchesName = knowledgeDocument.filename
          .toLowerCase()
          .includes(knowledgeSearchTerm);
        const fileType = (knowledgeDocument.file_type || "").toLowerCase();
        const matchesType = knowledgeType === "all"
          || fileType === knowledgeType
          || (knowledgeType === "image" && ["png", "jpg", "jpeg"].includes(fileType))
          || (knowledgeType === "audio" && ["wav", "mp3", "m4a", "flac", "ogg"].includes(fileType));
        const matchesStatus = knowledgeStatus === "all"
          || getKnowledgeDocumentStatus(knowledgeDocument) === knowledgeStatus;
        return matchesName && matchesType && matchesStatus;
      });

      if (!visibleDocuments.length) {
        knowledgeList.innerHTML = documents.length
          ? '<p class="knowledge-empty">没有符合当前筛选条件的文件。</p>'
          : '<p class="knowledge-empty">还没有上传资料。支持 TXT、图片、PDF、Word、音频。</p>';
        return;
      }

      visibleDocuments.forEach((knowledgeDocument) => {
        const item = document.createElement("article");
        item.className = "knowledge-document";
        item.dataset.documentId = String(knowledgeDocument.id);
        item.title = knowledgeDocument.filename;
        item.tabIndex = 0;
        item.setAttribute("role", "button");
        item.setAttribute("aria-label", `双击打开 ${knowledgeDocument.filename}`);

        const badge = document.createElement("span");
        badge.className = "knowledge-document-badge";
        badge.textContent = (knowledgeDocument.file_type || "txt").toUpperCase();

        const copy = document.createElement("div");
        copy.className = "knowledge-document-copy";
        const name = document.createElement("div");
        name.className = "knowledge-document-name";
        name.textContent = knowledgeDocument.filename;
        const meta = document.createElement("div");
        meta.className = "knowledge-document-meta";
        const uploadedAt = new Date(knowledgeDocument.created_at);
        const timeText = Number.isNaN(uploadedAt.getTime())
          ? "刚刚上传"
          : uploadedAt.toLocaleDateString("zh-CN", { month: "numeric", day: "numeric" });
        const status = getKnowledgeDocumentStatus(knowledgeDocument);
        const statusText = ({ processing: "处理中", completed: "已完成", failed: "失败" })[status] || "处理中";
        meta.textContent = `${knowledgeDocument.chunk_count} 个文本块 · ${statusText} · ${timeText}`;
        item.dataset.status = status;

        copy.append(name, meta);
        item.append(badge, copy);
        knowledgeList.append(item);
      });
    }

    async function loadKnowledgeDocuments() {
      const token = getToken();
      if (!token) {
        renderKnowledgeDocuments([], false);
        return;
      }

      try {
        const response = await fetch(`${API_BASE_URL}/api/knowledge/documents`, {
          headers: { Authorization: `Bearer ${token}` }
        });
        const data = await readApiResponse(response);
        if (token !== getToken()) return;
        if (response.status === 401) openLoginModal();
        if (!response.ok) throw new Error(data.detail || "无法加载知识库文件");
        renderKnowledgeDocuments(data.data);
      } catch (error) {
        if (token !== getToken()) return;
        const state = document.createElement('div');
        state.className = 'knowledge-empty';
        state.setAttribute('role', 'status');
        const message = document.createElement('p');
        message.textContent = error.message || '暂时无法读取知识库文件。';
        const retry = document.createElement('button');
        retry.className = 'subtle-button'; retry.type = 'button'; retry.textContent = '重新读取';
        retry.addEventListener('click', async () => {
          retry.disabled = true; retry.textContent = '正在读取…';
          await loadKnowledgeDocuments();
        });
        state.append(message, retry); knowledgeList.replaceChildren(state);
        knowledgeCount.textContent = "读取失败";
      }
    }

    

    

    

    

    

    

    

    

    async function uploadKnowledgeFile(file) {
      const token = getToken();
      if (!token) {
        showToast("请先登录，再上传知识库资料");
        openLoginModal();
        throw new Error("请先登录，再上传知识库资料");
      }

      const allowedExtensions = [
        ".txt",
        ".png",
        ".jpg",
        ".jpeg",
        ".pdf",
        ".docx",
        ".wav",
        ".mp3",
        ".m4a",
        ".flac",
        ".ogg"
      ];
      const isSupported = allowedExtensions.some((extension) =>
        file.name.toLowerCase().endsWith(extension)
      );

      if (!isSupported) {
          showToast("仅支持 TXT、图片、PDF、DOCX、WAV、MP3、M4A、FLAC、OGG 文件");
        throw new Error("文件类型不受支持");
      }

      const isAudio = [".wav", ".mp3", ".m4a", ".flac", ".ogg"]
        .some((extension) => file.name.toLowerCase().endsWith(extension));
      const maxSize = isAudio ? 100 * 1024 * 1024 : uploadMaxBytes;
      if (file.size > maxSize) {
        showToast(isAudio ? "音频文件不能超过 100MB" : `文件不能超过 ${Math.floor(uploadMaxBytes/1024/1024)}MB`);
        throw new Error(isAudio ? "音频文件不能超过 100MB" : `文件不能超过 ${Math.floor(uploadMaxBytes/1024/1024)}MB`);
      }

      const formData = new FormData();
      formData.append("file", file);
      setKnowledgeUploadState(true);
      let uploadedDocumentId = null;

      try {
        const response = await fetch(`${API_BASE_URL}/api/knowledge/upload`, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
          body: formData
        });
        const data = await readApiResponse(response);
        if (!response.ok) {
          throw new Error(data.detail || "知识库上传失败");
        }

        if (data.status === "duplicate") {
          await loadKnowledgeDocuments();
          showToast(`${data.filename} 内容已存在，无需重复上传`);
          return;
        }

        renderKnowledgeTask(
          {
            status: data.status || "queued",
            stage: "queued",
            progress: 0
          },
          data.filename
        );
        uploadedDocumentId = data.document_id || null;
        if (uploadedDocumentId) knowledgeDocumentStates.set(uploadedDocumentId, "processing");
        showToast(`${data.filename} 已加入后台处理队列`);
        const task = await pollKnowledgeTask(data.task_id, data.filename);
        if (uploadedDocumentId) knowledgeDocumentStates.set(uploadedDocumentId, task.status === "failed" ? "failed" : "completed");
        await loadKnowledgeDocuments();
        showToast(`${data.filename} 处理完成`);
      } catch (error) {
        if (uploadedDocumentId) knowledgeDocumentStates.set(uploadedDocumentId, "failed");
        showToast(error.message || "无法上传知识库文件");
        throw error;
      } finally {
        setKnowledgeUploadState(false);
        knowledgeFileInput.value = "";
      }
    }

    async function uploadKnowledgeFiles(files) {
      const selectedFiles = Array.from(files || []).filter(Boolean);
      if (!selectedFiles.length) return;
      uploadQueue.innerHTML = "";

      for (const file of selectedFiles) {
        const queueItem = document.createElement("div");
        queueItem.className = "upload-queue-item";
        const name = document.createElement("span");
        name.textContent = file.name;
        const status = document.createElement("span");
        status.textContent = "等待";
        queueItem.append(name, status);
        uploadQueue.append(queueItem);

        try {
          status.textContent = "上传中";
          await uploadKnowledgeFile(file);
          status.textContent = "完成";
        } catch (error) {
          queueItem.classList.add("is-error");
          status.textContent = "失败";
          showToast(error.message || `${file.name} 上传失败`);
        }
      }
      window.setTimeout(() => { uploadQueue.innerHTML = ""; }, 2600);
    }

    const pdfToWordStageLabels = {
      queued: "等待任务开始",
      validating: "正在检查文件",
      converting: "正在转换电子 PDF",
      layout_recognition: "正在识别版面、文字与表格",
      writing_docx: "正在写入 Word",
      completed: "转换完成，可在 24 小时内下载",
      failed: "转换失败"
    };
    let currentPdfToWordTaskId = null;

    function setPdfToWordState(isUploading) {
      pdfToWordButton.disabled = isUploading;
      pdfToWordButton.classList.toggle("is-uploading", isUploading);
    }

    function renderPdfToWordTask(task) {
      const progress = Math.max(0, Math.min(100, Number(task.progress) || 0));
      const isFailed = task.status === "failed";
      const completed = task.status === "completed" && task.download_available;
      pdfToWordPanel.hidden = false;
      pdfToWordPanel.classList.toggle("is-failed", isFailed);
      pdfToWordIcon.textContent = isFailed ? "!" : completed ? "✓" : "W";
      pdfToWordTitle.textContent = task.filename || "高保真转 Word";
      pdfToWordStage.textContent = pdfToWordStageLabels[task.stage] || "正在转换";
      pdfToWordPercent.textContent = `${progress}%`;
      pdfToWordProgress.style.width = `${progress}%`;
      pdfToWordProgressbar?.setAttribute("aria-valuenow", String(progress));
      const quality = task.quality_level === "partial_fidelity" ? "局部保真" : task.quality_level === "high_fidelity" ? "高保真" : "";
      const duration = Number.isFinite(Number(task.duration_ms)) ? `${(Number(task.duration_ms) / 1000).toFixed(1)} 秒` : "";
      const details = [quality, task.used_device, duration, task.quality_notes].filter(Boolean).join(" · ");
      pdfToWordMessage.textContent = isFailed
        ? (task.error_message || "高保真转 Word 失败")
        : (completed ? `${details || "本地转换完成"}。结果文件将在 24 小时后自动清理。` : "全程在本机处理，不会上传到第三方。") ;
      pdfToWordDownload.hidden = !completed;
    }

    async function pollPdfToWordTask(taskId) {
      const token = getToken();
      for (let attempt = 0; attempt < 180; attempt += 1) {
        const response = await fetch(`${API_BASE_URL}/api/knowledge/pdf-to-word/tasks/${taskId}`, {
          headers: { Authorization: `Bearer ${token}` }
        });
        const task = await readApiResponse(response);
        if (!response.ok) throw new Error(task.detail || "无法读取转换任务状态");
        renderPdfToWordTask(task);
        if (task.status === "completed" || task.status === "failed") return task;
        await new Promise((resolve) => window.setTimeout(resolve, 1500));
      }
      throw new Error("转换时间过长，请稍后刷新页面查看结果");
    }

    async function createPdfToWordTask(file) {
      if (!getToken()) {
        showToast("请先登录，再使用高保真转 Word");
        openLoginModal();
        return;
      }
      if (!file?.name || !/[.](pdf|jpe?g|png)$/i.test(file.name)) {
        showToast("仅支持 PDF、JPG、JPEG、PNG 文件转为 Word");
        return;
      }
      if (file.size === 0) {
        showToast("文件不能为空");
        return;
      }
      if (file.size > 50 * 1024 * 1024) {
        showToast(`文件不能超过 ${Math.floor(uploadMaxBytes/1024/1024)}MB`);
        return;
      }

      const formData = new FormData();
      formData.append("file", file);
      setPdfToWordState(true);
      try {
        const response = await fetch(`${API_BASE_URL}/api/knowledge/pdf-to-word`, {
          method: "POST",
          headers: { Authorization: `Bearer ${getToken()}` },
          body: formData
        });
        const task = await readApiResponse(response);
        if (!response.ok) throw new Error(task.detail || "无法创建转换任务");
        currentPdfToWordTaskId = task.task_id;
        renderPdfToWordTask(task);
        showToast("文件已加入高保真转换队列");
        const finalTask = await pollPdfToWordTask(task.task_id);
        if (finalTask.status === "completed") showToast("文件已转换为 Word");
        else throw new Error(finalTask.error_message || "高保真转 Word 失败");
      } catch (error) {
        showToast(error.message || "高保真转 Word 失败");
      } finally {
        setPdfToWordState(false);
        pdfToWordFileInput.value = "";
      }
    }

    async function downloadPdfToWordResult() {
      if (!currentPdfToWordTaskId) return;
      const response = await fetch(
        `${API_BASE_URL}/api/knowledge/pdf-to-word/tasks/${currentPdfToWordTaskId}/download`,
        { headers: { Authorization: `Bearer ${getToken()}` } }
      );
      if (!response.ok) {
        const error = await readApiResponse(response);
        showToast(error.detail || "下载 Word 失败");
        return;
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      const disposition = response.headers.get("content-disposition") || "";
      const filename = /filename=\"?([^\";]+)\"?/i.exec(disposition)?.[1] || "converted.docx";
      link.href = url;
      link.download = decodeURIComponent(filename);
      link.click();
      URL.revokeObjectURL(url);
      showToast("Word 文件开始下载");
    }

    function openImageModal() {
      if (!getToken()) {
        showToast("请先登录，再使用图片创作");
        openLoginModal();
        return;
      }

      imageModal.hidden = false;
      imagePrompt.focus();
    }

    function closeImageModal() {
      imageModal.hidden = true;
    }

    async function generateImage(prompt, imageFiles = []) {
      const token = getToken();
      const endpoint = imageFiles.length ? "/api/images/edit" : "/api/images/generate";
      const options = {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` }
      };

      if (imageFiles.length) {
        const formData = new FormData();
        formData.append("prompt", prompt);
        imageFiles.forEach((imageFile) => formData.append("images", imageFile));
        options.body = formData;
      } else {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify({ prompt });
      }

      const response = await fetch(`${API_BASE_URL}${endpoint}`, options);
      const data = await readApiResponse(response);

      if (!response.ok) {
        throw new Error(data.detail || "图片生成失败");
      }

      return data.data;
    }

    function createMessage(content, role, messageId = null) {
      const message = document.createElement("article");
      message.className = `message ${role}`;
      if (messageId !== null) {
        message.dataset.messageId = String(messageId);
      }
      const avatar = document.createElement("div");
      avatar.className = "message-avatar";
      avatar.textContent = role === "user" ? "我" : "智";
      const bubble = document.createElement("div");
      bubble.className = "bubble";
      if (role === "assistant") {
        renderAssistantMarkdown(bubble, content);
      } else {
        bubble.textContent = content;
      }

      const contentWrap = document.createElement("div");
      contentWrap.className = "message-content";
      contentWrap.append(bubble);

      const actions = document.createElement("div");
      actions.className = "message-actions";
      const copyButton = document.createElement("button");
      copyButton.type = "button";
      copyButton.className = "message-action";
      copyButton.title = "复制消息";
      copyButton.setAttribute("aria-label", "复制消息");
      copyButton.textContent = "复制";
      copyButton.addEventListener("click", () => {
        void copyText(bubble.innerText || content, copyButton);
      });
      actions.append(copyButton);

      if (role === "assistant") {
        const retryButton = document.createElement("button");
        retryButton.type = "button";
        retryButton.className = "message-action";
        retryButton.title = "重新回答";
        retryButton.setAttribute("aria-label", "重新回答");
        retryButton.textContent = "重试";
        retryButton.addEventListener("click", () => {
          void regenerateLastResponse(message);
        });
        actions.append(retryButton);
      }

      contentWrap.append(actions);
      message.append(avatar, contentWrap);
      messages.append(message);
      messages.scrollTo({ top: messages.scrollHeight, behavior: "smooth" });
      return message;
    }

    function addDocExportButton(message) {
      if (!message?.dataset?.markdown) return;
      const actions = message.querySelector(".message-actions");
      if (!actions || actions.querySelector(".doc-export")) return;
      const exportButton = document.createElement("button");
      exportButton.type = "button";
      exportButton.className = "message-action doc-export";
      exportButton.title = "导出为 Word 文档";
      exportButton.setAttribute("aria-label", "导出为 Word 文档");
      exportButton.textContent = "导出Word";
      exportButton.addEventListener("click", async () => {
        const markdown = message.dataset.markdown || "";
        if (!markdown.trim()) {
          showToast("没有可导出的文档内容");
          return;
        }
        const headingMatch = markdown.match(/^#\s+(.+)$/m);
        const filename = (headingMatch?.[1] || "智识库文档").trim().slice(0, 40);
        exportButton.disabled = true;
        const originalText = exportButton.textContent;
        exportButton.textContent = "生成中…";
        try {
          const response = await fetch(`${API_BASE_URL}/api/chat/export-word`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${getToken()}`
            },
            body: JSON.stringify({ markdown, filename })
          });
          if (!response.ok) {
            const data = await readApiResponse(response);
            throw new Error(data.detail || "生成 Word 文档失败");
          }
          const blob = await response.blob();
          const url = URL.createObjectURL(blob);
          const link = document.createElement("a");
          link.href = url;
          link.download = `${filename.replace(/[\\/:*?"<>|]/g, "_")}.docx`;
          link.click();
          URL.revokeObjectURL(url);
          showToast("Word 文档已开始下载");
        } catch (error) {
          showToast(error.message || "生成 Word 文档失败");
        } finally {
          exportButton.disabled = false;
          exportButton.textContent = originalText;
        }
      });
      actions.append(exportButton);
    }

    async function copyText(text, button = null) {
      try {
        await navigator.clipboard.writeText(text || "");
        if (button) {
          const original = button.textContent;
          button.textContent = "已复制";
          window.setTimeout(() => { button.textContent = original; }, 1400);
        }
        showToast("已复制到剪贴板");
      } catch {
        showToast("复制失败，请检查浏览器权限");
      }
    }

    function renderAssistantMarkdown(bubble, markdown) {
      if (!window.marked || !window.DOMPurify) {
        bubble.textContent = markdown;
        return;
      }

      const unsafeHtml = window.marked.parse(markdown, {
        breaks: true,
        gfm: true
      });
      bubble.innerHTML = window.DOMPurify.sanitize(unsafeHtml);

      bubble.querySelectorAll("table").forEach((table) => {
        const wrapper = document.createElement("div");
        wrapper.className = "markdown-table-wrap";
        table.replaceWith(wrapper);
        wrapper.append(table);
      });

      bubble.querySelectorAll("pre").forEach((pre) => {
        const code = pre.querySelector("code");
        if (!code) return;

        const copyButton = document.createElement("button");
        copyButton.type = "button";
        copyButton.className = "code-copy";
        copyButton.title = "复制代码";
        copyButton.textContent = "复制";
        copyButton.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(code.textContent || "");
            copyButton.textContent = "已复制";
          } catch (error) {
            copyButton.textContent = "复制失败";
          }
          window.setTimeout(() => {
            copyButton.textContent = "复制";
          }, 1600);
        });
        pre.append(copyButton);
      });
    }

    function decodeKnowledgeSources(encodedSources) {
      if (!encodedSources) return [];

      try {
        const base64 = encodedSources.replace(/-/g, "+").replace(/_/g, "/");
        const binary = atob(base64);
        const bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
        return JSON.parse(new TextDecoder("utf-8").decode(bytes));
      } catch (error) {
        console.warn("无法读取知识库引用来源", error);
        return [];
      }
    }

    function appendKnowledgeSources(message, sources) {
      if (!sources.length) return;

      const bubble = message.querySelector(".bubble");
      const details = document.createElement("details");
      details.className = "knowledge-sources";

      const summary = document.createElement("summary");
      summary.textContent = `关联了 ${sources.length} 条资料与记忆`;
      const sourceButton = document.createElement("button");
      sourceButton.className = "citation-open"; sourceButton.type = "button"; sourceButton.textContent = "查看引用来源";
      sourceButton.addEventListener("click", () => window.dispatchEvent(new CustomEvent("workspace-sources", { detail: { sources } })));
      details.append(sourceButton);
      details.append(summary);

      const list = document.createElement("div");
      list.className = "knowledge-source-list";
      sources.forEach((source, index) => {
        const item = document.createElement("article");
        item.className = "knowledge-source";

        const sourceTitle = document.createElement("button");
        sourceTitle.type = "button";
        sourceTitle.className = "knowledge-source-title";
        sourceTitle.textContent = `${index + 1}. ${source.filename} · ${source.source_type === "memory" ? "记忆" : source.source_type === "web" ? "网页" : source.source_type === "page" ? "笔记" : "文件"}`;
        sourceTitle.addEventListener("click", () => window.dispatchEvent(new CustomEvent("workspace-source", { detail: { source } })));

        const excerpt = document.createElement("p");
        excerpt.className = "knowledge-source-excerpt";
        excerpt.textContent = source.excerpt;

        item.append(sourceTitle, excerpt);
        list.append(item);
      });

      details.append(list);
      bubble.append(details);
    }

    function formatResponseDuration(durationMs) {
      const seconds = durationMs / 1000;
      return seconds < 10 ? `${seconds.toFixed(1)} 秒` : `${Math.round(seconds)} 秒`;
    }

    function appendResponseMetrics(message, requestStartedAt, firstTokenAt, finishedAt) {
      const bubble = message.querySelector(".bubble");
      const metrics = document.createElement("footer");
      metrics.className = "response-metrics";

      const firstToken = document.createElement("span");
      firstToken.textContent = firstTokenAt === null
        ? "未收到有效回复"
        : `首字 ${formatResponseDuration(firstTokenAt - requestStartedAt)}`;

      const total = document.createElement("span");
      total.textContent = `总耗时 ${formatResponseDuration(finishedAt - requestStartedAt)}`;

      metrics.append(firstToken, total);
      bubble.append(metrics);
    }

    function createThinkingMessage() {
      const message = document.createElement("article");
      message.className = "message assistant thinking";

      const avatar = document.createElement("div");
      avatar.className = "message-avatar";
      avatar.textContent = "智";

      const bubble = document.createElement("div");
      bubble.className = "bubble";
      bubble.setAttribute("aria-label", "智识库正在思考");

      const status = document.createElement("span");
      status.className = "thinking-status";
      status.textContent = "正在等待模型回复 · 0 秒";

      const dots = document.createElement("span");
      dots.className = "thinking-dots";
      for (let index = 0; index < 3; index += 1) {
        dots.append(document.createElement("span"));
      }

      bubble.append(status, dots);
      const contentWrap = document.createElement("div");
      contentWrap.className = "message-content";
      contentWrap.append(bubble);
      message.append(avatar, contentWrap);
      messages.append(message);
      messages.scrollTo({ top: messages.scrollHeight, behavior: "smooth" });
      return message;
    }

    function appendMessageState(message, text) {
      const state = document.createElement("div");
      state.className = "message-state";
      state.textContent = text;
      message.querySelector(".bubble")?.append(state);
    }

    async function streamChatResponse(endpoint, body, userMessage = null, previousAssistant = null) {
      const ticket=conversationLoadSerial;
      const knownMessageId=Math.max(0,...[...messages.querySelectorAll('[data-message-id]')].map(el=>Number(el.dataset.messageId)||0));
      body.knowledge_mode=document.querySelector('#knowledge-mode').value;
      body.scope = window.workspaceScope?.() || { type: "all" };
      const token = getToken();
      if (!token) {
        showToast("请先登录，再开始对话");
        openLoginModal();
        return;
      }

      isSending = true;
      composer.classList.add("is-streaming");
      sendButton.disabled = true;
      stopGenerationButton.disabled = false;
      sendButton.classList.add("is-loading");
      activeAbortController = new AbortController();
      const thinkingMessage = createThinkingMessage();
      let assistantMessage = null;
      let markdownContent = "";
      let firstTokenAt = null;
      let previousRemoved = false;
      const requestStartedAt = performance.now();
      const thinkingStatus = thinkingMessage.querySelector(".thinking-status");
      let requestTimedOut = false;
      const thinkingTimer = window.setInterval(() => {
        const seconds = Math.floor((performance.now() - requestStartedAt) / 1000);
        if (thinkingStatus) {
          thinkingStatus.textContent = seconds >= 8
            ? `模型正在生成回复 · ${seconds} 秒`
            : `正在等待模型回复 · ${seconds} 秒`;
        }
      }, 1000);
      const requestTimeout = window.setTimeout(() => {
        if (activeAbortController) {
          requestTimedOut = true;
          activeAbortController.abort();
        }
      }, body.doc_mode ? 240000 : 90000);

      try {
        const response = await fetch(`${API_BASE_URL}${endpoint}`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`
          },
          body: JSON.stringify(body),
          signal: activeAbortController.signal
        });

        if (response.status === 401) {
          localStorage.removeItem("access_token");
          await restoreLogin();
          openLoginModal();
          throw new Error("登录已过期，请重新登录");
        }
        if (!response.ok) {
          const data = await readApiResponse(response);
          throw new Error(data.detail || "暂时没有得到回答");
        }
        if (!response.body) throw new Error("浏览器不支持流式响应");

        const knowledgeSources = decodeKnowledgeSources(
          response.headers.get("X-Knowledge-Sources")
        );
        const reader = response.body.getReader();
        const decoder = new TextDecoder("utf-8");

        while (true) {
          const { done, value } = await reader.read();
          if(ticket!==conversationLoadSerial || token!==getToken())throw new DOMException('会话已切换','AbortError');
          if (done) break;
          if (firstTokenAt === null && value && value.byteLength > 0) {
            firstTokenAt = performance.now();
            thinkingMessage.remove();
            assistantMessage = createMessage("", "assistant");
            if (previousAssistant && !previousRemoved) {
              previousAssistant.remove();
              previousRemoved = true;
            }
          }
          if (!assistantMessage) continue;
          const assistantBubble = assistantMessage.querySelector(".bubble");
          markdownContent += decoder.decode(value, { stream: true });
          assistantBubble.textContent = markdownContent;
          if(messages.scrollHeight-messages.scrollTop-messages.clientHeight<180)messages.scrollTop=messages.scrollHeight;
        }

        markdownContent += decoder.decode();
        if (!assistantMessage || !markdownContent.trim()) {
          throw new Error("模型暂未返回内容，请稍后重试");
        }
        const assistantBubble = assistantMessage.querySelector(".bubble");
        renderAssistantMarkdown(assistantBubble, markdownContent);
        assistantMessage.dataset.markdown = markdownContent;
        if (body.doc_mode) {
          assistantMessage.classList.add("is-doc");
          addDocExportButton(assistantMessage);
        }
        appendKnowledgeSources(assistantMessage, knowledgeSources);
        const memoryNotices = {indexing:'记忆索引更新中，本轮使用近期完整记录',unavailable:'记忆检索暂不可用，本轮使用近期记录',partial:'部分长记忆超过本轮预算，未完整载入',empty:'暂无增强记忆，可在对话中说“记住……”来保存',no_match:'未找到更相关的历史记忆，本轮使用近期记录'};
        const memoryNotice = memoryNotices[response.headers.get('X-Memory-Status')];
        if (body.memory_enhanced && memoryNotice) appendMessageState(assistantMessage, memoryNotice);
        appendResponseMetrics(assistantMessage, requestStartedAt, firstTokenAt, performance.now());
        await syncStreamMessageIds(userMessage, assistantMessage);
      } catch (error) {
        if(ticket!==conversationLoadSerial || token!==getToken())return;
        const wasAborted = error.name === "AbortError";
        thinkingMessage.remove();
        if (assistantMessage && markdownContent.trim()) {
          const assistantBubble = assistantMessage.querySelector(".bubble");
          renderAssistantMarkdown(assistantBubble, markdownContent);
          appendResponseMetrics(assistantMessage, requestStartedAt, firstTokenAt, performance.now());
          if (wasAborted) {
            assistantMessage.classList.add("is-stopped");
            appendMessageState(assistantMessage, "已停止生成");
          }
        } else if (assistantMessage) {
          assistantMessage.remove();
        }

        if (wasAborted) {
          showToast(requestTimedOut ? "模型响应超时，请稍后重试" : "已停止生成");
        } else if (error.message) {
          const failedMessage = assistantMessage || createMessage("", "assistant");
          const errorRow = document.createElement("div");
          errorRow.className = "message-error";
          const errorText = document.createElement("span");
          errorText.textContent = error.message;
          const retryButton = document.createElement("button");
          retryButton.type = "button";
          retryButton.textContent = "重试";
          retryButton.setAttribute("aria-label", "重试本次回答");
          retryButton.addEventListener("click", async () => {
            if(isSending)return;
            try{
              const response=await fetch(`${API_BASE_URL}/api/conversations/${body.conversation_id}/messages`,{headers:{Authorization:`Bearer ${getToken()}`}});
              const saved=await readApiResponse(response);if(!response.ok)throw new Error(saved.detail||'无法检查会话状态');
              if(ticket!==conversationLoadSerial||token!==getToken())return;
              const last=saved.data.at(-1),user=saved.data.filter(m=>m.role==='user').at(-1);
              errorRow.remove();
              if(endpoint.endsWith('/regenerate')){await regenerateLastResponse(failedMessage);return;}
              if(user?.content===body.message&&user.id>knownMessageId){
                if(last?.role==='assistant'){await loadConversation(body.conversation_id,title.textContent);return;}
                await regenerateLastResponse(failedMessage);
              }else await streamChatResponse('/api/chat/stream',body,userMessage,failedMessage);
            }catch(error){showToast(error.message);}
          });
          errorRow.append(errorText, retryButton);
          failedMessage.querySelector(".message-content")?.append(errorRow);
          showToast(error.message);
        } else {
          showToast("无法连接后端，请稍后重试");
        }
      } finally {
        window.clearInterval(thinkingTimer);
        window.clearTimeout(requestTimeout);
        thinkingMessage.remove();
        activeAbortController = null;
        isSending = false;
        composer.classList.remove("is-streaming");
        sendButton.disabled = false;
        stopGenerationButton.disabled = false;
        sendButton.classList.remove("is-loading");
      }
    }

    async function submitMessage(text) {
      const content = text.trim();
      const wasNew=currentConversationId===null;
      if (!content || isSending || creatingConversation) return;
      if(voiceInputActive)return showToast('请结束录音并等待识别，再发送文字。');
      if (!getToken()) {
        showToast("请先登录，再开始对话");
        openLoginModal();
        return;
      }

      

      if (currentConversationId === null) {
        creatingConversation=true;
        try {
          await createConversation(content.slice(0, 18) || "新对话");
        } catch (error) {
          showToast(error.message || "创建会话失败");
          return;
        } finally {
          creatingConversation=false;
        }
      }

      welcome.hidden = true;
      const userMessage = createMessage(content, "user");
      input.value = "";
      window.dispatchEvent(new CustomEvent('zhi-chat-sent',{detail:{wasNew}}));
      input.style.height = "auto";
      
      await streamChatResponse(
        "/api/chat/stream",
        {
          conversation_id: currentConversationId,
          message: content,
          mode: chatMode,
          use_web: useWebSearch,
          use_graph: useGraphRag,
          memory_enhanced: memoryEnhanced,
          doc_mode: docMode
        },
        userMessage
      );
    }

    async function regenerateLastResponse(previousAssistant = null) {
      if (isSending || currentConversationId === null) return;
      welcome.hidden = true;
      await streamChatResponse(
        "/api/chat/regenerate",
        {
          conversation_id: currentConversationId,
          mode: chatMode,
          use_web: useWebSearch,
          use_graph: useGraphRag,
          memory_enhanced: memoryEnhanced,
          doc_mode: docMode
        },
        null,
        previousAssistant
      );
    }

    document.querySelector("#composer").addEventListener("submit", (event) => {
      event.preventDefault();
      void submitMessage(input.value);
    });

    stopGenerationButton.addEventListener("click", () => {
      activeAbortController?.abort();
    });

    
    
    workspaceTabs.forEach((button) => button.addEventListener("click", () => {
      const tab = button.dataset.workspaceTab;
      setWorkspaceTab(tab);
    }));
    
    
    
    
    
    
    
    

    copyConversationButton.addEventListener("click", () => {
      const lines = [...messages.querySelectorAll(".message")].map((message) => {
        const role = message.classList.contains("user") ? "我" : "智识库";
        const bubble = message.querySelector(".bubble");
        return `${role}：\n${bubble?.innerText?.trim() || ""}`;
      });
      if (!lines.length) {
        showToast("当前没有可复制的对话");
        return;
      }
      void copyText(lines.join("\n\n"));
    });

    exportConversationButton.addEventListener("click", () => {
      const lines = [...messages.querySelectorAll(".message")].map((message) => {
        const role = message.classList.contains("user") ? "用户" : "智识库";
        const bubble = message.querySelector(".bubble");
        return `## ${role}\n\n${bubble?.innerText?.trim() || ""}`;
      });
      if (!lines.length) {
        showToast("当前没有可导出的对话");
        return;
      }
      const markdown = `# ${title.textContent || "智识库对话"}\n\n导出时间：${new Date().toLocaleString("zh-CN")}\n\n${lines.join("\n\n")}`;
      const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${(title.textContent || "智识库对话").replace(/[\\/:*?"<>|]/g, "_")}.md`;
      link.click();
      URL.revokeObjectURL(url);
      showToast("对话已导出");
    });

    function closeMobilePanels() {
      document.body.classList.remove("sidebar-open");
      setWorkspaceOpen(false);
    }

    mobileSidebarButton.addEventListener("click", () => {
      document.body.classList.toggle("sidebar-open");
      setWorkspaceOpen(false);
    });
    mobileToolsButton.addEventListener("click", () => {
      setWorkspaceOpen(!document.body.classList.contains("tools-open"));
    });
    workspaceCloseButton.addEventListener("click", () => setWorkspaceOpen(false));
    document.addEventListener("click", (event) => {
      if (document.body.classList.contains("tools-open")
        && !event.target.closest(".tools, #mobile-tools-button, #sidebar-tools, .citation-open")) setWorkspaceOpen(false);
      if (window.innerWidth <= 700 && document.body.classList.contains("sidebar-open")
        && !event.target.closest(".sidebar, #mobile-sidebar-button")) closeMobilePanels();
    });

    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        void submitMessage(input.value);
      }
    });

    input.addEventListener("input", () => {
      input.style.height = "auto";
      input.style.height = `${Math.min(input.scrollHeight, 140)}px`;
    });

    document.querySelectorAll(".welcome-prompt").forEach((button) => {
      button.addEventListener("click", () => {
        input.value = button.dataset.prompt || "";
        input.dispatchEvent(new Event("input"));
        input.focus();
      });
    });

    document.querySelector("#new-chat").addEventListener("click", async () => {
      if (!getToken()) {
        openLoginModal();
        return;
      }

      resetConversationView();
      try {
        await createConversation("新对话");
        input.focus();
      } catch (error) {
        showToast(error.message || "创建会话失败");
      }
    });

    historyList.addEventListener("click", async (event) => {
      const item = event.target.closest(".history-item");
      if (!item) return;

      try {
        await loadConversation(
          Number(item.dataset.conversationId),
          item.textContent
        );
      } catch (error) {
        showToast(error.message || "无法加载对话消息");
      }
    });

    function closeConversationMenu() {
      conversationMenu.hidden = true;
      menuConversation = null;
    }

    function closeMessageMenu() {
      messageMenu.hidden = true;
      menuMessage = null;
    }

    function closeKnowledgeDocumentMenu() {
      knowledgeDocumentMenu.hidden = true;
      menuKnowledgeDocument = null;
    }

    historyList.addEventListener("contextmenu", (event) => {
      const item = event.target.closest(".history-item");
      if (!item) return;

      event.preventDefault();
      closeMessageMenu();
      closeKnowledgeDocumentMenu();
      menuConversation = {
        id: Number(item.dataset.conversationId),
        title: item.textContent
      };
      conversationMenu.hidden = false;
      conversationMenu.style.left = `${Math.min(event.clientX, window.innerWidth - 184)}px`;
      conversationMenu.style.top = `${Math.min(event.clientY, window.innerHeight - 52)}px`;
    });

    messages.addEventListener("contextmenu", (event) => {
      const messageElement = event.target.closest(".message[data-message-id]");
      if (!messageElement) return;

      event.preventDefault();
      closeConversationMenu();
      closeKnowledgeDocumentMenu();
      menuMessage = {
        id: Number(messageElement.dataset.messageId),
        element: messageElement
      };
      messageMenu.hidden = false;
      messageMenu.style.left = `${Math.min(event.clientX, window.innerWidth - 184)}px`;
      messageMenu.style.top = `${Math.min(event.clientY, window.innerHeight - 52)}px`;
    });

    knowledgeList.addEventListener("contextmenu", (event) => {
      const item = event.target.closest(".knowledge-document[data-document-id]");
      if (!item) return;

      event.preventDefault();
      closeConversationMenu();
      closeMessageMenu();
      menuKnowledgeDocument = {
        id: Number(item.dataset.documentId),
        filename: item.title
      };
      knowledgeDocumentMenu.hidden = false;
      knowledgeDocumentMenu.style.left = `${Math.min(event.clientX, window.innerWidth - 184)}px`;
      knowledgeDocumentMenu.style.top = `${Math.min(event.clientY, window.innerHeight - 52)}px`;
    });

    knowledgeList.addEventListener("dblclick", (event) => {
      if (event.target.closest('.document-operations')) return;
      const item = event.target.closest(".knowledge-document[data-document-id]");
      if (!item) return;

      void previewKnowledgeDocument(
        Number(item.dataset.documentId),
        item.title
      );
    });

    knowledgeList.addEventListener("keydown", (event) => {
      if (event.target.closest('.document-operations')) return;
      if (event.key !== "Enter" && event.key !== " ") return;

      const item = event.target.closest(".knowledge-document[data-document-id]");
      if (!item) return;

      event.preventDefault();
      void previewKnowledgeDocument(
        Number(item.dataset.documentId),
        item.title
      );
    });

    deleteConversationAction.addEventListener("click", async () => {
      if (!menuConversation) return;

      const target = menuConversation;
      closeConversationMenu();
      if (!window.confirm(`确定删除“${target.title}”及其全部消息吗？`)) return;

      deleteConversationAction.disabled = true;
      try {
        await deleteConversation(target.id);
        showToast("会话已删除");
      } catch (error) {
        showToast(error.message || "删除会话失败");
      } finally {
        deleteConversationAction.disabled = false;
      }
    });

    deleteMessageAction.addEventListener("click", async () => {
      if (!menuMessage) return;

      const target = menuMessage;
      closeMessageMenu();
      if (!window.confirm("确定删除这条消息吗？")) return;

      deleteMessageAction.disabled = true;
      try {
        await deleteMessage(target.id);
        target.element.remove();
        showToast("消息已删除");
      } catch (error) {
        showToast(error.message || "删除消息失败");
      } finally {
        deleteMessageAction.disabled = false;
      }
    });

    deleteKnowledgeDocumentAction.addEventListener("click", async () => {
      if (!menuKnowledgeDocument) return;

      const target = menuKnowledgeDocument;
      closeKnowledgeDocumentMenu();
      if (!window.confirm(`确定删除“${target.filename}”及其全部知识库内容吗？`)) return;

      deleteKnowledgeDocumentAction.disabled = true;
      try {
        await deleteKnowledgeDocument(target.id);
        showToast("知识库文件已删除");
      } catch (error) {
        showToast(error.message || "删除知识库文件失败");
      } finally {
        deleteKnowledgeDocumentAction.disabled = false;
      }
    });

    document.addEventListener("click", (event) => {
      if (!conversationMenu.contains(event.target)) closeConversationMenu();
      if (!messageMenu.contains(event.target)) closeMessageMenu();
      if (!knowledgeDocumentMenu.contains(event.target)) closeKnowledgeDocumentMenu();
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        closeMobilePanels();
        closeConversationMenu();
        closeMessageMenu();
        closeKnowledgeDocumentMenu();
        closeImageModal();
        
      }
    });

    knowledgeUploadButton.addEventListener("click", () => {
      if (!getToken()) {
        showToast("请先登录，再上传知识库资料");
        openLoginModal();
        return;
      }

      knowledgeFileInput.click();
    });

    pdfToWordButton.addEventListener("click", () => {
      if (!getToken()) {
        showToast("请先登录，再使用高保真转 Word");
        openLoginModal();
        return;
      }
      pdfToWordFileInput.click();
    });

    pdfToWordFileInput.addEventListener("change", () => {
      void createPdfToWordTask(pdfToWordFileInput.files?.[0]);
    });

    pdfToWordDownload.addEventListener("click", () => {
      void downloadPdfToWordResult();
    });

    knowledgeFileInput.addEventListener("change", () => {
      void uploadKnowledgeFiles(knowledgeFileInput.files);
    });

    function refreshKnowledgeFilters() {
      renderKnowledgeDocuments(knowledgeDocuments, Boolean(getToken()));
    }

    knowledgeSearchInput.addEventListener("input", () => {
      knowledgeSearchTerm = knowledgeSearchInput.value.trim().toLowerCase();
      refreshKnowledgeFilters();
    });
    knowledgeTypeFilter.addEventListener("change", () => {
      knowledgeType = knowledgeTypeFilter.value;
      refreshKnowledgeFilters();
    });
    knowledgeStatusFilter.addEventListener("change", () => {
      knowledgeStatus = knowledgeStatusFilter.value;
      refreshKnowledgeFilters();
    });

    function handleKnowledgeDrop(event) {
      event.preventDefault();
      knowledgeDropzone.classList.remove("is-dragging");
      if (event.dataTransfer?.files?.length) {
        void uploadKnowledgeFiles(event.dataTransfer.files);
      }
    }
    knowledgeDropzone.addEventListener("dragover", (event) => {
      event.preventDefault();
      knowledgeDropzone.classList.add("is-dragging");
    });
    knowledgeDropzone.addEventListener("dragleave", () => {
      knowledgeDropzone.classList.remove("is-dragging");
    });
    knowledgeDropzone.addEventListener("drop", handleKnowledgeDrop);
    knowledgeDropzone.addEventListener("click", () => knowledgeUploadButton.click());
    knowledgeDropzone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        knowledgeUploadButton.click();
      }
    });

    imageCreationButton.addEventListener("click", openImageModal);
    imageCloseButton.addEventListener("click", closeImageModal);
    imageModal.addEventListener("click", (event) => {
      if (event.target === imageModal) closeImageModal();
    });
    imageReferenceInput.addEventListener("change", () => {
      const files = Array.from(imageReferenceInput.files);
      if (files.length > 3) {
        imageReferenceInput.value = "";
        imageReferenceHint.textContent = "一次最多选择三张图片。";
        return;
      }

      imageReferenceHint.textContent = files.length
        ? `已选择 ${files.length} 张：${files.map((file) => file.name).join("、")}`
        : "不上传时按文字生成；上传 1-3 张后按描述编辑图片。";
    });
    imageForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const prompt = imagePrompt.value.trim();
      if (!prompt) return;
      const imageFiles = Array.from(imageReferenceInput.files);

      imageGenerateButton.disabled = true;
      imageStatus.textContent = imageFiles.length
        ? `正在使用 ${imageFiles.length} 张参考图编辑，通常需要几十秒...`
        : "正在生成图片，通常需要十几秒...";
      imageResult.hidden = true;
      try {
        const result = await generateImage(prompt, imageFiles);
        generatedImage.src = result.image_url;
        imageOriginalLink.href = result.image_url;
        imageResult.hidden = false;
        imageStatus.textContent = "图片生成完成";
      } catch (error) {
        imageStatus.textContent = error.message || "图片生成失败";
      } finally {
        imageGenerateButton.disabled = false;
      }
    });

    deepThinkingButton.addEventListener("click", () => {
      const nextMode = chatMode === "normal" ? "deep" : "normal";
      setChatMode(nextMode);
      showToast(nextMode === "deep" ? "已开启深度思考" : "已切换为普通回答");
    });

    webSearchButton.addEventListener("click", () => {
      setWebSearch(!useWebSearch);
      showToast(useWebSearch ? "已开启联网搜索" : "已关闭联网搜索");
    });

    graphRagButton.addEventListener("click", () => {
      setGraphRag(!useGraphRag);
      showToast(useGraphRag ? "已开启图谱增强" : "已关闭图谱增强");
    });

    memoryEnhancedButton.addEventListener('click', async () => {
      if (!getToken() || !window.currentWorkspaceUser) { showToast('请先登录，再开启记忆增强'); openLoginModal(); return; }
      if (memoryEnhanced) { setMemoryEnhanced(false, true); showToast('已关闭记忆增强，保存的记录仍保留'); return; }
      const ticket = ++memoryToggleVersion, token = getToken(), user = window.currentWorkspaceUser;
      memoryEnhancedButton.disabled = true;
      try {
        const response = await fetch(`${API_BASE_URL}/api/memory/enhancement`, {method:'POST',headers:{Authorization:`Bearer ${token}`}});
        const result = await readApiResponse(response);
        if (!response.ok) throw new Error(result.detail || '记忆增强开启失败');
        if (ticket !== memoryToggleVersion || token !== getToken() || user !== window.currentWorkspaceUser) return;
        setMemoryEnhanced(true, true);
        showToast(result.records ? '已开启，历史记忆正在后台建立索引' : '已开启，可说“记住……”保存关键记录');
      } catch (error) { if (ticket === memoryToggleVersion) showToast(error.message || '无法开启记忆增强'); }
      finally { if (ticket === memoryToggleVersion) memoryEnhancedButton.disabled = false; }
    });

    docModeButton.addEventListener("click", () => {
      setDocMode(!docMode);
      showToast(docMode ? "已开启文档模式" : "已关闭文档模式");
    });

    
    
    
    
    
    
    
    

    loginButton.addEventListener("click", openLoginModal);
    authToggle.addEventListener("click", () => {
      setAuthMode(authMode === "login" ? "register" : "login");
    });
    logoutButton.addEventListener("click", async () => {
      
      
      window.dispatchEvent(new Event("workspace-logout"));
      localStorage.removeItem("access_token");
      localStorage.removeItem("agent_task_id");
      
      
      
      
      
      
      
      setLoggedOutUser();
      resetConversationView();
      historyList.innerHTML = "";
      renderKnowledgeDocuments([], false);
      showToast("已退出登录");
    });
    loginForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      authError.textContent = "";
      const userid = Number(document.querySelector("#login-userid").value);
      const password = document.querySelector("#login-password").value;

      try {
        const endpoint = authMode === "register" ? "/api/user/register" : "/api/user/login";
        const response = await fetch(`${API_BASE_URL}${endpoint}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ userid, password })
        });
        const data = await readApiResponse(response);
        if (!response.ok) throw new Error(data.detail || (authMode === "register" ? "注册失败" : "登录失败"));
        if (authMode === "register") {
          const loginResponse = await fetch(`${API_BASE_URL}/api/user/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ userid, password })
          });
          const loginData = await readApiResponse(loginResponse);
          if (!loginResponse.ok) throw new Error(loginData.detail || "注册成功，但自动登录失败");
          data.access_token = loginData.access_token;
        }
        localStorage.setItem("access_token", data.access_token);
        authModal.hidden = true;
        loginForm.reset();
        await restoreLogin();
        showToast("登录成功，现在可以开始对话了");
      } catch (error) {
        authError.textContent = error.message || "无法连接后端";
      }
    });

    window.ZhiApp = {
      toast: showToast, openLogin: openLoginModal, token: getToken,
      loadDocuments: loadKnowledgeDocuments, previewFile: previewKnowledgeDocument,
      openTools: (tab = "tools") => { setWorkspaceTab(tab); setWorkspaceOpen(true); },
      closeTools: () => setWorkspaceOpen(false),
      refreshLogin: async () => {
        activeAbortController?.abort(); 
        resetConversationView(); historyList.innerHTML = ""; renderKnowledgeDocuments([], false);
        await restoreLogin();
      },
      get sending() { return isSending; },
      get apiBase() { return API_BASE_URL; },
    };
    void restoreLogin();
  
