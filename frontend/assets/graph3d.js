/* 知识图谱 3D 视图:桌面 /graph.html 与手机 /mobile/ 共用。
 *
 * 只依赖 /vendor/3d-force-graph.min.js(已本地化,不联网)。
 * 使用方式:const view = createGraphView(container, {token, apiBase}); await view.load();
 */
const LIB_URL = '/vendor/3d-force-graph.min.js';
const PALETTE = ['#4cc9f0', '#f72585', '#ffd166', '#06d6a0', '#b388ff', '#ff8fab', '#48cae4', '#f4a261'];
// 桌面端登录令牌叫 access_token,手机端叫 zhi_mobile_token
const TOKEN_KEYS = ['zhi_mobile_token', 'access_token'];

function storedToken() {
  for (const key of TOKEN_KEYS) {
    const value = localStorage.getItem(key);
    if (value) return value;
  }
  return '';
}

let libPromise = null;

function ensureLibrary() {
  if (window.ForceGraph3D) return Promise.resolve(window.ForceGraph3D);
  if (libPromise) return libPromise;
  libPromise = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = LIB_URL;
    script.async = true;
    script.onload = () => (window.ForceGraph3D ? resolve(window.ForceGraph3D) : reject(new Error('3D 引擎加载失败')));
    script.onerror = () => reject(new Error('3D 引擎加载失败,请检查 /vendor/3d-force-graph.min.js'));
    document.head.appendChild(script);
  });
  return libPromise;
}

async function api(path, token) {
  const response = await fetch(path, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    cache: 'no-store',
  });
  if (response.status === 401) throw new Error('登录已过期,请重新登录');
  if (!response.ok) {
    let detail = '请求失败';
    try { detail = (await response.json()).detail || detail; } catch { /* ignore */ }
    throw new Error(detail);
  }
  return response.json();
}

export function createGraphView(container, options = {}) {
  const token = options.token || storedToken();
  const isMobile = matchMedia('(max-width: 820px)').matches;
  const dpr = Math.min(isMobile ? 1.5 : 2, window.devicePixelRatio || 1);
  const nodeLimit = options.limit || (isMobile ? 260 : 500);

  let graph = null;
  let data = { nodes: [], links: [], communities: [], meta: {} };
  let selected = null;
  let destroyed = false;
  const neighbour = new Map();

  const colorOf = new Map();
  const communityLabel = new Map();

  function paletteFor(id) {
    return PALETTE[id % PALETTE.length];
  }

  function refreshColors() {
    graph.nodeColor(nodeColor).linkColor(linkColor);
  }

  function nodeColor(node) {
    if (selected) {
      if (node.id === selected || (neighbour.get(selected) || new Set()).has(node.id)) {
        return colorOf.get(node.community) || paletteFor(node.community);
      }
      return '#26303f';
    }
    return colorOf.get(node.community) || paletteFor(node.community);
  }

  function linkColor(link) {
    if (selected) {
      const sourceId = link.source.id || link.source;
      const targetId = link.target.id || link.target;
      return sourceId === selected || targetId === selected ? '#bee1ff' : '#1a2230';
    }
    return '#5c7ba6';
  }

  async function load(params = {}) {
    const query = new URLSearchParams();
    if (params.documentId) query.set('document_id', params.documentId);
    query.set('limit', String(nodeLimit));
    const payload = await api(`/api/knowledge/graph?${query.toString()}`, token);

    data = payload;
    neighbour.clear();
    data.nodes.forEach((node) => neighbour.set(node.id, new Set()));
    data.links.forEach((link) => {
      const sourceId = typeof link.source === 'object' ? link.source.id : link.source;
      const targetId = typeof link.target === 'object' ? link.target.id : link.target;
      if (neighbour.has(sourceId)) neighbour.get(sourceId).add(targetId);
      if (neighbour.has(targetId)) neighbour.get(targetId).add(sourceId);
    });

    colorOf.clear();
    communityLabel.clear();
    data.communities.forEach((community) => {
      colorOf.set(community.id, community.color || paletteFor(community.id));
      communityLabel.set(community.id, community.label);
    });

    if (!graph) {
      const ForceGraph3D = await ensureLibrary();
      if (destroyed) return data;
      graph = ForceGraph3D()(container)
        .backgroundColor('#05070d')
        .showNavInfo(false)
        .nodeId('id')
        .nodeVal((node) => 1 + Math.min(6, node.degree) * 0.35)
        .nodeRelSize(isMobile ? 3.4 : 4.2)
        .nodeOpacity(0.92)
        .nodeResolution(isMobile ? 10 : 16)
        .nodeColor(nodeColor)
        .linkColor(linkColor)
        .linkOpacity(0.55)
        .linkWidth((link) => Math.min(2, 0.4 + (link.weight || 1) * 0.3))
        .linkDirectionalParticles(isMobile ? 0 : (link) => Math.min(2, Math.max(1, Math.round((link.weight || 1) / 2))))
        .linkDirectionalParticleWidth(1.4)
        .nodeLabel((node) => `<div style="padding:6px 10px;border-radius:8px;background:rgba(8,12,20,.95);color:#e8eef9;font:12px/1.5 'Microsoft YaHei',sans-serif;border:1px solid ${nodeColor(node)}66">${node.name} · ${node.type} · ${node.degree} 条关系</div>`)
        .onNodeClick((node) => {
          const id = node.id;
          if (selected === id) { clearSelection(); return; }
          selected = id;
          focus(node);
          refreshColors();
          if (options.onSelect) options.onSelect(node, neighbour.get(id) || new Set());
        })
        .onBackgroundClick(() => clearSelection());

      graph.d3Force('charge').strength(isMobile ? -90 : -130);
      graph.d3Force('link').distance((link) => Math.max(20, 48 - (link.weight || 1) * 5));
      graph.d3AlphaDecay(0.024);
      graph.d3VelocityDecay(0.33);
      graph.warmupTicks(40);
      graph.cooldownTicks(200);

      const controls = graph.controls();
      controls.enableDamping = true;
      controls.dampingFactor = 0.08;
      controls.minDistance = 40;
      controls.maxDistance = 900;
      startIdleSpin(controls);
    }

    graph.graphData({ nodes: data.nodes.slice(), links: data.links.slice() });
    setTimeout(() => {
      if (graph && !destroyed) graph.zoomToFit(900, isMobile ? 40 : 60);
    }, 600);
    return data;
  }

  let lastAction = performance.now();
  const interactiveEvents = ['pointerdown', 'wheel', 'touchstart', 'keydown', 'pointerup'];
  interactiveEvents.forEach((event) =>
    container.addEventListener(event, () => { lastAction = performance.now(); }, { passive: true })
  );
  container.addEventListener('pointermove', (event) => {
    if (event.buttons) lastAction = performance.now();
  }, { passive: true });

  function startIdleSpin(controls) {
    const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduceMotion) return;
    let previous = performance.now();
    const tick = (now) => {
      if (destroyed) return;
      const delta = Math.min(0.08, Math.max(0, (now - previous) / 1000));
      previous = now;
      if (graph && now - lastAction > 1600) {
        const camera = graph.camera();
        const target = controls.target;
        const dx = camera.position.x - target.x;
        const dz = camera.position.z - target.z;
        const radius = Math.hypot(dx, dz);
        if (radius > 0.5) {
          const angle = Math.atan2(dz, dx) + 0.10 * delta;
          camera.position.x = target.x + Math.cos(angle) * radius;
          camera.position.z = target.z + Math.sin(angle) * radius;
          camera.lookAt(target.x, target.y, target.z);
          try {
            const renderer = typeof graph.renderer === 'function' ? graph.renderer() : null;
            if (renderer && renderer.render) renderer.render(graph.scene(), graph.camera());
          } catch { /* 渲染失败不影响交互 */ }
        }
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  function focus(node) {
    const radius = Math.hypot(node.x || 0, node.y || 0, node.z || 0) || 1;
    const ratio = 1 + (isMobile ? 55 : 70) / radius;
    graph.cameraPosition(
      { x: (node.x || 0) * ratio, y: (node.y || 0) * ratio, z: (node.z || 0) * ratio },
      node,
      900
    );
  }

  function clearSelection() {
    selected = null;
    refreshColors();
    if (options.onSelect) options.onSelect(null, new Set());
  }

  function resize() {
    if (graph) graph.width(container.clientWidth).height(container.clientHeight);
  }

  function destroy() {
    destroyed = true;
    if (graph) {
      try { graph._destructor && graph._destructor(); } catch { /* ignore */ }
      container.replaceChildren();
    }
    graph = null;
  }

  return {
    load,
    resize,
    destroy,
    clearSelection,
    focusById(id) {
      const node = graph && graph.graphData().nodes.find((item) => item.id === String(id));
      if (!node) return false;
      selected = node.id;
      focus(node);
      refreshColors();
      if (options.onSelect) options.onSelect(node, neighbour.get(node.id) || new Set());
      return true;
    },
    get selectedId() { return selected; },
    getData: () => data,
    colorOf: (id) => colorOf.get(id) || paletteFor(id),
    communityLabel: (id) => communityLabel.get(id) || '',
  };
}

export async function fetchEntityDetail(entityId, token) {
  return api(`/api/knowledge/graph/entities/${entityId}`, token || storedToken());
}

export async function fetchDocuments(token) {
  const payload = await api('/api/knowledge/documents', token || storedToken());
  return payload.data || [];
}
