(() => {
  const MAX_NESTING = 8;

  function safeUrl(value, isImage) {
    const candidate = value.trim().replace(/^<|>$/g, "");
    if (
      isImage
      && /^data:image\/(?:png|jpe?g|gif|webp|avif);base64,[a-z0-9+/=\s]+$/i.test(candidate)
    ) {
      return candidate.replace(/\s+/g, "");
    }

    try {
      const url = new URL(candidate, window.location.href);
      const allowedProtocols = isImage
        ? ["http:", "https:"]
        : ["http:", "https:", "mailto:"];
      return allowedProtocols.includes(url.protocol) && !url.username && !url.password
        ? url.href
        : null;
    } catch {
      return null;
    }
  }

  function inlineTokens() {
    return [
      {
        type: "code",
        pattern: /^(`+)([^`]+?)\1(?!`)/,
      },
      {
        type: "image",
        pattern: /^!\[([^\]]*)\]\((<[^>]+>|[^)\s]+)(?:\s+["']([^"']*)["'])?\)/,
      },
      {
        type: "link",
        pattern: /^\[([^\]]+)\]\((<[^>]+>|[^)\s]+)(?:\s+["']([^"']*)["'])?\)/,
      },
      {
        type: "strong",
        pattern: /^\*\*(.+?)\*\*|^__(.+?)__/,
      },
      {
        type: "strike",
        pattern: /^~~(.+?)~~/,
      },
      {
        type: "emphasis",
        pattern: /^\*([^*\n]+)\*|^_([^_\n]+)_/,
      },
    ];
  }

  function appendInlineToken(fragment, token, match, depth) {
    const label = match[1] || match[2] || "";
    if (token.type === "code") {
      const code = document.createElement("code");
      code.className = "inline-code";
      code.textContent = match[2];
      fragment.append(code);
      return;
    }
    if (token.type === "image") {
      const source = safeUrl(match[2].replace(/^<|>$/g, ""), true);
      if (!source) {
        fragment.append(document.createTextNode(match[0]));
        return;
      }
      const image = document.createElement("img");
      image.className = "markdown-image";
      image.alt = match[1];
      image.src = source;
      image.loading = "lazy";
      image.decoding = "async";
      image.referrerPolicy = "no-referrer";
      if (match[3]) image.title = match[3];
      fragment.append(image);
      return;
    }
    if (token.type === "link") {
      const destination = safeUrl(match[2].replace(/^<|>$/g, ""), false);
      if (!destination) {
        fragment.append(document.createTextNode(match[0]));
        return;
      }
      const link = document.createElement("a");
      link.href = destination;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      if (match[3]) link.title = match[3];
      link.append(renderInline(match[1], depth + 1));
      fragment.append(link);
      return;
    }

    const elementName = {
      strong: "strong",
      strike: "del",
      emphasis: "em",
    }[token.type];
    const element = document.createElement(elementName);
    element.append(renderInline(label, depth + 1));
    fragment.append(element);
  }

  function renderInline(source, depth = 0) {
    const fragment = document.createDocumentFragment();
    if (depth > MAX_NESTING) {
      fragment.append(document.createTextNode(source));
      return fragment;
    }

    const tokens = inlineTokens();
    let plainText = "";
    let index = 0;
    const flushText = () => {
      if (plainText) fragment.append(document.createTextNode(plainText));
      plainText = "";
    };

    while (index < source.length) {
      if (source[index] === "\n") {
        flushText();
        fragment.append(document.createElement("br"));
        index += 1;
        continue;
      }
      const remaining = source.slice(index);
      const token = tokens.find((candidate) => candidate.pattern.test(remaining));
      if (!token) {
        plainText += source[index];
        index += 1;
        continue;
      }
      token.pattern.lastIndex = 0;
      const match = token.pattern.exec(remaining);
      if (!match) {
        plainText += source[index];
        index += 1;
        continue;
      }
      flushText();
      appendInlineToken(fragment, token, match, depth);
      index += match[0].length;
    }
    flushText();
    return fragment;
  }

  function splitTableRow(line) {
    const cells = [];
    let cell = "";
    const source = line.trim().replace(/^\|/, "").replace(/\|$/, "");
    for (let index = 0; index < source.length; index += 1) {
      const character = source[index];
      if (character === "\\" && source[index + 1] === "|") {
        cell += "|";
        index += 1;
      } else if (character === "|") {
        cells.push(cell.trim());
        cell = "";
      } else {
        cell += character;
      }
    }
    cells.push(cell.trim());
    return cells;
  }

  function tableAlignments(line) {
    if (!line.includes("|")) return null;
    const cells = splitTableRow(line);
    if (!cells.length || !cells.every((cell) => /^:?-{3,}:?$/.test(cell))) {
      return null;
    }
    return cells.map((cell) => (
      cell.startsWith(":")
        ? (cell.endsWith(":") ? "center" : "left")
        : (cell.endsWith(":") ? "right" : "")
    ));
  }

  function isFence(line) {
    return line.trim().match(/^(`{3,}|~{3,})(.*)$/);
  }

  function isClosingFence(line, fence) {
    const trimmed = line.trim();
    return trimmed.length >= fence.length
      && [...trimmed].every((character) => character === fence[0]);
  }

  function isBlockStart(lines, index) {
    const line = lines[index];
    return /^\s{0,3}#{1,6}\s+/.test(line)
      || /^\s*>/.test(line)
      || /^\s*(?:[-*+]|\d+[.)])\s+/.test(line)
      || /^\s*(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$/.test(line)
      || Boolean(isFence(line))
      || Boolean(index + 1 < lines.length && tableAlignments(lines[index + 1])
        && line.includes("|"));
  }

  function appendTable(lines, start, fragment) {
    const headerCells = splitTableRow(lines[start]);
    const alignments = tableAlignments(lines[start + 1]);
    const wrapper = document.createElement("div");
    wrapper.className = "markdown-table-wrap";
    const table = document.createElement("table");
    const head = document.createElement("thead");
    const headerRow = document.createElement("tr");
    headerCells.forEach((value, index) => {
      const cell = document.createElement("th");
      cell.scope = "col";
      if (alignments[index]) cell.classList.add(`align-${alignments[index]}`);
      cell.append(renderInline(value));
      headerRow.append(cell);
    });
    head.append(headerRow);
    table.append(head);

    const body = document.createElement("tbody");
    let index = start + 2;
    while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
      const row = document.createElement("tr");
      splitTableRow(lines[index]).forEach((value, cellIndex) => {
        const cell = document.createElement("td");
        if (alignments[cellIndex]) cell.classList.add(`align-${alignments[cellIndex]}`);
        cell.append(renderInline(value));
        row.append(cell);
      });
      body.append(row);
      index += 1;
    }
    table.append(body);
    wrapper.append(table);
    fragment.append(wrapper);
    return index;
  }

  function renderMarkdown(markdown, depth = 0) {
    const fragment = document.createDocumentFragment();
    const lines = String(markdown).replace(/\r\n?/g, "\n").split("\n");
    let index = 0;

    while (index < lines.length) {
      const line = lines[index];
      if (!line.trim()) {
        index += 1;
        continue;
      }

      const fenceMatch = isFence(line);
      if (fenceMatch) {
        const fence = fenceMatch[1];
        const language = fenceMatch[2].trim().split(/\s+/, 1)[0];
        const codeLines = [];
        index += 1;
        while (index < lines.length && !isClosingFence(lines[index], fence)) {
          codeLines.push(lines[index]);
          index += 1;
        }
        if (index < lines.length) index += 1;
        const pre = document.createElement("pre");
        const code = document.createElement("code");
        if (/^[a-z0-9_+-]+$/i.test(language)) {
          code.className = `language-${language}`;
        }
        code.textContent = codeLines.join("\n");
        pre.append(code);
        fragment.append(pre);
        continue;
      }

      const heading = line.match(/^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$/);
      if (heading) {
        const element = document.createElement(`h${heading[1].length}`);
        element.append(renderInline(heading[2]));
        fragment.append(element);
        index += 1;
        continue;
      }

      if (/^\s*(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$/.test(line)) {
        fragment.append(document.createElement("hr"));
        index += 1;
        continue;
      }

      if (index + 1 < lines.length && line.includes("|") && tableAlignments(lines[index + 1])) {
        index = appendTable(lines, index, fragment);
        continue;
      }

      if (/^\s*>/.test(line)) {
        const quoteLines = [];
        while (index < lines.length && /^\s*>/.test(lines[index])) {
          quoteLines.push(lines[index].replace(/^\s*>\s?/, ""));
          index += 1;
        }
        const quote = document.createElement("blockquote");
        if (depth < MAX_NESTING) {
          quote.append(renderMarkdown(quoteLines.join("\n"), depth + 1));
        } else {
          quote.textContent = quoteLines.join("\n");
        }
        fragment.append(quote);
        continue;
      }

      const listItem = line.match(/^\s*((?:[-*+])|(?:\d+[.)]))\s+(.+)$/);
      if (listItem) {
        const ordered = /^\d/.test(listItem[1]);
        const list = document.createElement(ordered ? "ol" : "ul");
        while (index < lines.length) {
          const current = lines[index].match(/^\s*((?:[-*+])|(?:\d+[.)]))\s+(.+)$/);
          if (!current || /^\d/.test(current[1]) !== ordered) break;
          const item = document.createElement("li");
          item.append(renderInline(current[2]));
          list.append(item);
          index += 1;
        }
        fragment.append(list);
        continue;
      }

      const paragraphLines = [];
      while (index < lines.length && lines[index].trim() && !isBlockStart(lines, index)) {
        paragraphLines.push(lines[index]);
        index += 1;
      }
      if (!paragraphLines.length) {
        paragraphLines.push(lines[index]);
        index += 1;
      }
      const paragraph = document.createElement("p");
      paragraph.append(renderInline(paragraphLines.join("\n")));
      fragment.append(paragraph);
    }

    return fragment;
  }

  window.GaiaMarkdown = { render: renderMarkdown };
})();
