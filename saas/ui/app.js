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

  async function inspectNodeSource(n) {
    $('graph-inspector').textContent = JSON.stringify({
      node_id: n.id, label: n.label, kind: n.kind, supporting_docs: n.doc_ids
    }, null, 2);
    if (n.doc_ids && n.doc_ids.length) {
      var r = await api('GET', '/api/tenant/documents/' + encodeURIComponent(n.doc_ids[0]));
      if (r.ok && r.data) {
        $('graph-doc-preview').textContent =
          'Document: ' + r.data.title + ' (' + r.data.doc_id + ')\n' +
          'SHA-256: ' + r.data.sha256 + ' · Verified: ' + r.data.integrity_verified + '\n\n' +
          r.data.content;
      }
    }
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
    var docNodes = nodes.filter(function (n) { return n.kind === 'document'; });
    var entNodes = nodes.filter(function (n) { return n.kind !== 'document'; });
    docNodes.forEach(function (n, idx) {
      var angle = (idx / Math.max(1, docNodes.length)) * Math.PI * 2 - Math.PI / 2;
      pos[n.id] = { x: Math.round(cx + Math.cos(angle) * 145), y: Math.round(cy + Math.sin(angle) * 78) };
    });
    entNodes.forEach(function (n, idx) {
      var angle = (idx / Math.max(1, entNodes.length)) * Math.PI * 2 - Math.PI / 2;
      pos[n.id] = { x: Math.round(cx + Math.cos(angle) * 390), y: Math.round(cy + Math.sin(angle) * 168) };
    });
    edges.forEach(function (e) {
      var a = pos[e.source], b = pos[e.target];
      if (!a || !b) return;
      var line = document.createElementNS(ns, 'line');
      line.setAttribute('x1', a.x); line.setAttribute('y1', a.y);
      line.setAttribute('x2', b.x); line.setAttribute('y2', b.y);
      line.setAttribute('stroke', 'rgba(164,228,222,0.32)');
      line.setAttribute('stroke-width', '1.6');
      svg.appendChild(line);
    });
    nodes.forEach(function (n) {
      var p = pos[n.id];
      var g = document.createElementNS(ns, 'g');
      g.style.cursor = 'pointer';
      var halo = document.createElementNS(ns, 'circle');
      halo.setAttribute('cx', p.x); halo.setAttribute('cy', p.y);
      halo.setAttribute('r', n.kind === 'document' ? '22' : '16');
      halo.setAttribute('fill', n.kind === 'document' ? 'rgba(164,228,222,0.14)' : 'rgba(239,158,138,0.12)');
      g.appendChild(halo);
      var c = document.createElementNS(ns, 'circle');
      c.setAttribute('cx', p.x); c.setAttribute('cy', p.y);
      c.setAttribute('r', n.kind === 'document' ? '13' : '9');
      c.setAttribute('fill', n.kind === 'document' ? '#a4e4de' : (n.kind === 'project' ? '#ef9e8a' : '#38bdf8'));
      g.appendChild(c);
      var t = document.createElementNS(ns, 'text');
      t.setAttribute('x', p.x + 18); t.setAttribute('y', p.y + 4);
      t.setAttribute('fill', '#edf2f8'); t.setAttribute('font-size', '12');
      t.textContent = n.label.slice(0, 28);
      g.appendChild(t);
      g.addEventListener('click', function () { inspectNodeSource(n); });
      svg.appendChild(g);
    });
  }

  function activateTab(paneId) {
    document.querySelectorAll('.tab').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-pane') === paneId);
    });
    document.querySelectorAll('.pane').forEach(function (p) {
      p.classList.toggle('active', p.id === paneId);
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
      $('tenant-subtitle').textContent = 'InnerChispa Cloud Platform · Governance Mode (Zero Private Doc Access)';
      activateTab('pane-admin');
      var adm = await api('GET', '/api/admin/orgs');
      var orgs = (adm.ok && adm.data && adm.data.organizations) || [];
      if (adm.ok && adm.data) {
        var tbody = $('admin-orgs-tbody'); clear(tbody);
        orgs.forEach(function (o) {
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
      var ah = await api('GET', '/api/admin/health');
      if (ah.ok && ah.data) {
        $('admin-health-output').textContent = JSON.stringify(ah.data, null, 2);
        $('kpi-docs').textContent = String(orgs.reduce(function (s, o) { return s + (o.docs_count || 0); }, 0));
        $('kpi-quota').textContent = 'Aggregate across ' + (ah.data.tenants_total || 0) + ' orgs';
        $('kpi-graph').textContent = String(ah.data.tenants_active || 0) + ' active';
        $('kpi-edges').textContent = String(ah.data.tenants_total || 0) + ' total organizations';
        $('kpi-users').textContent = String(orgs.reduce(function (s, o) { return s + (o.users_count || 0); }, 0));
        $('kpi-plan').textContent = 'Open tickets: ' + (ah.data.open_support_tickets || 0);
        $('kpi-audit').textContent = String((ah.data.platform_audit_chain && ah.data.platform_audit_chain.checked) || 0);
        $('kpi-chain-state').textContent = (ah.data.platform_audit_chain && ah.data.platform_audit_chain.valid) ? 'PLATFORM SHA-256 VALID' : 'BROKEN';
      }
      return;
    }

    var ov = await api('GET', '/api/tenant/overview');
    if (ov.ok && ov.data) {
      var u = ov.data.usage || {};
      $('tenant-subtitle').textContent = ov.data.organization.name + ' (' + ov.data.tenant_id + ') · Cloud-Native Multi-Tenant';
      $('kpi-docs').textContent = String(u.documents || 0);
      $('kpi-quota').textContent = (u.documents || 0) + ' / ' + (u.max_docs || 0) + ' docs';
      var pct = u.max_docs ? Math.min(100, Math.round((u.documents / u.max_docs) * 100)) : 0;
      $('meter-docs').style.width = pct + '%';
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

      var convs = ov.data.recent_conversations || [];
      $('conv-list').textContent = convs.length
        ? convs.map(function (c) { return '[' + c.created_at + '] Q: ' + c.question + '\n' + c.answer; }).join('\n\n---\n\n')
        : 'No conversations recorded yet.';
    }

    var ob = await api('GET', '/api/tenant/onboarding');
    if (ob.ok && ob.data) {
      $('onboarding-summary').textContent = 'Progress: ' + ob.data.completed + '/' + ob.data.total + ' steps (' + ob.data.percent + '%)';
      var wrap = $('onboarding-steps'); clear(wrap);
      (ob.data.steps || []).forEach(function (s) {
        var row = el('div', 'step-row');
        row.appendChild(el('span', null, s.title));
        row.appendChild(el('span', s.done ? 'pill' : 'pill coral', s.done ? 'DONE' : 'PENDING'));
        wrap.appendChild(row);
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
    if (au.ok && au.data) $('audit-output').textContent = JSON.stringify(au.data, null, 2);
  }

  document.querySelectorAll('.tab').forEach(function (btn) {
    btn.addEventListener('click', function () { activateTab(btn.getAttribute('data-pane')); });
  });

  $('login-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/auth/login', { email: $('login-email').value, password: $('login-password').value });
    if (!r.ok) { showBanner('err', 'Sign in failed: ' + ((r.data && r.data.detail) || r.status)); return; }
    sessionToken = r.data.access_token;
    activeUser = r.data.user;
    showBanner('ok', 'Authenticated as ' + activeUser.email + ' (' + activeUser.tenant_id + ')');
    await refreshWorkspace();
  });

  $('rec-req-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/auth/recovery/request', { email: $('rec-email').value });
    showBanner(r.ok ? 'ok' : 'err', r.ok ? 'Recovery request accepted (valid 15 min).' : 'Recovery request failed.');
  });

  $('rec-confirm-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/auth/recovery/confirm', {
      email: $('rec-email').value,
      recovery_token: $('rec-token').value,
      new_password: $('rec-new-pw').value
    });
    showBanner(r.ok ? 'ok' : 'err', r.ok ? 'Password updated & prior sessions revoked. Sign in now.' : ((r.data && r.data.detail) || 'Reset failed'));
  });

  $('logout-btn').addEventListener('click', function () {
    sessionToken = ''; activeUser = null;
    $('workspace-view').classList.add('hidden');
    $('auth-view').classList.remove('hidden');
    $('logout-btn').classList.add('hidden');
    $('tab-admin-btn').classList.add('hidden');
    $('role-badge').textContent = 'GUEST';
    $('tenant-subtitle').textContent = 'One Spark V5 · Cloud-Native Multi-Tenant Knowledge Graph & OAuth MCP';
    ['kpi-docs', 'kpi-graph', 'kpi-users', 'kpi-audit'].forEach(function (id) { $(id).textContent = '0'; });
    ['docs-tbody', 'conn-tbody', 'users-tbody', 'admin-orgs-tbody', 'onboarding-steps', 'graph-svg'].forEach(function (id) { clear($(id)); });
    $('ask-output').textContent = 'Ask a question to see grounded citations from your organization\'s memory.';
    $('conv-list').textContent = 'No conversations recorded yet.';
    $('graph-inspector').textContent = 'Select a node in the graph to inspect extracted relations and supporting documents.';
    $('graph-doc-preview').textContent = 'Click a node linked to a document to load its verified source text and SHA-256 integrity status.';
    $('audit-output').textContent = 'No audit records loaded yet.';
    activateTab('pane-search');
    showBanner('ok', 'Signed out cleanly — all session data purged from DOM.');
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
    await refreshWorkspace();
  });

  $('invite-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/tenant/users', {
      full_name: $('inv-name').value, email: $('inv-email').value, role: $('inv-role').value, password: $('inv-pw').value
    });
    showBanner(r.ok ? 'ok' : 'err', r.ok ? 'Invited ' + r.data.email + ' (' + r.data.role + ')' : ((r.data && r.data.detail) || 'Invite failed'));
    if (r.ok) await refreshWorkspace();
  });

  $('mint-mcp-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/auth/mcp-token', { ttl_seconds: 3600 });
    if (!r.ok) { showBanner('err', 'Token mint failed: ' + ((r.data && r.data.detail) || r.status)); return; }
    $('mcp-output').textContent = 'Scoped OAuth MCP token issued (read-only, brain:read, expires ' + r.data.expires_at + ').\nKeep this token private in your ChatGPT connector settings.';
    await refreshWorkspace();
  });

  $('export-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/tenant/export');
    if (!r.ok) { showBanner('err', 'Export failed: ' + ((r.data && r.data.detail) || r.status)); return; }
    $('audit-output').textContent = 'Verified tenant backup exported.\nDocuments: ' + r.data.documents.length + '\nBundle SHA-256: ' + r.data.bundle_sha256;
    await refreshWorkspace();
  });

  $('sup-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/tenant/support', {
      subject: $('sup-subj').value, severity: $('sup-sev').value, message: $('sup-msg').value
    });
    showBanner(r.ok ? 'ok' : 'err', r.ok ? 'Support ticket created: ' + r.data.ticket_id : 'Support ticket failed');
  });

  $('admin-snap-btn').addEventListener('click', async function () {
    var r = await api('POST', '/api/admin/backup/snapshot');
    showBanner(r.ok ? 'ok' : 'err', r.ok ? 'Snapshot created: ' + r.data.backup_file + ' (sha256 ' + r.data.sha256.slice(0, 12) + '...)' : 'Snapshot failed');
    if (r.ok) await refreshWorkspace();
  });
})();
