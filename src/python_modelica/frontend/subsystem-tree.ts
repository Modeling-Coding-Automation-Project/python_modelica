// Each viewer receives qualified block names. Keep the original items for
// selection and data lookup, and group them by their enclosing subsystems.
export interface SubsystemNode<T> {
  path: string;
  items: T[];
  children: Map<string, SubsystemNode<T>>;
}

export function subsystemTree<T>(items: Iterable<T>, nameOf: (item: T) => string): SubsystemNode<T> {
  const root: SubsystemNode<T> = { path: '', items: [], children: new Map() };
  for (const item of items) {
    let node = root;
    for (const name of nameOf(item).split('.').slice(0, -1)) {
      let child = node.children.get(name);
      if (!child) {
        const path = node.path ? node.path + '.' + name : name;
        child = { path, items: [], children: new Map() };
        node.children.set(name, child);
      }
      node = child;
    }
    node.items.push(item);
  }
  return root;
}
