// Personal edits refer to the exact server row visible when they were made.
function editOverlay(base, edited) {
  const fields = {};
  for (const key of Object.keys(edited)) {
    if (JSON.stringify(base[key]) !== JSON.stringify(edited[key])) fields[key] = edited[key];
  }
  return {revision: base.server_revision, fields};
}
function withLocalEdits(base, overrides) {
  const rows = new Map(base.map(row => [row.id, row]));
  for (const [id, saved] of Object.entries(overrides)) {
    const server = rows.get(id);
    if (server) {
      if (saved?.revision && saved.revision === server.server_revision && saved.fields) {
        rows.set(id, {...server, ...saved.fields, id, server_revision: server.server_revision});
      }
    } else if (saved && !saved.revision && saved.id === id && id.startsWith('custom-')) {
      rows.set(id, saved);
    }
  }
  return [...rows.values()];
}
