// The admin menu (CO28): groups and pages come from menu.json; a route is the hash `#/<group>/<page>`.
export async function loadMenu() {
  const response = await fetch('/menu.json');
  if (!response.ok) throw new Error('menu.json not available');
  return (await response.json()).groups;
}

// Pages a caller may see: "API access" is hidden for Family (CO28).
export function visibleGroups(groups, role) {
  return groups.map(group => ({ ...group, pages: group.pages.filter(page => !page.admin || role === 'admin') }));
}

// The group and page a hash names; anything unknown falls back to the first page of the first group.
export function resolve(groups, hash) {
  const [groupId, pageId] = String(hash || '').replace(/^#\/?/, '').split('/');
  const group = groups.find(item => item.id === groupId) || groups[0];
  const page = group.pages.find(item => item.id === pageId) || group.pages[0];
  return { group, page };
}

export const route = (group, page) => `#/${group.id}/${page.id}`;
