(() => {
  const reposBody = document.getElementById("repos-body");
  const graphTitle = document.getElementById("graph-title");
  const graphSubtitle = document.getElementById("graph-subtitle");
  const detailTitle = document.getElementById("detail-title");
  const detailBody = document.getElementById("detail-body");
  const searchResults = document.getElementById("search-results");
  const blastBody = document.getElementById("blast-body");
  const searchForm = document.getElementById("search-form");
  const searchInput = document.getElementById("search-input");

  const state = {
    repos: [],
    graph: null,
    selectedRepo: null,
    cy: null,
  };

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      Object.entries(attrs).forEach(([key, value]) => {
        if (value == null) return;
        if (key === "className") node.className = value;
        else if (key === "text") node.textContent = value;
        else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2).toLowerCase(), value);
        else node.setAttribute(key, value);
      });
    }
    (children || []).forEach((child) => {
      if (child == null) return;
      node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    });
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function chips(values) {
    const wrap = el("span");
    (values || []).forEach((value) => wrap.appendChild(el("span", { className: "chip", text: String(value) })));
    if (!wrap.childNodes.length) wrap.appendChild(document.createTextNode("—"));
    return wrap;
  }

  async function api(path) {
    const response = await fetch(path, { credentials: "same-origin", headers: { Accept: "application/json" } });
    if (response.status === 401) {
      window.location.href = "/ui/login";
      throw new Error("unauthorized");
    }
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || payload.detail || response.statusText);
    }
    return payload;
  }

  function setDetail(title, nodes) {
    detailTitle.textContent = title;
    clear(detailBody);
    nodes.forEach((node) => detailBody.appendChild(node));
    blastBody.hidden = true;
    clear(blastBody);
  }

  function hideSearch() {
    searchResults.hidden = true;
    clear(searchResults);
  }

  function kv(pairs) {
    const list = el("dl", { className: "kv" });
    pairs.forEach(([key, value]) => {
      list.appendChild(el("dt", { text: key }));
      const dd = el("dd");
      if (value instanceof Node) dd.appendChild(value);
      else dd.textContent = value == null || value === "" ? "—" : String(value);
      list.appendChild(dd);
    });
    return list;
  }

  function renderRepos(repos) {
    clear(reposBody);
    if (!repos.length) {
      reposBody.appendChild(el("tr", null, [el("td", { colspan: "5", className: "muted", text: "No repositories indexed yet." })]));
      return;
    }
    repos.forEach((repo) => {
      const scan = repo.last_scanned_at ? repo.last_scanned_at.replace("T", " ").slice(0, 19) : "never";
      const sha = repo.last_commit_sha ? repo.last_commit_sha.slice(0, 8) : "no git SHA";
      const row = el("tr", { "data-repo": repo.name });
      const nameCell = el("td");
      nameCell.appendChild(el("strong", { text: repo.name }));
      nameCell.appendChild(el("div", { className: "muted path", text: repo.path || "—" }));
      row.appendChild(nameCell);
      const scanCell = el("td");
      scanCell.appendChild(el("div", { text: sha }));
      scanCell.appendChild(el("div", { className: "muted", text: scan }));
      row.appendChild(scanCell);
      row.appendChild(el("td", { text: `${repo.file_count ?? "—"} files · ${repo.symbol_count ?? "—"} symbols · ${repo.node_count ?? "—"} nodes · ${repo.edge_count ?? "—"} edges` }));
      const tech = el("td");
      tech.appendChild(chips(repo.technologies || repo.languages));
      row.appendChild(tech);
      const bounds = el("td");
      bounds.appendChild(chips(repo.boundary_kinds));
      row.appendChild(bounds);
      row.addEventListener("click", () => selectRepo(repo.name));
      reposBody.appendChild(row);
    });
  }

  function graphElements(graph) {
    const nodes = (graph.nodes || []).map((node) => ({
      data: {
        id: node.id,
        label: node.label || node.name || node.id,
        kind: node.kind,
        group: node.group || node.repo || "",
      },
    }));
    const edges = (graph.edges || []).map((edge, index) => ({
      data: {
        id: edge.id || `${edge.src}->${edge.dst}:${index}`,
        source: edge.src,
        target: edge.dst,
        label: edge.label || (edge.kinds || []).join(", "),
      },
    }));
    return [...nodes, ...edges];
  }

  function ensureCy() {
    if (state.cy) return state.cy;
    state.cy = cytoscape({
      container: document.getElementById("cy"),
      wheelSensitivity: 0.2,
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "background-color": "#0f6e62",
            color: "#1f2a24",
            "font-size": 12,
            "text-wrap": "wrap",
            "text-max-width": 110,
            "text-valign": "bottom",
            "text-margin-y": 6,
            width: 34,
            height: 34,
          },
        },
        {
          selector: "node[kind != 'repository']",
          style: { "background-color": "#b86a2a", width: 18, height: 18 },
        },
        {
          selector: "edge",
          style: {
            label: "data(label)",
            "curve-style": "bezier",
            "target-arrow-shape": "triangle",
            width: 2,
            "line-color": "#8aa39b",
            "target-arrow-color": "#8aa39b",
            "font-size": 10,
            "text-background-color": "#f7fbf9",
            "text-background-opacity": 0.85,
            "text-background-padding": 2,
            color: "#3d4a44",
          },
        },
        {
          selector: ":selected",
          style: { "border-width": 3, "border-color": "#1f2a24" },
        },
      ],
      layout: { name: "cose", animate: false, padding: 24 },
    });
    state.cy.on("tap", "node", (event) => {
      const id = event.target.id();
      if (!state.graph) return;
      if (state.graph.level === "repo") {
        selectRepo(id);
        return;
      }
      loadNode(id);
    });
    return state.cy;
  }

  function drawGraph(graph) {
    state.graph = graph;
    const cy = ensureCy();
    cy.elements().remove();
    cy.add(graphElements(graph));
    cy.layout({
      name: graph.level === "repo" ? "circle" : "cose",
      animate: false,
      padding: 36,
      nodeDimensionsIncludeLabels: true,
    }).run();
    cy.resize();
    cy.fit(undefined, 28);
  }

  async function loadRepoGraph() {
    state.selectedRepo = null;
    document.querySelectorAll("#repos-body tr").forEach((row) => row.classList.remove("selected"));
    graphTitle.textContent = "Dependency graph";
    graphSubtitle.textContent = "Repository links from HTTP, Kafka, SQL, RabbitMQ, artifacts, and other boundary edges.";
    const graph = await api("/api/graph");
    drawGraph(graph);
    hideSearch();
    setDetail("Detail", [
      el("p", { className: "muted", text: "Click a repository in the table or graph to drill down to its endpoints, topics, and tables." }),
    ]);
  }

  async function selectRepo(name) {
    state.selectedRepo = name;
    document.querySelectorAll("#repos-body tr").forEach((row) => {
      row.classList.toggle("selected", row.getAttribute("data-repo") === name);
    });
    const detail = await api("/api/repos/" + encodeURIComponent(name));
    graphTitle.textContent = name;
    graphSubtitle.textContent = "Boundary nodes and cross-repo links for this repository.";
    drawGraph(detail.graph || { nodes: [], edges: [] });
    const blocks = [
      kv([
        ["Path", detail.path],
        ["Last SHA", detail.last_commit_sha],
        ["Scanned", detail.last_scanned_at],
        ["Counts", `${detail.file_count} files · ${detail.symbol_count} symbols · ${detail.node_count} nodes · ${detail.edge_count} edges`],
      ]),
      el("h3", { text: "Boundaries" }),
    ];
    (detail.boundaries || []).forEach((boundary) => {
      const item = el("div", { className: "edge" });
      const button = el("button", { type: "button", text: `${boundary.kind}: ${boundary.name}` });
      button.addEventListener("click", () => loadNode(boundary.id));
      item.appendChild(button);
      const links = boundary.cross_repo_links || [];
      item.appendChild(el("div", { className: "muted", text: links.length ? `${links.length} cross-repo link(s)` : "No cross-repo links" }));
      blocks.push(item);
    });
    if (!(detail.boundaries || []).length) {
      blocks.push(el("p", { className: "muted", text: "No boundary nodes in this repository." }));
    }
    hideSearch();
    setDetail(name, blocks);
  }

  function renderEdge(edge) {
    const other = edge.other || {};
    const item = el("div", { className: "edge" });
    const button = el("button", { type: "button", text: other.name || other.id || "node" });
    button.addEventListener("click", () => loadNode(other.id));
    item.appendChild(el("div", null, [
      document.createTextNode(`${edge.direction} · ${edge.kind} · `),
      button,
    ]));
    const confidence = edge.confidence == null ? "—" : Number(edge.confidence).toFixed(2);
    item.appendChild(el("div", { className: "muted", text: `confidence ${confidence} · rule ${edge.rule || "—"}` }));
    const evidence = Array.isArray(edge.evidence) ? edge.evidence : [];
    if (evidence.length) {
      const lines = evidence.map((entry) => {
        const loc = [entry.repo, entry.path, entry.line].filter((part) => part != null && part !== "").join(":");
        return `${entry.role || "evidence"} ${entry.name || entry.id || ""} ${loc}`.trim();
      });
      item.appendChild(el("div", { text: lines.join(" · ") }));
    }
    return item;
  }

  async function loadNode(nodeId) {
    if (!nodeId) return;
    const detail = await api("/api/nodes/" + encodeURIComponent(nodeId));
    const node = detail.node || {};
    const blocks = [
      kv([
        ["ID", node.id],
        ["Kind", node.kind],
        ["Repo", node.repo || (detail.repos || []).join(", ")],
        ["Path", node.path],
        ["Lines", node.start_line],
      ]),
      el("button", { type: "button", text: "Blast radius", onClick: () => loadBlast(node.id) }),
      el("h3", { text: "Outgoing" }),
    ];
    (detail.outgoing || []).forEach((edge) => blocks.push(renderEdge(edge)));
    if (!(detail.outgoing || []).length) blocks.push(el("p", { className: "muted", text: "No outgoing edges." }));
    blocks.push(el("h3", { text: "Incoming" }));
    (detail.incoming || []).forEach((edge) => blocks.push(renderEdge(edge)));
    if (!(detail.incoming || []).length) blocks.push(el("p", { className: "muted", text: "No incoming edges." }));
    setDetail(node.name || node.id, blocks);
  }

  async function loadBlast(nodeId) {
    const payload = await api("/api/blast-radius?id=" + encodeURIComponent(nodeId));
    const diagram = await api("/api/blast-radius?id=" + encodeURIComponent(nodeId) + "&format=mermaid");
    blastBody.hidden = false;
    clear(blastBody);
    blastBody.appendChild(el("h3", { text: "Blast radius" }));
    blastBody.appendChild(el("p", { text: `Affected repos: ${(payload.affected_repos || []).join(", ") || "none"}` }));
    blastBody.appendChild(el("p", { className: "muted", text: `${(payload.nodes || []).length} node(s), ${(payload.edges || []).length} edge(s)` }));
    const byId = {};
    (payload.nodes || []).forEach((node) => { byId[node.id] = node; });
    const interesting = (payload.edges || []).filter((edge) => edge.confidence != null);
    interesting.slice(0, 16).forEach((edge) => {
      const src = byId[edge.src] || {};
      const dst = byId[edge.dst] || {};
      const confidence = edge.confidence == null ? "—" : Number(edge.confidence).toFixed(2);
      blastBody.appendChild(el("div", {
        className: "edge",
        text: `${src.name || edge.src} → ${dst.name || edge.dst} · ${edge.kind} · confidence ${confidence} · ${edge.rule || "—"}`,
      }));
    });
    if (diagram.mermaid) {
      blastBody.appendChild(el("h3", { text: "Mermaid" }));
      blastBody.appendChild(el("pre", { className: "mermaid-source", text: diagram.mermaid }));
    }
    const htmlLink = el("a", {
      className: "text-link",
      href: "/api/blast-radius?id=" + encodeURIComponent(nodeId) + "&format=html",
      target: "_blank",
      rel: "noopener",
      text: "Open HTML export",
    });
    blastBody.appendChild(htmlLink);
    if (state.cy) {
      state.cy.resize();
      state.cy.fit(undefined, 28);
    }
  }

  async function runSearch(query) {
    const payload = await api("/api/search?q=" + encodeURIComponent(query) + "&limit=25");
    searchResults.hidden = false;
    clear(searchResults);
    searchResults.appendChild(el("h3", { text: "Search results" }));
    (payload.results || []).forEach((item) => {
      const row = el("div", { className: "edge" });
      const button = el("button", { type: "button", text: item.name || item.id });
      button.addEventListener("click", () => loadNode(item.id));
      row.appendChild(button);
      row.appendChild(el("div", { className: "muted", text: `${item.kind || ""} ${item.repo || ""} ${item.path || ""}`.trim() }));
      searchResults.appendChild(row);
    });
    if (!(payload.results || []).length) {
      searchResults.appendChild(el("p", { className: "muted", text: "No matches." }));
    }
  }

  searchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const query = searchInput.value.trim();
    if (query) runSearch(query).catch(showError);
  });
  document.getElementById("show-repo-graph").addEventListener("click", () => loadRepoGraph().catch(showError));
  document.getElementById("fit-graph").addEventListener("click", () => {
    if (state.cy) {
      state.cy.resize();
      state.cy.fit(undefined, 24);
    }
  });

  function showError(error) {
    setDetail("Error", [el("p", { className: "error", text: error.message || String(error) })]);
  }

  async function boot() {
    const params = new URLSearchParams(window.location.search);
    const payload = await api("/api/repos");
    state.repos = payload.repos || [];
    if (payload.name) document.getElementById("workspace-name").textContent = payload.name;
    renderRepos(state.repos);
    await loadRepoGraph();
    if (params.get("repo")) await selectRepo(params.get("repo"));
    if (params.get("node")) await loadNode(params.get("node"));
    if (params.get("q")) {
      searchInput.value = params.get("q");
      await runSearch(params.get("q"));
    }
  }

  boot().catch(showError);
})();
