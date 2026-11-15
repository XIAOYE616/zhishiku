(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const token = localStorage.getItem("access_token") || "";
  const TERMINAL = new Set(["completed", "failed", "stopped"]);

  let streamAbort = null;
  let streamTaskId = null;
  let previewBusy = false;
  let screenUrl = null;
  let activeTask = null;

  function authHeaders(extra) {
    return Object.assign({ Authorization: `Bearer ${token}` }, extra || {});
  }

  async function api(path, options = {}) {
    const response = await fetch(path, Object.assign({}, options, {
      headers: authHeaders(Object.assign({ "Content-Type": "application/json" }, options.headers || {})),
    }));
    if (response.status === 401) {
      showGate();
      throw new Error("登录已失效");
    }
    if (!response.ok) {
      let detail = `请求失败（${response.status}）`;
      try {
        const payload = await response.json();
        if (payload.detail) detail = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail);
      } catch (error) { /* keep the status text */ }
      throw new Error(detail);
    }
    return response;
  }

  function showGate() {
    $("gate").hidden = false;
    $("app").hidden = true;
  }

  function setChip(id, text, state) {
    const chip = $(id);
    chip.textContent = text;
    chip.classList.toggle("ok", state === "ok");
    chip.classList.toggle("bad", state === "bad");
  }

  function actionLabel(action) {
    if (!action) return "未知动作";
    switch (action.type) {
      case "tap": return `点击 (${action.x}, ${action.y})`;
      case "swipe": return `滑动 (${action.x1}, ${action.y1}) → (${action.x2}, ${action.y2})`;
      case "type": {
        const text = String(action.text || "");
        return `输入“${text.length > 24 ? text.slice(0, 24) + "…" : text}”`;
      }
      case "key": return `按键 ${action.key}`;
      case "wait": return `等待 ${action.ms} 毫秒`;
      case "done": return "宣告完成";
      case "fail": return "放弃";
      default: return action.type;
    }
  }

  function setState(text, kind) {
    const node = $("task-state");
    node.textContent = text;
    node.className = "task-state" + (kind ? ` ${kind}` : "");
  }

  function addStep(step) {
    const item = document.createElement("li");
    item.className = "step";
    const head = document.createElement("div");
    head.className = "step-head";
    head.innerHTML = `<span class="step-index">#${step.index}</span><span class="step-action"></span><span class="step-result"></span>`;
    head.querySelector(".step-action").textContent = actionLabel(step.action);
    const result = head.querySelector(".step-result");
    result.textContent = step.result === "ok" ? (step.changed ? "画面已变化" : "画面未变化") : String(step.result || "");
    result.classList.toggle("warn", step.result !== "ok" || step.changed === false);
    item.appendChild(head);
    if (step.thought) {
      const thought = document.createElement("div");
      thought.className = "step-thought";
      thought.textContent = step.thought;
      item.appendChild(thought);
    }
    $("steps").appendChild(item);
  }

  function renderTask(task) {
    activeTask = task;
    $("steps").replaceChildren();
    (task.steps || []).forEach(addStep);
    const result = $("result");
    if (task.status === "completed") {
      setState(`已完成，共 ${task.step_count} 步`, "running");
      result.hidden = false;
      result.className = "result";
      result.textContent = task.summary || "目标已完成。";
    } else if (task.status === "failed" || task.status === "stopped") {
      setState(task.status === "stopped" ? "已停止" : "任务失败", "failed");
      result.hidden = false;
      result.className = "result failed";
      result.textContent = task.error || task.summary || "任务未完成。";
    } else {
      setState(task.status === "running" ? `执行中，已进行 ${task.step_count} 步` : "排队中", "running");
      result.hidden = true;
    }
    const running = !TERMINAL.has(task.status);
    $("stop").disabled = !running;
    $("start").disabled = running;
  }

  function finishStream() {
    if (streamAbort) {
      streamAbort.abort();
      streamAbort = null;
    }
    streamTaskId = null;
  }

  async function streamTask(taskId) {
    if (streamTaskId === taskId) return;
    finishStream();
    streamTaskId = taskId;
    const abort = new AbortController();
    streamAbort = abort;
    try {
      const response = await fetch(`/api/phone/tasks/${taskId}/events`, {
        headers: authHeaders(),
        signal: abort.signal,
      });
      if (!response.ok || !response.body) throw new Error("无法订阅任务进度");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let index;
        while ((index = buffer.indexOf("\n\n")) >= 0) {
          const chunk = buffer.slice(0, index);
          buffer = buffer.slice(index + 2);
          const line = chunk.split("\n").find((row) => row.startsWith("data: "));
          if (!line) continue;
          let payload;
          try { payload = JSON.parse(line.slice(6)); } catch (error) { continue; }
          handleEvent(payload);
        }
      }
    } catch (error) {
      if (error.name !== "AbortError") {
        setState("进度连接中断，改为轮询", "failed");
        setTimeout(() => pollTask(taskId), 2000);
      }
    }
  }

  function handleEvent(payload) {
    if (payload.event === "snapshot") {
      renderTask(payload.data);
      if (TERMINAL.has(payload.data.status)) finishStream();
    } else if (payload.event === "step") {
      addStep(payload.data);
      setState(`执行中，已进行 ${payload.data.index} 步`, "running");
    } else if (payload.event === "status") {
      const status = payload.data.status;
      $("stop").disabled = TERMINAL.has(status);
      $("start").disabled = !TERMINAL.has(status);
      if (TERMINAL.has(status)) {
        if (status === "completed") {
          setState("已完成", "running");
          const result = $("result");
          result.hidden = false;
          result.className = "result";
          result.textContent = payload.data.summary || "目标已完成。";
        } else {
          setState(status === "stopped" ? "已停止" : "任务失败", "failed");
          const result = $("result");
          result.hidden = false;
          result.className = "result failed";
          result.textContent = payload.data.error || "任务未完成。";
        }
        finishStream();
        setTimeout(refreshStatus, 600);
      }
    }
  }

  async function pollTask(taskId) {
    try {
      const response = await api(`/api/phone/tasks/${taskId}`);
      const task = (await response.json()).data;
      renderTask(task);
      if (!TERMINAL.has(task.status)) setTimeout(() => pollTask(taskId), 2000);
    } catch (error) {
      setState(error.message, "failed");
    }
  }

  async function refreshStatus() {
    try {
      const response = await api("/api/phone/status");
      const data = (await response.json()).data;
      if (!data.adb.available) {
        setChip("chip-adb", "ADB 不可用", "bad");
      } else {
        const ready = data.adb.devices.filter((item) => item.state === "device");
        setChip("chip-adb", ready.length ? `手机已连接（${ready.length}）` : "未发现手机", ready.length ? "ok" : "bad");
      }
      setChip("chip-link", data.link.connected ? `S3 已连接 ${data.link.device?.fw || ""}` : "S3 未连接", data.link.connected ? "ok" : "");
      setChip("chip-model", data.vision.configured ? `模型 ${data.vision.model}` : "模型未配置", data.vision.configured ? "ok" : "bad");
      if (data.active) {
        $("stop").disabled = false;
        $("start").disabled = true;
        if (!streamTaskId) streamTask(data.active.id);
      } else if (!streamTaskId) {
        $("stop").disabled = true;
        $("start").disabled = false;
      }
    } catch (error) {
      if (error.message !== "登录已失效") setChip("chip-adb", error.message, "bad");
    }
  }

  async function refreshScreen() {
    if (previewBusy || document.hidden || !token) return;
    previewBusy = true;
    try {
      const response = await api("/api/phone/screenshot", { method: "POST" });
      const blob = await response.blob();
      if (!blob.size) throw new Error("空截图");
      const url = URL.createObjectURL(blob);
      $("screen").src = url;
      $("screen").classList.add("ready");
      $("screen-empty").hidden = true;
      if (screenUrl) URL.revokeObjectURL(screenUrl);
      screenUrl = url;
    } catch (error) {
      $("screen").classList.remove("ready");
      $("screen-empty").hidden = false;
    } finally {
      previewBusy = false;
    }
  }

  async function submitTask(event) {
    event.preventDefault();
    const goal = $("goal").value.trim();
    if (!goal) {
      setState("请先填写任务目标", "failed");
      return;
    }
    $("start").disabled = true;
    setState("正在创建任务…");
    try {
      const response = await api("/api/phone/tasks", {
        method: "POST",
        body: JSON.stringify({
          goal,
          controller: $("controller").value,
          max_actions: Number($("max-actions").value) || 15,
        }),
      });
      const task = (await response.json()).data;
      renderTask(task);
      streamTask(task.id);
    } catch (error) {
      setState(error.message, "failed");
      $("start").disabled = false;
    }
  }

  async function stopTask() {
    if (!activeTask) return;
    $("stop").disabled = true;
    try {
      await api(`/api/phone/tasks/${activeTask.id}/stop`, { method: "POST" });
      setState("正在停止…");
    } catch (error) {
      setState(error.message, "failed");
    }
  }

  function contentBox(image) {
    const rect = image.getBoundingClientRect();
    const width = image.naturalWidth || rect.width;
    const height = image.naturalHeight || rect.height;
    const scale = Math.min(rect.width / width, rect.height / height);
    const shownWidth = width * scale;
    const shownHeight = height * scale;
    return {
      left: rect.left + (rect.width - shownWidth) / 2,
      top: rect.top + (rect.height - shownHeight) / 2,
      width: shownWidth,
      height: shownHeight,
    };
  }

  async function manualTap(event) {
    if (activeTask && !TERMINAL.has(activeTask.status)) {
      setState("任务运行中，不能手动点按", "failed");
      return;
    }
    const image = $("screen");
    if (!image.classList.contains("ready")) return;
    const box = contentBox(image);
    const x = Math.round(((event.clientX - box.left) / box.width) * 1000);
    const y = Math.round(((event.clientY - box.top) / box.height) * 1000);
    if (x < 0 || y < 0 || x > 1000 || y > 1000) return;
    try {
      await api("/api/phone/actions", { method: "POST", body: JSON.stringify({ type: "tap", x, y }) });
      setState(`已发送点按 (${x}, ${y})`);
      setTimeout(refreshScreen, 400);
    } catch (error) {
      setState(error.message, "failed");
    }
  }

  function boot() {
    if (!token) {
      showGate();
      return;
    }
    $("app").hidden = false;
    $("task-form").addEventListener("submit", submitTask);
    $("stop").addEventListener("click", stopTask);
    $("refresh-screen").addEventListener("click", refreshScreen);
    $("screen").addEventListener("click", manualTap);
    refreshStatus();
    refreshScreen();
    setInterval(refreshStatus, 6000);
    setInterval(refreshScreen, 2000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) refreshScreen();
    });
  }

  boot();
})();
