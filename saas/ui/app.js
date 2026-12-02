/* InnerChispa Cloud Second Brain UI — Safe DOM Rendering (textContent only, memory-only session token). */
(function () {
  'use strict';

  var sessionToken = '';
  var activeUser = null;

  function $(id) { return document.getElementById(id); }
  function clear(el) { while (el && el.firstChild) el.removeChild(el.firstChild); }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = String(text);
    return n;
  }

  function showBanner(kind, text) {
    var b = $('status-banner');
    b.className = 'banner show ' + kind;
    b.textContent = text;
  }

  async function api(method, path, body) {
    var headers = {};
    if (sessionToken) headers['Authorization'] = 'Bearer ' + sessionToken;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    var res = await fetch(path, {
      method: method,
      headers: headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: 'no-store'
    });
    var data = null;
    try { data = await res.json(); } catch (_) { data = null; }
    return { ok: res.ok, status: res.status, data: data };
  }

  function renderGraph(graph) {
    var svg = $('graph-svg');
    clear(svg);
    var nodes = (graph && graph.nodes) || [];
    var edges = (graph && graph.edges) || [];
    if (!nodes.length) {
      $('graph-inspector').textContent = 'No processed entities yet. Upload a document to generate a live knowledge graph.';
      return;
    }
    var ns = 'http://www.w3.org/2000/svg';
    var pos = {};
    var cx = 550, cy = 210;
    nodes.forEach(function (n, idx) {
      var angle = (idx / nodes.length) * Math.PI * 2;
      var rx = n.kind === 'document' ? 180 : 370;
      var ry = n.kind === 'document' ? 110 : 165;
      pos[n.id] = { x: Math.round(cx + Math.cos(angle) * rx), y: Math.round(cy + Math.sin(angle) * ry) };
    });
    edges.forEach(function (e) {
      var a = pos[e.source], b = pos[e.target];
      if (!a || !b) return;
      var line = document.createElementNS(ns, 'line');
      line.setAttribute('x1', a.x); line.setAttribute('y1', a.y);
      line.setAttribute('x2', b.x); line.setAttribute('y2', b.y);
      line.setAttribute('stroke', 'rgba(164,228,222,0.28)');
      line.setAttribute('stroke-width', '1.5');
      svg.appendChild(line);
    });
    nodes.forEach(function (n) {
      var p = pos[n.id];
      var g = document.createElementNS(ns, 'g');
      g.style.cursor = 'pointer';
      var c = document.createElementNS(ns, 'circle');
      c.setAttribute('cx', p.x); c.setAttribute('cy', p.y);
      c.setAttribute('r', n.kind === 'document' ? '15' : '11');
      c.setAttribute('fill', n.kind === 'document' ? '#a4e4de' : (n.kind === 'project' ? '#ef9e8a' : '#38bdf8'));
      g.appendChild(c);
      var t = document.createElementNS(ns, 'text');
      t.setAttribute('x', p.x + 18); t.setAttribute('y', p.y + 4);
      t.setAttribute('fill', '#edf2f8'); t.setAttribute('font-size', '12');
      t.textContent = n.label.slice(0, 26);
      g.appendChild(t);
      g.addEventListener('click', function () {
        $('graph-inspector').textContent = JSON.stringify({
          node_id: n.id, label: n.label, kind: n.kind, supporting_docs: n.doc_ids
        }, null, 2);
      });
      svg.appendChild(g);
    });
  }

  async function refreshWorkspace() {
    if (!activeUser) return;
    $('auth-view').classList.add('hidden');
    $('workspace-view').classList.remove('hidden');
    $('logout-btn').classList.remove('hidden');
    $('role-badge').textContent = activeUser.role.toUpperCase() + ' · ' + activeUser.tenant_id;

    if (activeUser.role === 'superadmin') {
      $('tab-admin-btn').classList.remove('hidden');
      var adm = await api('GET', '/api/admin/orgs');
      if (adm.ok && adm.data) {
        var tbody = $('admin-orgs-tbody');
        clear(tbody);
        (adm.data.organizations || []).forEach(function (o) {
          var tr = el('tr');
          tr.appendChild(el('td', 'mono', o.tenant_id));
          tr.appendChild(el('td', null, o.name));
          tr.appendChild(el('td', 'mono', o.plan));
          tr.appendChild(el('td', 'mono', o.status));
          tr.appendChild(el('td', 'mono', o.users_count));
          tr.appendChild(el('td', 'mono', o.docs_count));
          tbody.appendChild(tr);
        });
      }
      return;
    }

    var ov = await api('GET', '/api/tenant/overview');
    if (ov.ok && ov.data) {
      var u = ov.data.usage || {};
      $('tenant-subtitle').textContent = ov.data.organization.name + ' (' + ov.data.tenant_id + ') · Cloud-Native Multi-Tenant';
      $('kpi-docs').textContent = String(u.documents || 0);
      $('kpi-quota').textContent = 'Limit: ' + (u.max_docs || 0) + ' docs';
      $('kpi-graph').textContent = String(u.graph_nodes || 0) + ' nodes';
      $('kpi-edges').textContent = String(u.graph_edges || 0) + ' relations';
      $('kpi-users').textContent = String(u.users || 0);
      $('kpi-plan').textContent = 'Plan: ' + ov.data.organization.plan;
      $('kpi-audit').textContent = String((ov.data.audit_chain && ov.data.audit_chain.checked) || 0);
      $('kpi-chain-state').textContent = (ov.data.audit_chain && ov.data.audit_chain.valid) ? 'SHA-256 VALID' : 'BROKEN';

      var cb = $('conn-tbody'); clear(cb);
      (ov.data.connectors || []).forEach(function (c) {
        var tr = el('tr');
        tr.appendChild(el('td', 'mono', c.provider));
        tr.appendChild(el('td', null, c.display_name));
        tr.appendChild(el('td', 'mono', c.status));
        tr.appendChild(el('td', 'mono', c.items_synced));
        tr.appendChild(el('td', 'mono', c.last_sync_at || '—'));
        cb.appendChild(tr);
      });
    }

    var docs = await api('GET', '/api/tenant/documents');
    if (docs.ok && docs.data) {
      var db = $('docs-tbody'); clear(db);
      (docs.data.documents || []).forEach(function (d) {
        var tr = el('tr');
        tr.appendChild(el('td', null, d.title));
        tr.appendChild(el('td', 'mono', d.doc_type));
        tr.appendChild(el('td', 'mono', d.chunk_count));
        tr.appendChild(el('td', 'mono', String(d.sha256 || '').slice(0, 12)));
        db.appendChild(tr);
      });
    }

    var gr = await api('GET', '/api/tenant/graph');
    if (gr.ok && gr.data) renderGraph(gr.data);

    var us = await api('GET', '/api/tenant/users');
    if (us.ok && us.data) {
      var ub = $('users-tbody'); clear(ub);
      (us.data.users || []).forEach(function (u) {
        var tr = el('tr');
        tr.appendChild(el('td', null, u.full_name));
        tr.appendChild(el('td', 'mono', u.email));
        tr.appendChild(el('td', 'mono', u.role));
        tr.appendChild(el('td', 'mono', u.status));
        ub.appendChild(tr);
      });
    }

    var au = await api('GET', '/api/tenant/audit');
    if (au.ok && au.data) {
      $('audit-output').textContent = JSON.stringify(au.data, null, 2);
    }
  }

  document.querySelectorAll('.tab').forEach(function (btn) {
    btn.addEventListener('click', function () {
      document.querySelectorAll('.tab').forEach(function (b) { b.classList.remove('active'); });
      document.querySelectorAll('.pane').forEach(function (p) { p.classList.remove('active'); });
      btn.classList.add('active');
      var pane = $(btn.getAttribute('data-pane'));
      if (pane) pane.classList.add('active');
    });
  });

  $('login-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/auth/login', {
      email: $('login-email').value,
      password: $('login-password').value
    });
    if (!r.ok) {
      showBanner('err', 'Sign in failed: ' + ((r.data && r.data.detail) || r.status));
      return;
    }
    sessionToken = r.data.access_token;
    activeUser = r.data.user;
    showBanner('ok', 'Authenticated as ' + activeUser.email + ' (' + activeUser.tenant_id + ')');
    await refreshWorkspace();
  });

  $('logout-btn').addEventListener('click', function () {
    sessionToken = '';
    activeUser = null;
    $('workspace-view').classList.add('hidden');
    $('auth-view').classList.remove('hidden');
    $('logout-btn').classList.add('hidden');
    $('role-badge').textContent = 'GUEST';
    showBanner('ok', 'Signed out cleanly.');
  });

  $('upload-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/tenant/documents', {
      title: $('doc-title').value || 'Untitled Document',
      filename: ($('doc-title').value || 'doc').toLowerCase().replace(/[^a-z0-9]+/g, '_') + '.md',
      doc_type: $('doc-type').value,
      content: $('doc-content').value
    });
    if (!r.ok) { showBanner('err', 'Upload failed: ' + ((r.data && r.data.detail) || r.status)); return; }
    showBanner('ok', 'Indexed ' + r.data.doc_id + ' (' + r.data.chunk_count + ' chunks, ' + r.data.graph_nodes_added + ' graph nodes)');
    await refreshWorkspace();
  });

  $('ask-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/tenant/ask', { question: $('ask-input').value, top_k: 4 });
    if (!r.ok) { showBanner('err', 'Query failed: ' + ((r.data && r.data.detail) || r.status)); return; }
    $('ask-output').textContent = r.data.answer;
  });

  $('mint-mcp-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/auth/mcp-token', { ttl_seconds: 3600 });
    if (!r.ok) { showBanner('err', 'Token mint failed: ' + ((r.data && r.data.detail) || r.status)); return; }
    $('mcp-output').textContent = 'Scoped OAuth MCP token issued (read-only, brain:read, expires ' + r.data.expires_at + ').\nKeep this token private in your ChatGPT connector settings.';
  });

  $('export-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/tenant/export');
    if (!r.ok) { showBanner('err', 'Export failed: ' + ((r.data && r.data.detail) || r.status)); return; }
    $('audit-output').textContent = 'Verified tenant backup exported.\nDocuments: ' + r.data.documents.length + '\nBundle SHA-256: ' + r.data.bundle_sha256;
  });
})();
