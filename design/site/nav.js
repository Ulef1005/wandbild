// Links the menu of the admin frames AD01 to AD22 on the public site; scripts/build_site.py adds it to every admin frame.
(() => {
  const GO = {"Plan":"13-admin-slot-plan","Art":"14-admin-vault","Setup":"22-admin-start","Start":"22-admin-start","People":"27-admin-people","Settings":"30-admin-settings","API access":"32-admin-api-access","Look":"17-admin-templates","Data":"18-admin-plugins","Templates":"17-admin-templates","Plug-ins":"18-admin-plugins","Slot plan":"13-admin-slot-plan","Vault":"14-admin-vault","Displays":"16-admin-displays","Edit":"15-admin-picture","Back to the vault":"14-admin-vault"};
  const WF = {"Day types":"wf07-day-types","Preview":"wf09-preview","Import":"wf15-art-import","Review":"wf05-art-review","Selection":"wf10-art-selection","Tags":"wf12-tags","Art settings":"wf08-art-settings","Relevance":"wf02-relevance"};
  const page = location.pathname.split('/').pop(), theme = page.startsWith('dark') ? 'dark' : 'light', wide = page.includes('-1440');
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  document.addEventListener('click', e => {
    const b = e.target.closest('button,a'); if (!b) return;
    const t = (b.textContent || '').trim();
    if (t === 'Edit' && !location.pathname.includes('14-admin-vault')) return;
    if (t === 'Start' && !b.closest('.ad-sub')) return; // a step's Start button on Getting started, not the Setup tab
    if (own(GO, t)) { e.preventDefault(); location.href = '../' + GO[t] + '/' + theme + (wide ? '-1440' : '') + '.html'; }
    else if (own(WF, t)) { e.preventDefault(); location.href = '../../site/wireframes.html#' + WF[t]; }
  });
  const a = document.createElement('a');
  a.href = '../../site/index.html'; a.textContent = 'All screens';
  a.style.cssText = 'position:fixed;right:12px;bottom:12px;z-index:9;background:#1E2233;color:#fff;padding:12px 14px;font:600 14px/1 sans-serif;text-decoration:none';
  document.body.append(a);
})();
