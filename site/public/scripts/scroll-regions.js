// Progressive enhancement: make overflowing chart/diagram wrappers and Markdown
// tables keyboard-focusable horizontal scroll regions (WCAG 2.1.1 / WebKit).
(() => {
  const MAX_LABEL_LENGTH = 120;

  function truncate(text) {
    const clean = text.replace(/\s+/g, ' ').trim();
    if (clean.length <= MAX_LABEL_LENGTH) return clean;
    return `${clean.slice(0, MAX_LABEL_LENGTH - 1).trimEnd()}…`;
  }

  function getMediaLabel(container) {
    const img = container.querySelector('img[src*="/charts/"], img[src*="/handbook/visuals/"]');
    const src = img ? img.getAttribute('src') || '' : '';
    const kind = src.includes('/handbook/visuals/') ? 'diagram' : 'chart';
    const alt = img ? truncate(img.getAttribute('alt') || '') : '';
    return alt ? `Scrollable ${kind}: ${alt}` : `Scrollable ${kind}`;
  }

  function getTableLabel(table) {
    const caption = table.querySelector('caption');
    const text = caption ? truncate(caption.textContent || '') : '';
    return text ? `Scrollable table: ${text}` : 'Scrollable data table';
  }

  function collectTargets(root) {
    const targets = new Map();

    const imgs = root.querySelectorAll('img[src*="/charts/"], img[src*="/handbook/visuals/"]');
    for (const img of imgs) {
      const parent = img.parentElement;
      if (parent && parent.tagName === 'P' && !parent.closest('.not-content')) {
        if (!targets.has(parent)) {
          targets.set(parent, () => getMediaLabel(parent));
        }
      }
    }

    const tables = root.querySelectorAll('table');
    for (const table of tables) {
      if (!table.closest('.not-content') && !targets.has(table)) {
        targets.set(table, () => getTableLabel(table));
      }
    }

    return targets;
  }

  function updateScrollRegions() {
    const root = document.querySelector('.sl-markdown-content');
    if (!root) return;

    const targets = collectTargets(root);
    for (const [el, getLabel] of targets) {
      const isManaged = el.getAttribute('data-scroll-region') === 'auto';
      const isOverflowing = el.scrollWidth > el.clientWidth + 1;

      if (isOverflowing) {
        if (!isManaged && (el.hasAttribute('tabindex') || el.hasAttribute('role'))) {
          continue;
        }
        el.setAttribute('data-scroll-region', 'auto');
        el.setAttribute('tabindex', '0');
        el.setAttribute('role', 'region');
        el.setAttribute('aria-label', getLabel());
      } else if (isManaged) {
        el.removeAttribute('data-scroll-region');
        el.removeAttribute('tabindex');
        el.removeAttribute('role');
        el.removeAttribute('aria-label');
      }
    }
  }

  let rafId = 0;
  function scheduleUpdate() {
    if (rafId) return;
    rafId = requestAnimationFrame(() => {
      rafId = 0;
      updateScrollRegions();
    });
  }

  function bindMediaLoads() {
    const root = document.querySelector('.sl-markdown-content');
    if (!root) return;
    const imgs = root.querySelectorAll('img[src*="/charts/"], img[src*="/handbook/visuals/"]');
    for (const img of imgs) {
      if (!img.complete) {
        img.addEventListener('load', scheduleUpdate, { once: true });
      }
    }
  }

  function init() {
    updateScrollRegions();
    bindMediaLoads();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }

  window.addEventListener('resize', scheduleUpdate, { passive: true });
  document.addEventListener('astro:page-load', init);
})();
