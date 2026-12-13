// The admin menu (CO28): groups and pages come from menu.json; a route is the hash `#/<group>/<page>`.
export async function loadMenu() {
  const response = await fetch('/menu.json');
  if (!response.ok) throw new Error('menu.json not available');
  const groups = (await response.json()).groups;
  if (!Array.isArray(groups) || !groups.length) throw new Error('menu.json has no groups');
  return groups;
}

// Pages a caller may see: "API access" is hidden for Family (CO28).
export function visibleGroups(groups, role) {
  return groups.map(group => ({ ...group, pages: group.pages.filter(page => !page.admin || role === 'admin') }))
    .filter(group => group.pages.length);
}

// The group and page a hash names; anything unknown falls back to the Preview, the screen the app opens on.
export function resolve(groups, hash) {
  const [groupId, pageId] = String(hash || '').replace(/^#\/?/, '').split('/');
  const start = groups.find(item => item.id === 'plan' && item.pages.some(p => p.id === 'preview'));
  const group = groups.find(item => item.id === groupId) || start || groups[0];
  const page = group.pages.find(item => item.id === pageId)
    || (group === start && !groupId ? group.pages.find(p => p.id === 'preview') : null) || group.pages[0];
  return { group, page };
}

export const route = (group, page) => `#/${group.id}/${page.id}`;
