export type HighlightNode =
  | { type: 'text'; text: string }
  | { type: 'strong'; children: HighlightNode[] }
  | { type: 'em'; children: HighlightNode[] }
  | { type: 'code'; children: HighlightNode[] }
  | { type: 'a'; href: string; children: HighlightNode[] };

type ContainerNode = Exclude<HighlightNode, { type: 'text' }>;

const NAMED_ENTITIES: Record<string, string> = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: '\u00a0',
};

function decodeEntities(text: string): string {
  return text.replace(/&(#x[0-9a-fA-F]+|#\d+|[a-zA-Z]+);/g, (match, entity: string) => {
    if (entity.startsWith('#x') || entity.startsWith('#X')) {
      const code = Number.parseInt(entity.slice(2), 16);
      if (code > 0 && code <= 0x10ffff && (code < 0xd800 || code > 0xdfff)) {
        return String.fromCodePoint(code);
      }
      return match;
    }
    if (entity.startsWith('#')) {
      const code = Number.parseInt(entity.slice(1), 10);
      if (code > 0 && code <= 0x10ffff && (code < 0xd800 || code > 0xdfff)) {
        return String.fromCodePoint(code);
      }
      return match;
    }
    return NAMED_ENTITIES[entity] ?? match;
  });
}

export function isSafeHref(href: string): boolean {
  if (!href || /[\s\u0000-\u001f\u007f]/.test(href)) {
    return false;
  }
  if (href === '/rnd' || href.startsWith('/rnd/')) {
    return true;
  }
  if (href.startsWith('https://')) {
    try {
      const parsed = new URL(href);
      return parsed.protocol === 'https:';
    } catch {
      return false;
    }
  }
  return false;
}

function pushText(target: HighlightNode[], rawText: string, decode = true): void {
  if (!rawText) return;
  const text = decode ? decodeEntities(rawText) : rawText;
  if (!text) return;
  const last = target[target.length - 1];
  if (last && last.type === 'text') {
    last.text += text;
  } else {
    target.push({ type: 'text', text });
  }
}

/**
 * Parse a watch highlight string into a safe inline AST.
 * Only <strong>, <em>, <code>, and <a href="https://...|/rnd/..."> are recognized as elements;
 * all other markup is preserved as escaped plain text.
 */
export function parseHighlight(input: string): HighlightNode[] {
  const root: HighlightNode[] = [];
  const stack: ContainerNode[] = [];
  const currentChildren = (): HighlightNode[] =>
    stack.length > 0 ? stack[stack.length - 1].children : root;

  let pos = 0;
  while (pos < input.length) {
    const lt = input.indexOf('<', pos);
    if (lt === -1) {
      pushText(currentChildren(), input.slice(pos));
      break;
    }
    if (lt > pos) {
      pushText(currentChildren(), input.slice(pos, lt));
    }

    const gt = input.indexOf('>', lt + 1);
    if (gt === -1) {
      pushText(currentChildren(), input.slice(lt));
      break;
    }

    const rawTag = input.slice(lt + 1, gt);
    const closeMatch = /^\s*\/\s*(strong|em|code|a)\s*$/i.exec(rawTag);
    if (closeMatch) {
      const tag = closeMatch[1].toLowerCase();
      let foundIndex = -1;
      for (let i = stack.length - 1; i >= 0; i--) {
        if (stack[i].type === tag) {
          foundIndex = i;
          break;
        }
      }
      if (foundIndex !== -1) {
        stack.length = foundIndex;
        pos = gt + 1;
        continue;
      }
      pushText(currentChildren(), '<', false);
      pos = lt + 1;
      continue;
    }

    const simpleOpen = /^\s*(strong|em|code)\s*$/i.exec(rawTag);
    if (simpleOpen) {
      const tag = simpleOpen[1].toLowerCase() as 'strong' | 'em' | 'code';
      const node: ContainerNode = { type: tag, children: [] };
      currentChildren().push(node);
      stack.push(node);
      pos = gt + 1;
      continue;
    }

    const linkOpen = /^\s*a\s+href=(?:"([^"]*)"|'([^']*)')\s*$/i.exec(rawTag);
    if (linkOpen && !stack.some((node) => node.type === 'a')) {
      const href = decodeEntities(linkOpen[1] ?? linkOpen[2] ?? '').trim();
      if (isSafeHref(href)) {
        const node: ContainerNode = { type: 'a', href, children: [] };
        currentChildren().push(node);
        stack.push(node);
        pos = gt + 1;
        continue;
      }
    }

    pushText(currentChildren(), '<', false);
    pos = lt + 1;
  }

  return root;
}
