// The grey outline of a page while it loads. The page that is left and the page that opens draw the same one in the
// same place, so the person sees one outline that turns into the real page.
window.pageSkeleton = {
    kind(path) {
        return /^(\/[gs]\/\d+)?\/(merge|availability|unit\/.+)$|^\/hub\/side\/plan$|^\/hub\/group\/\d+(\/(mine|team))?$/.test(
            path,
        )
            ? 'grid'
            : /\/dashboard$|^\/hub\/$|^\/hub\/side\/hub$/.test(path)
              ? 'cards'
              : 'list';
    },
    make(kind) {
        const root = document.createElement('div'),
            add = (parent, cls, count = 1) => {
                let node;
                while (count--) {
                    node = document.createElement('i');
                    node.className = cls;
                    parent.append(node);
                }
                return node;
            };
        root.className = 'page-skeleton sk-' + kind;
        root.setAttribute('aria-hidden', 'true');
        // Both pages are at the same point of the shimmer.
        root.style.setProperty('--sk-delay', -(Date.now() % 1600) + 'ms');
        try {
            if (innerWidth > 768 && localStorage.getItem('planner.sidebar') === 'collapsed')
                root.style.left = 'var(--sidebar-collapsed)';
        } catch (_) {}
        const bar = add(root, 'sk-bar');
        add(bar, 'sk-pill', 3);
        if (kind === 'cards') {
            const cards = add(root, 'sk-cards');
            add(cards, 'sk-card', 6);
        } else {
            const table = add(root, 'sk-table');
            add(table, 'sk-row sk-head');
            for (let i = 0; i < 24; i++) {
                const row = add(table, 'sk-row');
                add(row, 'sk-name');
                add(row, 'sk-title');
                if (kind === 'grid') add(row, 'sk-cells');
            }
        }
        return root;
    },
};
