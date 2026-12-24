// 切换时以正在读的段落或原版页为锚。稿件文字从不作为脚本解析。
(() => {
  const items = () => Array.from(document.querySelectorAll('[data-key]'))
    .filter(el => el.getClientRects().length);
  const top = () => document.querySelector('header').offsetHeight + 18;
  let anchor, last;
  function remember() {
    const list = items();
    const unit = list.find(el => Math.abs(el.getBoundingClientRect().top - top()) < 12)
      || list.find(el => el.getBoundingClientRect().bottom > top());
    anchor = scrollY > 2 && unit && [unit.dataset.key, unit.getBoundingClientRect().top];
  }
  const jump = document.querySelector('.jump');
  const targets = () => {
    const seen = new Set();
    return items().filter(el => {
      const key = el.dataset.key;
      if (seen.has(key) || el.matches('.same,.resolved')) return false;
      seen.add(key);
      return true;
    }).sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
  };
  function update() {
    last = null;
    jump.hidden = targets().length < (document.body.classList.contains('native') ? 2 : 1);
  }
  document.addEventListener('reviewupdate', update);
  document.querySelector('header').addEventListener('pointerdown', remember);
  document.querySelector('header').addEventListener('keydown', remember);
  document.addEventListener('change', () => {
    update();
    if (!anchor) return;
    const list = items();
    const el = list.find(e => e.dataset.key === anchor[0]) ||
      list.find(e => Number(e.dataset.key) > Number(anchor[0])) || list.at(-1);
    if (el) scrollBy(0, el.getBoundingClientRect().top - anchor[1]);
    anchor = null;
  });
  for (const dir of ['prev', 'next']) {
    document.getElementById(dir).onclick = () => {
      const list = targets();
      const step = dir === 'next' ? 1 : -1;
      if (step < 0) list.reverse();
      const current = last && last.y === scrollY ? list.indexOf(last.el) : -1;
      const el = current >= 0 ? list[(current + 1) % list.length] :
        list.find(e => (e.getBoundingClientRect().top - top()) * step > 3) || list[0];
      if (!el) return;
      scrollBy(0, el.getBoundingClientRect().top - top());
      last = {el, y:scrollY};
      if (el.animate) el.animate([{backgroundColor:'#fff3c8'}, {backgroundColor:'transparent'}],
        {duration:matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 800});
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
