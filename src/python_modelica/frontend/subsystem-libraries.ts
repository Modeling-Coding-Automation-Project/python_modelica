import { Block, Diagram, pinDomain, RootDiagram, Terminal, uniqueId, walk } from './model.js';

// Match libraries.py. Only the lookup key is normalized, so the field and
// the project JSON keep the relative path as entered.
export function libraryKey(path = '') {
  return path.replaceAll('\\', '/').replace(/^\.\//, '');
}

export function validLibraryPath(path: string) {
  const device = /^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]) *(?:\.|$)/i;
  return libraryKey(path).split('/').every(part => part && !/[ .]$/.test(part)
    && !/[<>:"|?*\x00-\x1f\ud800-\udfff]/u.test(part) && !device.test(part)
    && part.toLowerCase() !== '__pycache__');
}

// Give every occurrence independent node IDs. Preserve known correspondences so
// connections to the instance and the selection inside it remain valid.
export function copyDiagram(source: Diagram, ids = new Map<string, string>()): Diagram {
  function id(key: string) {
    if (!ids.has(key)) ids.set(key, uniqueId());
    return ids.get(key)!;
  }
  const subsystems = new Set(source.blocks.filter(b => b.diagram).map(b => b.id));
  const endpoint = (t: Terminal) => ({ block: id(t.block), pin: subsystems.has(t.block) ? id(t.pin) : t.pin });
  return {
    version: 1,
    blocks: source.blocks.map(b => {
      const copy = { ...b, id: id(b.id) };
      if (b.diagram) copy.diagram = copyDiagram(b.diagram, ids);
      return copy;
    }),
    connections: source.connections.map(w => ({ ...w, id: id(w.id), from: endpoint(w.from), to: endpoint(w.to) })),
  };
}

export function linkDiagram(block: Block, source: Diagram, parent: Diagram) {
  const ids = new Map<string, string>();
  for (const port of block.diagram!.blocks) {
    if (port.type !== 'Port') continue;
    const match = source.blocks.find(b => b.type === 'Port' && b.name === port.name && b.domain === port.domain);
    if (match) ids.set(match.id, port.id);
    else if (parent.connections.some(w => [w.from, w.to].some(t => t.block === block.id && t.pin === port.id))) {
      return undefined;
    }
  }
  return copyDiagram(source, ids);
}

// A clipboard snapshot or detached file may refer to definitions that have
// since changed in the editor. Only update the newly imported copy.
export function refreshReferences(copy: Diagram, project: RootDiagram): boolean {
  const active = new Map<string, Diagram>();
  for (const { block } of walk(project)) if (block.library) active.set(libraryKey(block.library), block.diagram!);
  function refresh(level: Diagram): boolean {
    for (const block of level.blocks) {
      if (!block.diagram) continue;
      const current = block.library && active.get(libraryKey(block.library));
      if (current) {
        const child = linkDiagram(block, current, level);
        if (!child) return false;
        block.diagram = child;
      } else if (!refresh(block.diagram)) return false;
    }
    return true;
  }
  return refresh(copy);
}

// All copies have the same ordered graph before an edit. Pair the old IDs
// before copying additions, removals and renames to the other instances.
function correspondences(source: Diagram, target: Diagram, ids = new Map<string, string>()) {
  source.blocks.forEach((block, i) => {
    const other = target.blocks[i];
    ids.set(block.id, other.id);
    if (block.diagram) correspondences(block.diagram, other.diagram!, ids);
  });
  source.connections.forEach((wire, i) => ids.set(wire.id, target.connections[i].id));
  return ids;
}

export function syncLibraries(previous: RootDiagram, next: RootDiagram): RootDiagram | undefined {
  const originals = new Map<string, Block>();
  for (const { block } of walk(previous)) if (block.library) originals.set(block.id, block);
  const edits = new Map<string, { before: Diagram; after: Diagram }>();
  for (const { block, path } of walk(next)) {
    if (!block.library) continue;
    const key = libraryKey(block.library);
    if (path.some(b => libraryKey(b.library) === key)) return undefined;
    const old = originals.get(block.id);
    // Binding a port can traverse multiple branches, including unaffected copies.
    if (old && libraryKey(old.library) === key && old.diagram !== block.diagram
        && JSON.stringify(old.diagram) !== JSON.stringify(block.diagram)) {
      edits.set(key, { before: old.diagram!, after: block.diagram! });
    }
  }
  if (!edits.size) return next;

  let compatible = true;
  function sync<T extends Diagram>(level: T): T {
    const changed = new Map<string, Block>();
    const blocks = level.blocks.map(block => {
      if (!block.diagram) return block;
      const key = libraryKey(block.library);
      const edit = key && edits.get(key);
      const old = originals.get(block.id);
      const diagram = edit && old && libraryKey(old.library) === key && block.diagram !== edit.after
        ? copyDiagram(edit.after, correspondences(edit.before, old.diagram!)) : block.diagram;
      const child = sync(diagram);
      if (child === block.diagram) return block;
      const updated = { ...block, diagram: child };
      changed.set(block.id, updated);
      return updated;
    });
    if (!changed.size) return level;
    const connected = (end: Terminal) => !changed.has(end.block)
      || changed.get(end.block)!.diagram!.blocks.some(b => b.type === 'Port' && b.id === end.pin);
    const connections = level.connections.filter(w => connected(w.from) && connected(w.to));
    const domain = (t: Terminal) => pinDomain(blocks.find(b => b.id === t.block)!, t.pin);
    for (const w of connections) {
      if ((changed.has(w.from.block) || changed.has(w.to.block)) && domain(w.from) !== domain(w.to)) compatible = false;
    }
    return { ...level, blocks, connections };
  }
  const result = sync(next);
  return compatible ? result : undefined;
}
