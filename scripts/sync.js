  // Replaces the offline storage adapter only on the private loopback page.
  const revision = null /*VERSION*/;
  const downloadPage = button('导出 HTML', ()=>{
    const link=document.createElement('a');
    link.href='offline.html';link.download='review-offline.html';link.click();
  }, 'downloadPage', status.parentElement);
  downloadPage.title='导出离线副本，副本的新增批注不会自动同步';
  one('#history').before(downloadPage);
  let disk = null /*RECORD*/;
  const fields = ['notes', 'approvals'];
  state.epoch = disk.epoch;
  merge(disk);
  const syncStatus = button('已同步到本机', retry, 'syncStatus', status.parentElement);
  syncStatus.disabled = true;
  status.before(syncStatus);
  const pendingKey = 'paper-review.pending.' + config.project + '.' + disk.epoch + (revision || location.pathname);
  let stale = false, busy = false, dirty = false, failed = false, syncTimer, ownDraft;
  const clone = data => JSON.parse(JSON.stringify(data));
  function showSync(text, error=false) {
    syncStatus.textContent = text;
    syncStatus.disabled = !error;
    syncStatus.style.color = error ? '#a52b26' : '#225f59';
    syncStatus.style.opacity = '1';
  }
  function cacheDraft() {
    try {
      const previous = localStorage.getItem(pendingKey);
      if (previous && previous !== ownDraft) return;
      ownDraft = JSON.stringify({before:disk, next:state});
      localStorage.setItem(pendingKey, ownDraft);
    } catch { persistent=false; }
  }
  function forgetDraft() {
    try {
      if (ownDraft && localStorage.getItem(pendingKey) === ownDraft) localStorage.removeItem(pendingKey);
    } catch { persistent=false; }
    ownDraft = null;
  }
  function save() {
    dirty = true;
    cacheDraft();
    if (!failed) flush();
  }
  function retry() {
    if (failed) {
      if (!confirm((stale?'当前稿件已更新。':'同一条记录已在别处修改。')+'要放弃此页未同步的改动，读取本机版本吗？取消后可从“审阅记录”导出此页副本。')) return;
      forgetDraft();
      dirty = false;
      location.reload();
    } else flush();
  }
  async function flush() {
    if (busy || failed || !dirty) return;
    busy = true;
    clearTimeout(syncTimer);
    showSync('正在同步…');
    const next = clone(state);
    const ctrl = new AbortController(), timeout = setTimeout(()=>ctrl.abort(), 10000);
    try {
      const body = JSON.stringify({revision, before:disk, next});
      const response = await fetch('state', {method:'POST', headers:{'Content-Type':'application/json'},
        body, signal:ctrl.signal, keepalive:new Blob([body]).size < 60000});
      if (!response.ok) {
        stale = response.status === 412;
        failed = stale || response.status === 409;
        throw Error();
      }
      const result = await response.json();
      if (result.epoch !== disk.epoch || result.project !== state.project) throw Error();
      let changed = false;
      dirty = false;
      for (const field of fields) {
        for (const [id,r] of Object.entries(result[field])) {
          // Keep edits made while the request was in flight.
          if (state[field][id]?.at !== next[field][id]?.at) continue;
          if (state[field][id]?.at !== r.at) changed = true;
          state[field][id] = r;
        }
        if (Object.entries(state[field]).some(([id,r])=>r.at !== result[field][id]?.at)) dirty = true;
      }
      disk = result;
      if (changed) update();
      if (dirty) {
        cacheDraft();
        queueMicrotask(flush);
      } else {
        forgetDraft();
        showSync('已同步到本机');
      }
    } catch {
      dirty = true;
      showSync(stale ? '已有新稿，未同步 · 处理' : failed ? '记录冲突，未同步 · 处理' : '未同步到本机 · 重试', true);
      if (!failed) syncTimer = setTimeout(flush, 5000);
    } finally {
      clearTimeout(timeout);
      busy = false;
    }
  }
  window.addEventListener('online', flush);
  window.addEventListener('beforeunload', e=>{
    if (dirty) { e.preventDefault(); e.returnValue=''; }
  });
  try {
    ownDraft = localStorage.getItem(pendingKey);
    if (ownDraft) {
      const saved = JSON.parse(ownDraft);
      if (saved.before.epoch === disk.epoch && saved.next.project === state.project) {
        disk = saved.before;
        for (const field of fields) state[field] = saved.next[field];
        dirty = true;
        queueMicrotask(flush);
      }
    }
  } catch { persistent=false; }
