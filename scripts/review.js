// 切换时以正在读的段落或原版页为锚。稿件文字从不作为脚本解析。
(() => {
  const items = () => Array.from(document.querySelectorAll('[data-key], #typeset .page-wrap'))
    .filter(el => el.getClientRects().length);
  document.querySelectorAll('[data-proof]').forEach(sheet => {
    Array.from(sheet.children).forEach((page,i)=>{page.dataset.key=i+1});
  });
  const top = () => document.querySelector('header').offsetHeight + 18;
  let anchor;
  function remember() {
    const list = items();
    const unit = list.find(el => Math.abs(el.getBoundingClientRect().top - top()) < 12)
      || list.find(el => el.getBoundingClientRect().bottom > top());
    anchor = scrollY > 2 && unit && [unit.dataset.key, unit.getBoundingClientRect().top];
  }
  const jump = document.querySelector('.jump');
  const position = document.getElementById('position');
  const native = document.body.classList.contains('native');
  const buttons = jump.querySelectorAll('button');
  let targets = [], current = 0, scrollAt = 0;
  // 工具栏会收走焦点。在正文里先记住点击或选区，只供下次跳转使用。
  let origin;
  function startHere(paper, point) {
    if (native || jump.hidden || !paper || !targets.length) return;
    origin = {paper, ...point};
    targets[current].nodes.forEach(el => el.classList.remove('current'));
    const label = point.range && !point.range.collapsed ? '从选区' : '从此处';
    const text = label + ' / 共 ' + targets.length + ' 处';
    if (position.textContent !== text) position.textContent = text;
  }
  document.querySelector('main').addEventListener('click', event => {
    const s = getSelection();
    if (event.button || !s?.isCollapsed ||
        event.target.closest('[data-edit]:not(.accepted),img.graphic-preview')) return;
    // 字行留白也会命中正文。优先用浏览器给出的插入点，页边空白才依赖坐标。
    const range = event.target.closest('.unit')?.contains(s.anchorNode) &&
      s.anchorNode?.nodeType === Node.TEXT_NODE ? s.getRangeAt(0).cloneRange() : null;
    startHere(event.target.closest('.paper'), {range, x:event.pageX, y:event.pageY});
  });
  document.addEventListener('selectionchange', () => {
    const s = getSelection();
    if (!s?.rangeCount || s.isCollapsed) return;
    const range = s.getRangeAt(0);
    const root = range.commonAncestorContainer;
    const paper = (root.nodeType === Node.ELEMENT_NODE ? root : root.parentElement)?.closest('.paper');
    startHere(paper, {range:range.cloneRange()});
  });

  function adjacent(step) {
    const {paper, range, x, y} = origin;
    const down = step > 0;
    const rects = range?.getClientRects();
    const edge = rects?.[down ? rects.length - 1 : 0];
    const px = edge ? (down ? edge.right : edge.left) : x - scrollX;
    const py = edge ? (edge.top + edge.bottom) / 2 : y - scrollY;
    let best;
    targets.forEach(({nodes}, i) => {
      // 两栏语序可能相反。只在本栏缺少该项时参考另一栏。
      const local = nodes.filter(el => paper.contains(el));
      if (range && local.some(el => range.intersectsNode(el))) return;
      for (const el of local.length ? local : nodes) {
        if (range && local.length && range.comparePoint(el, 0) !== step) continue;
        for (const box of el.getClientRects()) {
          const dy = step * (down ? box.top - py : box.bottom - py);
          const dx = step * (down ? box.left - px : box.right - px);
          const row = Math.max(0, dy);
          if (!range || !local.length) {
            if (down ? box.bottom < py : box.top > py) continue;
            if (!row && dx < 0) continue;
          }
          if (!best || row < best.row || (row === best.row && dx < best.dx))
            best = {i, el, row, dx};
        }
      }
    });
    return best;
  }

  function select(i, mark = true) {
    origin = null;
    targets[current]?.nodes.forEach(el => el.classList.remove('current'));
    current = i;
    const count = targets.length, unit = native ? '页' : '处';
    const text = '第 ' + (count ? i + 1 : 0) + ' ' + unit + ' / 共 ' + count + ' ' + unit;
    if (position.textContent !== text) position.textContent = text;
    if (mark && !native) targets[i]?.nodes.forEach(el => el.classList.add('current'));
    scrollAt = scrollY;
  }
  function update() {
    origin = null;
    const previous = targets[current];
    const marked = previous?.nodes.some(el => el.classList.contains('current'));
    previous?.nodes.forEach(el => el.classList.remove('current'));
    jump.hidden = !native && !document.querySelector('#inline:checked,#block:checked');
    if (jump.hidden) return;
    targets = [];
    // 按正文和段内词序导航。同一次替换在两个视图中都只占一处。
    const units = items();
    if (matchMedia('(min-width:901px)').matches)
      units.sort((a,b) => Number(a.dataset.key) - Number(b.dataset.key));
    const groups = new Map();
    for (const u of units) {
      if (native) {
        targets.push({id:u.dataset.key, nodes:[u]});
        continue;
      }
      for (const node of u.querySelectorAll('[data-edit]:not(.accepted)')) {
        const id = node.dataset.group;
        if (!groups.has(id)) groups.set(id, []);
        if (node.getClientRects().length) groups.get(id).push(node);
      }
    }
    for (const [id,nodes] of groups) if (nodes.length) targets.push({id,nodes});
    buttons.forEach(button => button.disabled = targets.length === 0);
    jump.hidden = native && targets.length < 2;
    let i = targets.findIndex(t => t.id === previous?.id);
    if (i < 0) i = Math.min(current, targets.length - 1);
    select(Math.max(i, 0), marked);
  }
  document.getElementById('toc').addEventListener('click', event => {
    if (origin && event.target.closest('.toc-item')) select(current, false);
  });
  document.addEventListener('reviewfocus', event => {
    const i = targets.findIndex(t => t.id === event.detail);
    if (i >= 0) select(i);
  });
  window.addEventListener('scroll', () => {
    if (origin || jump.hidden || !targets.length || scrollY === scrollAt) return;
    const edge = top();
    const i = targets.findIndex(t => t.nodes[0].getBoundingClientRect().bottom > edge);
    select(i < 0 ? targets.length - 1 : i, false);
  }, {passive:true});
  matchMedia('(min-width:901px)').addEventListener('change', update);
  document.addEventListener('reviewupdate', update);
  document.querySelector('header').addEventListener('pointerdown', remember);
  document.querySelector('header').addEventListener('keydown', remember);
  document.addEventListener('change', () => {
    if (!anchor) return;
    const list = items();
    const el = list.find(e => e.dataset.key === anchor[0]) ||
      list.find(e => Number(e.dataset.key) > Number(anchor[0])) || list.at(-1);
    if (el) scrollBy(0, el.getBoundingClientRect().top - anchor[1]);
    anchor = null;
  });
  for (const dir of ['prev', 'next']) {
    document.getElementById(dir).onclick = () => {
      if (!targets.length) return;
      const step = dir === 'next' ? 1 : -1;
      const nearby = origin && adjacent(step);
      const i = nearby?.i ?? (origin ? (step > 0 ? 0 : targets.length - 1)
                                    : (current + step + targets.length) % targets.length);
      const el = nearby?.el ?? targets[i].nodes[0];
      if (native) scrollBy(0, el.getBoundingClientRect().top - top());
      else el.scrollIntoView({block:'center', behavior:'instant'});
      select(i);
    };
  }
  update();

  // 浏览器会把两篇长文独立分页。打印双语稿时让一对自然段共同参与分页。
  const spread = document.querySelector('.reflow .spread');
  if (!spread) return;
  const papers = Array.from(spread.children);
  let pairs = [];
  window.addEventListener('beforeprint', () => {
    if (!document.querySelector('#both')?.checked || pairs.length || document.body.classList.contains('original-pages')) return;
    const texts = papers.map(p => Array.from(p.children));
    pairs = texts[0].map((_, i) => {
      const pair = document.createElement('div');
      pair.className = 'print-pair';
      for (let j=0; j<2; ++j) {
        const unit = texts[j][i];
        const col = papers[j].cloneNode(false);
        if (i && unit.matches('.text') && texts[j][i-1].matches('.text'))
          col.classList.add('continuation');
        col.append(unit);
        pair.append(col);
      }
      return pair;
    });
    spread.replaceChildren(...pairs);
    spread.classList.add('paginated');
  });
  window.addEventListener('afterprint', () => {
    if (!pairs.length) return;
    for (const pair of pairs)
      papers.forEach((paper, j) => paper.append(pair.children[j].firstChild));
    spread.replaceChildren(...papers);
    spread.classList.remove('paginated');
    pairs = [];
  });
})();
