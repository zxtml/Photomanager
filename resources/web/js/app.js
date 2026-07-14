/* PhotoManager Web v2.1 — 完整功能版 */

const API = {
  base: '/api/v1',
  async get(p, params) {
    const u = new URL(this.base + p, location.origin);
    if (params) Object.entries(params).forEach(([k,v]) => { if(v!=null) u.searchParams.set(k,v); });
    const r = await fetch(u); const j = await r.json();
    if (j.code !== 0) throw new Error(j.message); return j.data;
  },
  async post(p, body) {
    const r = await fetch(this.base + p, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
    const j = await r.json(); if (j.code !== 0) throw new Error(j.message); return j.data;
  },
  async patch(p, body) {
    const r = await fetch(this.base + p, {method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
    const j = await r.json(); if (j.code !== 0) throw new Error(j.message); return j.data;
  },
  async del(p) {
    const r = await fetch(this.base + p, {method:'DELETE'});
    const j = await r.json(); if (j.code !== 0) throw new Error(j.message); return j.data;
  },
  async put(p, body) {
    const r = await fetch(this.base + p, {method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
    const j = await r.json(); if (j.code !== 0) throw new Error(j.message); return j.data;
  },
  thumbUrl(id) { return this.base + '/images/' + id + '/thumbnail'; },
  previewUrl(id) { return this.base + '/images/' + id + '/preview'; },
};

const app = {
  selectedIds: new Set(),
  editingImageId: null,
  showcaseImageId: null,
  geoImageId: null,
  geoSearchResult: null,
  currentTaskId: null,
  page: 1, pageSize: 60, total: 0, totalPages: 0,
  currentFilter: {},
  thumbRangeManager: null,  // ThumbRangeManager 实例

  async init() {
    // 初始化缩略图范围管理器
    this.thumbRangeManager = new ThumbRangeManager();
    this.thumbRangeManager.init(this.pageSize, 2);
    // 下拉菜单
    document.querySelectorAll('.dropdown-toggle').forEach(btn => {
      btn.onclick = (e) => {
        e.stopPropagation();
        const menu = document.getElementById(btn.dataset.dropdown);
        document.querySelectorAll('.dropdown-menu').forEach(m => { if(m!==menu) m.classList.remove('open'); });
        menu.classList.toggle('open');
      };
    });
    document.addEventListener('click', () => document.querySelectorAll('.dropdown-menu').forEach(m => m.classList.remove('open')));

    // 搜索
    let st; document.getElementById('search-input').oninput = (e) => { clearTimeout(st); st = setTimeout(() => this.search(e.target.value), 300); };
    document.getElementById('sort-select').onchange = () => this.loadPage();

    await this.refreshAll();
    this.setStatus('就绪');
  },

  setStatus(msg) { document.getElementById('status-info').textContent = msg; },
  toast(msg, type) {
    const t = document.createElement('div');
    t.style.cssText = `position:fixed;top:60px;right:20px;padding:12px 20px;background:${type==='error'?'#e53935':'#4A90D9'};color:#fff;border-radius:8px;z-index:2000;box-shadow:0 4px 12px rgba(0,0,0,.2)`;
    t.textContent = msg; document.body.appendChild(t); setTimeout(() => t.remove(), 3000);
  },
  closeModal(id) { document.getElementById(id).style.display = 'none'; },
  showInfo(title, content) { document.getElementById('info-title').textContent = title; document.getElementById('info-content').textContent = content; document.getElementById('info-modal').style.display = 'flex'; },

  // ── 任务进度 ──
  showProgress(msg, pct) {
    document.getElementById('task-progress').style.display = 'flex';
    document.getElementById('task-message').textContent = msg || '';
    document.getElementById('progress-fill').style.width = (pct||0) + '%';
    document.getElementById('task-percent').textContent = (pct||0) + '%';
  },
  hideProgress() { document.getElementById('task-progress').style.display = 'none'; this.currentTaskId = null; },
  trackTask(taskId, onDone) {
    this.currentTaskId = taskId; this.showProgress('启动中...', 0);
    const startTime = Date.now();
    const poll = async () => {
      try {
        const d = await API.get('/tasks/' + taskId);
        if (!d) { setTimeout(poll, 500); return; }
        this.showProgress(d.message || '处理中...', d.progress || 0);
        if (d.state === 'done') {
          // 确保进度条至少显示1秒
          const elapsed = Date.now() - startTime;
          const delay = Math.max(0, 1000 - elapsed);
          setTimeout(() => {
            this.hideProgress();
            if (onDone) onDone(d);
            this.refreshAll();
          }, delay);
        } else if (d.state === 'failed') {
          this.hideProgress();
          if (onDone) onDone(d);
          this.toast('失败: ' + (d.error || ''), 'error');
        } else if (d.state === 'cancelled') {
          this.hideProgress();
          if (onDone) onDone(d);
        } else {
          setTimeout(poll, 800);
        }
      } catch (e) {
        setTimeout(poll, 1500);
      }
    };
    setTimeout(poll, 100);
  },
  async cancelTask() { if(this.currentTaskId){await API.post('/tasks/'+this.currentTaskId+'/cancel'); this.hideProgress();} },

  // ── 数据加载 ──
  async refreshAll() { await this.refreshSidebar(); await this.loadImages({}); },
  async refreshSidebar() { this.refreshTags(); this.refreshColors(); this.refreshHistograms(); this.refreshTimeline(); this.refreshGeo(); },

  async refreshTags() {
    try { const tags = await API.get('/tags');
      document.getElementById('tags-list').innerHTML = tags.map(t => `<div class="tag-item" onclick="app.filterByTag(${t.id},'${t.name}')"><span>${t.name}</span><span style="color:#999">${t.image_count||0}</span></div>`).join('') || '<div style="color:#999;padding:4px 8px">无标签</div>';
    } catch(e){ console.error(e); }
  },
  refreshColors() {
    const colors = [['黄紫','#F4511E'],['黄绿','#7CB342'],['蓝绿','#00897B'],['蓝紫','#5E35B1'],['彩色','#78909C'],['黑白','#424242']];
    document.getElementById('color-list').innerHTML = colors.map(([n,c]) => `<div class="nav-item" onclick="app.filterByColor('${n}')"><span class="color-dot" style="background:${c}"></span>${n}</div>`).join('');
  },
  refreshHistograms() {
    const types = ['中长调','中短调','暗长调','暗短调','亮长调','亮短调','U调'];
    document.getElementById('histogram-list').innerHTML = types.map(t => `<div class="nav-item" onclick="app.filterByHistogram('${t}')">${t}</div>`).join('');
  },
  async refreshTimeline() {
    try { const data = await API.get('/timeline/years');
      document.getElementById('timeline-list').innerHTML = (data.years||[]).map(y => `<div class="tree-item" onclick="app.toggleYear(${y})">📅 ${y}</div><div class="tree-children" id="months-${y}" style="display:none"></div>`).join('') || '<div style="color:#999;padding:4px 8px">无数据</div>';
    } catch(e){ console.error(e); }
  },
  async toggleYear(year) {
    const el = document.getElementById('months-' + year);
    if (el.style.display === 'none') {
      try { const data = await API.get('/timeline/years/'+year+'/months');
        el.innerHTML = (data.months||[]).map(m => `<div class="tree-item" onclick="app.filterByTime('${year}-${String(m).padStart(2,'0')}')">📆 ${m}月</div>`).join('');
        el.style.display = 'block';
      } catch(e){}
    } else el.style.display = 'none';
  },
  async refreshGeo() {
    try {
      const stats = await API.get('/geo/stats');
      if (!stats || stats.length === 0) {
        document.getElementById('geo-list').innerHTML = '<div style="color:#999;padding:4px 8px">无GPS数据</div>';
        return;
      }

      // 构建三级树：country → province → city → count
      const countryMap = {};
      for (const s of stats) {
        const country = s.country || '未知';
        const province = s.province || '未知';
        const city = s.city || '未知';
        if (!countryMap[country]) countryMap[country] = {};
        if (!countryMap[country][province]) countryMap[country][province] = {};
        countryMap[country][province][city] = (countryMap[country][province][city] || 0) + (s.count || 0);
      }

      // 构建可折叠的层级 HTML
      let html = '';
      let countryIdx = 0;
      for (const country in countryMap) {
        const provinces = countryMap[country];
        let countryCount = 0;
        for (const prov in provinces) {
          for (const city in provinces[prov]) {
            countryCount += provinces[prov][city];
          }
        }

        const countryId = `geo-country-${countryIdx++}`;
        const cEsc = this._esc(country);
        // 国家节点：点击同时展开/折叠子项并筛选整个国家
        html += `<div class="tree-item" onclick="app.toggleGeoTree('${countryId}'); app.filterByGeo('${cEsc}','','')">🌐 ${country} (${countryCount})</div>`;
        html += `<div class="tree-children" id="${countryId}" style="display:none;margin-left:12px">`;

        let provIdx = 0;
        for (const province in provinces) {
          const cities = provinces[province];
          let provCount = 0;
          for (const city in cities) provCount += cities[city];

          const provId = `${countryId}-${provIdx++}`;
          const pEsc = this._esc(province);
          // 省份节点：点击同时展开/折叠子项并筛选该省份
          html += `<div class="tree-item" onclick="app.toggleGeoTree('${provId}'); app.filterByGeo('${cEsc}','${pEsc}','')">🗺️ ${province} (${provCount})</div>`;
          html += `<div class="tree-children" id="${provId}" style="display:none;margin-left:12px">`;

          // 城市节点：点击筛选精确城市
          for (const city in cities) {
            const cityEsc = this._esc(city);
            html += `<div class="nav-item" onclick="app.filterByGeo('${cEsc}','${pEsc}','${cityEsc}')">📍 ${city} (${cities[city]})</div>`;
          }
          html += `</div>`;
        }
        html += `</div>`;
      }

      document.getElementById('geo-list').innerHTML = html;
    } catch(e) {
      console.error(e);
      document.getElementById('geo-list').innerHTML = '<div style="color:#999;padding:4px 8px">加载失败</div>';
    }
  },
  toggleGeoTree(id) {
    const el = document.getElementById(id);
    if (el) el.style.display = el.style.display === 'none' ? 'block' : 'none';
  },

  // ── 图片网格 ──
  async loadImages(filter) { this.currentFilter = filter || {}; this.page = 1; await this.loadPage(); },
  async loadPage() {
    try {
      const params = {page:this.page, page_size:this.pageSize, sort:document.getElementById('sort-select').value, ...this.currentFilter};
      const data = await API.get('/images', params);
      this.total = data.total||0; this.totalPages = data.total_pages||0;
      // 注册当前页缩略图 ID 到范围管理器
      this.thumbRangeManager.setTotalPages(this.totalPages);
      const imageIds = (data.images||[]).map(img => img.id);
      this.thumbRangeManager.registerPage(this.page, imageIds);
      this.renderGrid(data.images||[]);
      // 预加载上下页缩略图（利用浏览器 HTTP 缓存）
      this.thumbRangeManager.preloadAdjacent();
      this.renderPagination();
      document.getElementById('total-count').textContent = this.total;
    } catch(e){ console.error(e); document.getElementById('image-grid').innerHTML = '<div style="color:#999;padding:20px">加载失败</div>'; }
  },
  renderGrid(images) {
    if(!images.length){ document.getElementById('image-grid').innerHTML = '<div style="color:#999;padding:40px;text-align:center;width:100%">暂无图片</div>'; return; }
    document.getElementById('image-grid').innerHTML = images.map(img => {
      const sel = this.selectedIds.has(img.id) ? 'selected' : '';
      const fav = img.is_favorite ? '❤' : '';
      return `<div class="thumb-card ${sel}" data-id="${img.id}" onclick="app.cardClick(event,${img.id})" ondblclick="window.open('${API.previewUrl(img.id)}','_blank')"><img class="thumb-img" src="${API.thumbUrl(img.id)}" loading="lazy" onerror="this.style.background='#eee';this.removeAttribute('src')"><div class="thumb-name">${img.filename}</div>${fav?`<div class="thumb-fav">${fav}</div>`:''}</div>`;
    }).join('');
    this.updateBatchToolbar();
  },
  renderPagination() {
    const c = document.getElementById('pagination');
    if(this.totalPages<=1){c.innerHTML='';return;}
    let h = '';
    if(this.page>1) h += `<button class="btn btn-sm" onclick="app.prevPage()">上一页</button>`;
    h += `<span style="padding:4px 8px">${this.page} / ${this.totalPages}</span>`;
    if(this.page<this.totalPages) h += `<button class="btn btn-sm" onclick="app.nextPage()">下一页</button>`;
    c.innerHTML = h;
  },
  async prevPage(){ if(this.page>1){this.page--; this.thumbRangeManager.onPageChanged(this.page); await this.loadPage();} },
  async nextPage(){ if(this.page<this.totalPages){this.page++; this.thumbRangeManager.onPageChanged(this.page); await this.loadPage();} },

  cardClick(event, id) {
    if(event.ctrlKey||event.metaKey){ this.selectedIds.has(id)?this.selectedIds.delete(id):this.selectedIds.add(id); }
    else if(event.shiftKey){ const ids=[...document.querySelectorAll('.thumb-card')].map(c=>parseInt(c.dataset.id)); const last=[...this.selectedIds].pop(); const s=ids.indexOf(last)||0; const e=ids.indexOf(id); if(s>=0&&e>=0){for(let i=Math.min(s,e);i<=Math.max(s,e);i++) this.selectedIds.add(ids[i]);} }
    else { this.selectedIds.clear(); this.selectedIds.add(id); this.loadDetail(id); }
    this.renderGrid([...document.querySelectorAll('.thumb-card')].map(c=>({id:parseInt(c.dataset.id),filename:'',is_favorite:false})));
    document.querySelectorAll('.thumb-card').forEach(c => { const id=parseInt(c.dataset.id); c.classList.toggle('selected', this.selectedIds.has(id)); });
    this.updateBatchToolbar();
  },
  clearSelection(){ this.selectedIds.clear(); this.renderGrid([]); this.loadPage(); },
  updateBatchToolbar(){ const tb=document.getElementById('batch-toolbar'); if(this.selectedIds.size>1){tb.style.display='flex';document.getElementById('batch-count').textContent=this.selectedIds.size+' 张选中';} else tb.style.display='none'; },

  // ── 详情面板 ──
  async loadDetail(id) {
    try {
      const img = await API.get('/images/'+id);
      const tags = (img.tags||[]).map(t => `<span class="tag-chip" onclick="app.removeTag(${t.id})">${t.name} ✕</span>`).join('');
      const fav = img.is_favorite ? '❤' : '🤍';
      let geoHtml = '<span style="color:#999">无GPS信息</span>';
      try { const geo = await API.get('/geo/image/'+id);
        if(geo && (geo.country||geo.province||geo.city)){ const parts=[geo.country,geo.province,geo.city].filter(p=>p); geoHtml = parts.join(' ') + (geo.latitude?` (${geo.latitude.toFixed(4)}, ${geo.longitude.toFixed(4)})`:'') + ` <button class="btn btn-sm" onclick="app.editGeo(${id})">修改</button>`; }
      } catch(e){}
      document.getElementById('detail-panel').innerHTML = `
        <img class="detail-preview" src="${API.previewUrl(id)}" onerror="this.style.display='none'">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px"><strong>${img.filename}</strong><span style="cursor:pointer;font-size:18px" onclick="app.toggleFav(${id})">${fav}</span></div>
        <div class="detail-field"><span class="detail-label">尺寸</span><span>${img.width||'?'}×${img.height||'?'}</span></div>
        <div class="detail-field"><span class="detail-label">大小</span><span>${this.fmtSize(img.file_size)}</span></div>
        <div class="detail-field"><span class="detail-label">拍摄时间</span><span>${img.shoot_time||'未知'}</span></div>
        <div class="detail-field"><span class="detail-label">ISO</span><span>${img.iso||'-'}</span></div>
        <div class="detail-field"><span class="detail-label">光圈</span><span>${img.aperture||'-'}</span></div>
        <div class="detail-field"><span class="detail-label">快门</span><span>${img.shutter_speed||'-'}</span></div>
        <div class="detail-field"><span class="detail-label">焦距</span><span>${img.focal_length||'-'}</span></div>
        <div class="detail-field"><span class="detail-label">镜头</span><span>${img.lens_model||'-'}</span></div>
        <div class="detail-field"><span class="detail-label">相机</span><span>${img.camera_model||'-'}</span></div>
        <div class="detail-field"><span class="detail-label">颜色</span><span>${img.dominant_color||'未分析'}</span></div>
        <div class="detail-field"><span class="detail-label">直方图</span><span>${img.histogram_type||'未分析'}</span></div>
        <div class="detail-field"><span class="detail-label">地理位置</span><span>${geoHtml}</span></div>
        <div style="margin-top:12px"><strong>标签</strong><div class="detail-tags">${tags||'<span style="color:#999">无标签</span>'}</div><button class="btn btn-sm" style="margin-top:4px" onclick="app.editTags(${id})">+ 编辑标签</button></div>
        <div style="margin-top:12px;display:flex;flex-direction:column;gap:4px">
          <button class="btn" onclick="app.showShowcase(${id})">生成展示图</button>
          <button class="btn" onclick="app.reclassifySingle(${id})">重新分析(颜色/直方图)</button>
          <button class="btn btn-danger" onclick="app.deleteImage(${id})">删除索引</button>
        </div>`;
    } catch(e){ console.error(e); }
  },
  async toggleFav(id){ const img=await API.get('/images/'+id); await API.patch('/images/'+id,{is_favorite:!img.is_favorite}); this.loadDetail(id); this.loadPage(); },
  async removeTag(tagId){ if(this.editingImageId){await API.del('/images/'+this.editingImageId+'/tags/'+tagId); this.loadDetail(this.editingImageId);} },
  async deleteImage(id){ if(!confirm('确认删除索引（不删文件）？'))return; await API.del('/images/'+id); this.toast('已删除'); this.refreshAll(); document.getElementById('detail-panel').innerHTML='<div class="detail-placeholder">点击图片查看详情</div>'; },
  fmtSize(b){ if(!b)return'-'; if(b<1024)return b+' B'; if(b<1048576)return(b/1024).toFixed(1)+' KB'; if(b<1073741824)return(b/1048576).toFixed(1)+' MB'; return(b/1073741824).toFixed(2)+' GB'; },

  // ── 筛选 ──
  loadAll(){ this.loadImages({}); this.setStatus('所有图片'); },
  loadFavorites(){ this.loadImages({favorite:'true'}); this.setStatus('喜爱图片'); },
  loadUntagged(){ this.loadImages({untagged:'true'}); this.setStatus('未标注图片'); },
  filterByTag(id,name){ this.loadImages({tag_id:id}); this.setStatus('标签: '+name); },
  filterByColor(c){ this.loadImages({color:c}); this.setStatus('颜色: '+c); },
  filterByHistogram(h){ this.loadImages({histogram:h}); this.setStatus('直方图: '+h); },
  filterByTime(p){ this.loadImages({time_prefix:p}); this.setStatus('时间: '+p); },
  filterByGeo(country,province,city){ this.loadImages({geo_country:country, geo_province:province, geo_city:city}); this.setStatus('地理: '+country+' '+province+' '+city); },
  showMissing(){ this.loadImages({missing:'true'}); this.setStatus('缺失文件'); this.showMissingModal(); },

  // ── 重复照片检测 ──
  async showDuplicates() {
    document.getElementById('duplicates-modal').style.display = 'flex';
    document.getElementById('duplicates-content').innerHTML = '<div style="padding:20px;text-align:center;color:#999;">正在检测重复照片，请稍候...</div>';
    try {
      const data = await API.get('/images/duplicates');
      if (!data.groups || data.groups.length === 0) {
        document.getElementById('duplicates-content').innerHTML = '<div style="padding:20px;text-align:center;color:#999;">未发现重复照片</div>';
        return;
      }
      this._duplicateGroups = data.groups;
      let html = `<div style="margin-bottom:12px;color:#666;">检测到 <b>${data.total_groups}</b> 组重复照片（共 ${data.total_duplicates} 个文件）</div>`;
      html += data.groups.map((g, i) => {
        const sizeStr = g.size ? this.fmtSize(g.size) : '未知';
        const hashShort = (g.hash || '').substring(0, 16);
        const thumbs = g.files.map(f => {
          const fp = f.path || f;
          const imageId = f.image_id;
          const fname = fp.split(/[\\/]/).pop();
          const dir = fp.split(/[\\/]/).slice(0, -1).join('/');
          const dirShort = dir.length > 40 ? '...' + dir.slice(-37) : dir;
          const escPath = this._esc(fp);
          const thumbHtml = imageId
            ? `<img src="${API.thumbUrl(imageId)}" onerror="this.style.display='none';this.nextElementSibling.style.display='flex'" style="width:140px;height:140px;object-fit:cover;border:1px solid #ddd;border-radius:4px;"><div style="display:none;width:140px;height:140px;align-items:center;justify-content:center;border:1px solid #ddd;border-radius:4px;background:#f5f5f5;color:#999;font-size:24px;">🖼️</div>`
            : `<div style="width:140px;height:140px;display:flex;align-items:center;justify-content:center;border:1px solid #ddd;border-radius:4px;background:#f5f5f5;color:#999;font-size:24px;">🖼️</div>`;
          return `<div style="display:inline-block;margin:4px;text-align:center;vertical-align:top;width:150px;">
            ${thumbHtml}
            <div style="font-size:11px;margin-top:2px;word-break:break-all;">${fname}</div>
            <div style="font-size:9px;color:#999;word-break:break-all;">${dirShort}</div>
            ${imageId ? `<button class="btn btn-sm btn-danger" style="font-size:10px;margin-top:2px;" onclick="app.deleteImage(${imageId});setTimeout(()=>app.showDuplicates(),500)">删除索引</button>` : `<span style="font-size:10px;color:#aaa;">未索引</span>`}
          </div>`;
        }).join('');
        return `<div style="border:1px solid #ddd;border-radius:6px;padding:8px;margin-bottom:10px;">
          <div style="font-weight:bold;margin-bottom:6px;">重复组 ${i+1} — ${g.files.length} 张相同照片 | 大小: ${sizeStr} | 哈希: ${hashShort}...</div>
          <div>${thumbs}</div>
        </div>`;
      }).join('');
      document.getElementById('duplicates-content').innerHTML = html;
    } catch(e) {
      document.getElementById('duplicates-content').innerHTML = '<div style="padding:20px;text-align:center;color:#e53935;">检测失败: ' + e.message + '</div>';
    }
  },
  async deleteDuplicateByPath(filePath) {
    if (!confirm('确认删除该图片的索引记录（不删文件）？')) return;
    try {
      const allData = await API.get('/images', {page_size: 99999});
      const img = (allData.images || []).find(i => i.path === filePath);
      if (img) {
        await API.del('/images/' + img.id);
        this.toast('索引已删除');
        this.showDuplicates();
      } else {
        this.toast('未找到对应索引记录', 'error');
      }
    } catch(e) { this.toast('删除失败: ' + e.message, 'error'); }
  },

  // ── 未链接图片处理对话框 ──
  async showMissingModal() {
    try {
      const data = await API.get('/relink/missing');
      if (!data.images || data.images.length === 0) {
        return; // 没有缺失文件时不弹窗
      }
      this._missingImages = data.images;
      document.getElementById('missing-modal').style.display = 'flex';
      let html = `<div style="margin-bottom:8px;color:#666;">发现 <b>${data.total}</b> 张未链接图片</div>`;
      html += '<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;font-size:12px;">';
      html += '<thead><tr style="border-bottom:2px solid #ddd;"><th style="padding:4px;text-align:left;">文件名</th><th style="padding:4px;text-align:left;">原路径</th><th style="padding:4px;text-align:center;">操作</th></tr></thead><tbody>';
      data.images.forEach(img => {
        const escPath = this._esc(img.path || '');
        html += `<tr style="border-bottom:1px solid #eee;">
          <td style="padding:4px;">${img.filename || '未知'}</td>
          <td style="padding:4px;color:#999;word-break:break-all;">${img.path || ''}</td>
          <td style="padding:4px;text-align:center;"><button class="btn btn-sm btn-danger" style="font-size:10px;" onclick="app.deleteMissingIndex(${img.id})">删除索引</button></td>
        </tr>`;
      });
      html += '</tbody></table></div>';
      document.getElementById('missing-content').innerHTML = html;
    } catch(e) {
      console.error('加载缺失文件失败', e);
    }
  },
  async deleteMissingIndex(imageId) {
    if (!confirm('确认删除该图片的索引记录？')) return;
    try {
      await API.del('/images/' + imageId);
      this.toast('索引已删除');
      // 刷新缺失文件列表
      this.showMissingModal();
      this.loadImages({missing:'true'});
    } catch(e) { this.toast('删除失败: ' + e.message, 'error'); }
  },
  async deleteAllMissingIndex() {
    if (!this._missingImages || !this._missingImages.length) return;
    if (!confirm(`确认删除全部 ${this._missingImages.length} 条未链接图片的索引？`)) return;
    const ids = this._missingImages.map(img => img.id);
    try {
      // DELETE with body - need custom fetch (API.del doesn't support body)
      const r = await fetch(API.base + '/images/batch', {
        method: 'DELETE',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({image_ids: ids})
      });
      const j = await r.json();
      if (j.code !== 0) throw new Error(j.message);
      this.toast('已删除 ' + (j.data.deleted || 0) + ' 条索引');
      this.closeModal('missing-modal');
      this.refreshAll();
    } catch(e) { this.toast('删除失败: ' + e.message, 'error'); }
  },
  async relinkMissing() {
    const path = prompt('请输入搜索文件夹路径:');
    if (!path || !path.trim()) return;
    try {
      const d = await API.post('/relink', {search_dirs: [path.trim()]});
      this.closeModal('missing-modal');
      this.showInfo('重链完成', `检测: ${d.total_checked}\n修复: ${d.fixed}\n仍缺失: ${d.still_missing}`);
      this.refreshAll();
    } catch(e) { this.toast('重链失败: ' + e.message, 'error'); }
  },

  search(q){ if(q.trim()){ this.doSearch(q.trim()); } else { this.loadImages({}); } },
  async doSearch(q){ try{ const data=await API.get('/images/search',{q}); this.renderGrid(data.images||[]); document.getElementById('pagination').innerHTML=''; this.setStatus('搜索: '+q+' ('+data.total+' 张)'); }catch(e){console.error(e);} },

  toggleSection(el){ const b=el.nextElementSibling; if(b.style.display==='none'){b.style.display='';el.textContent=el.textContent.replace('▶','▼');}else{b.style.display='none';el.textContent=el.textContent.replace('▼','▶');} },

  // ── 扫描 ──
  showScanDialog(){ document.getElementById('scan-modal').style.display='flex'; document.getElementById('dir-browser').style.display='none'; },
  async browseDir() {
    const input = document.getElementById('scan-path');
    const browser = document.getElementById('dir-browser');
    browser.style.display = 'block';
    browser.innerHTML = '加载中...';
    try {
      const d = await API.get('/system/dirs', { path: input.value || '' });
      let html = '';
      if (d.parent) html += `<div style="padding:4px 8px;cursor:pointer;color:var(--accent);" onclick="app._navDir('${this._esc(d.parent)}')">📁 .. (上级)</div>`;
      if (d.current) html += `<div style="padding:4px 8px;color:#888;font-size:12px;border-bottom:1px solid #eee;margin-bottom:4px;">${d.current}</div>`;
      if (d.dirs && d.dirs.length) {
        d.dirs.forEach(dir => {
          html += `<div style="padding:4px 8px;cursor:pointer;" onmouseover="this.style.background='#f0f0f0'" onmouseout="this.style.background=''" onclick="app._navDir('${this._esc(dir.path)}')">📁 ${dir.name}</div>`;
        });
      } else {
        html += '<div style="padding:8px;color:#999;">无子目录</div>';
      }
      if (d.current) html += `<div style="margin-top:8px;"><button class="btn btn-primary btn-sm" onclick="document.getElementById('scan-path').value='${this._esc(d.current)}';document.getElementById('dir-browser').style.display='none';">选择此目录</button></div>`;
      browser.innerHTML = html;
    } catch (e) { browser.innerHTML = '加载失败: ' + e.message; }
  },
  _navDir(path) { document.getElementById('scan-path').value = path; this.browseDir(); },
  _esc(s) { return s.replace(/'/g, "\\'").replace(/\\/g, '\\\\'); },
  async startScan(){ const p=document.getElementById('scan-path').value.trim(); const inc=document.getElementById('scan-incremental').checked; if(!p){this.toast('请输入路径','error');return;} this.closeModal('scan-modal');
    try{ const d=await API.post('/scan',{path:p,incremental:inc}); this.trackTask(d.task_id,(done)=>{const r=(done.result&&done.result.scan_result)||{};this.toast('扫描完成: 新增'+(r.new_files||0)+'张, 跳过'+(r.skipped_files||0)+'张');}); }catch(e){this.toast('扫描失败: '+e.message,'error');} },

  // ── 工具菜单功能 ──
  async reclassify(){ try{ const d=await API.post('/classify/reclassify',{options:{color:true,histogram:true}}); this.trackTask(d.task_id,()=>this.setStatus('重新分类完成')); this.setStatus('重新分类中...'); }catch(e){this.toast('失败: '+e.message,'error');} },
  async generateHistogram(){ try{ const d=await API.post('/classify/reclassify',{options:{histogram:true,color:false}}); this.trackTask(d.task_id,()=>this.setStatus('直方图分类完成')); this.setStatus('生成直方图分类中...'); }catch(e){this.toast('失败: '+e.message,'error');} },
  async generateColor(){ try{ const d=await API.post('/classify/reclassify',{options:{color:true,histogram:false}}); this.trackTask(d.task_id,()=>this.setStatus('颜色分类完成')); this.setStatus('生成颜色分类中...'); }catch(e){this.toast('失败: '+e.message,'error');} },
  async checkClassification(){ try{ const s=await API.get('/classify/status'); this.showInfo('分类状态',`图片总数: ${s.total}\n\n直方图分类:\n  已生成: ${s.histogram.generated}\n  未生成: ${s.histogram.missing}\n\n颜色分类:\n  已生成: ${s.color.generated}\n  未生成: ${s.color.missing}`); }catch(e){this.toast('失败: '+e.message,'error');} },
  async fixMissingTime(){ try{ const d=await API.post('/fix-missing-time'); this.showInfo('修复结果',`修复了 ${d.fixed} / ${d.total} 张图片的拍摄时间`); this.refreshAll(); }catch(e){this.toast('失败: '+e.message,'error');} },
  async autoTag(){ if(!confirm('将对没有标签且未进行过自动打标的图片进行分析\n（鸟/猫/狗/人像/风景/静物/星星，五层多模型融合）。\n\n⚠ 注意：并非所有图片都会被打标。\n置信度 ≥ 70% 才会自动打标。\n已有标签或已自动打标过的图片将自动跳过。\n\n是否继续？'))return;
    try{ const d=await API.post('/geo/auto-tag'); this.trackTask(d.task_id,(done)=>{this.hideProgress();const r=done.result||{};this.toast('此次已打标: '+(r.tagged||0)+' 张');this.refreshSidebar();}); }catch(e){this.toast('失败: '+e.message,'error');} },
  async parseGPS(){ if(!confirm('将对所有图片解析GPS地理位置信息，是否继续？'))return;
    try{ const d=await API.post('/geo/parse'); this.showInfo('GPS解析完成',`处理: ${d.processed} 张\n有GPS: ${d.geo_found} 张`); this.refreshSidebar(); }catch(e){this.toast('失败: '+e.message,'error');} },
  async showMap(){
    document.getElementById('map-modal').style.display='flex';
    document.getElementById('map-iframe').src = API.base + '/geo/map';
  },
  async relink(){ if(!confirm('将检测并尝试重链缺失文件，是否继续？'))return;
    try{ const d=await API.post('/relink'); this.showInfo('重链完成',`检测: ${d.total_checked}\n修复: ${d.fixed}\n仍缺失: ${d.still_missing}`); this.refreshAll(); }catch(e){this.toast('失败: '+e.message,'error');} },
  async regenerateThumbs(){ if(!confirm('将重新生成所有缩略图，是否继续？'))return;
    try{ const d=await API.post('/thumbnails/generate'); this.trackTask(d.task_id,()=>this.setStatus('缩略图生成完成')); this.setStatus('生成缩略图中...'); }catch(e){this.toast('失败: '+e.message,'error');} },
  async clearCache(){ if(!confirm('确认清空缩略图缓存？'))return; try{ const d=await API.del('/thumbnails/cache'); this.toast('已删除 '+d.deleted+' 个缓存'); }catch(e){this.toast('失败: '+e.message,'error');} },

  // ── 批量操作 ──
  batchTag(){ if(!this.selectedIds.size)return; this.editTags(null, [...this.selectedIds]); },
  async batchDelete(){ const ids=[...this.selectedIds]; if(!ids.length)return; if(!confirm('确认删除 '+ids.length+' 条索引？'))return; for(const id of ids){try{await API.del('/images/'+id);}catch(e){}} this.toast('已删除 '+ids.length+' 条'); this.clearSelection(); this.refreshAll(); },

  // ── 标签编辑 ──
  async editTags(imageId, batchIds){ this.editingImageId=imageId; this._batchIds=batchIds;
    try{ const tags=await API.get('/tags'); let cur=[]; if(imageId){const img=await API.get('/images/'+imageId);cur=(img.tags||[]).map(t=>t.id);}
      document.getElementById('tag-checkboxes').innerHTML = tags.map(t=>`<label><input type="checkbox" value="${t.id}" ${cur.includes(t.id)?'checked':''}> ${t.name}</label>`).join('') || '<div style="color:#999">无标签</div>';
      document.getElementById('tag-modal').style.display='flex';
    }catch(e){ this.toast('加载标签失败','error'); } },
  async saveTags(){ const checked=[...document.querySelectorAll('#tag-checkboxes input:checked')].map(i=>parseInt(i.value)); const nn=document.getElementById('new-tag-name').value.trim();
    if(nn){try{const t=await API.post('/tags',{name:nn});checked.push(t.id);}catch(e){}}
    const ids=this._batchIds||(this.editingImageId?[this.editingImageId]:[]);
    for(const id of ids){ for(const tid of checked){ try{await API.post('/images/'+id+'/tags',{tag_id:tid});}catch(e){}} }
    this.closeModal('tag-modal'); this.toast('标签已保存'); if(this.editingImageId)this.loadDetail(this.editingImageId); this.refreshSidebar(); },

  // ── 地理位置编辑 ──
  editGeo(imageId){ this.geoImageId=imageId; this.geoSearchResult=null; document.getElementById('geo-search').value=''; document.getElementById('geo-result').textContent=''; document.getElementById('geo-modal').style.display='flex'; },
  async searchGeo(){ const q=document.getElementById('geo-search').value.trim(); if(!q)return; document.getElementById('geo-result').textContent='搜索中...';
    try{ // 使用后端 auto-tag 的 geocode_by_name
      const r=await API.post('/geo/image/'+this.geoImageId,{place_name:q});
      this.geoSearchResult=r; document.getElementById('geo-result').textContent=`找到: ${r.country||''} ${r.province||''} ${r.city||''} (${r.latitude?.toFixed(4)}, ${r.longitude?.toFixed(4)})`;
    }catch(e){ document.getElementById('geo-result').textContent='搜索失败: '+e.message; } },
  async saveGeo(){ this.closeModal('geo-modal'); if(this.geoSearchResult)this.toast('地理位置已保存'); if(this.editingImageId)this.loadDetail(this.editingImageId); this.refreshSidebar(); },

  // ── 展示图 ──
  async showShowcase(imageId){ this.showcaseImageId=imageId;
    try{ const opts=await API.get('/showcase/options');
      document.getElementById('sc-aspect').innerHTML=opts.aspect_ratios.map(a=>`<option>${a}</option>`).join('');
      this.updateResolutions(opts.resolutions); document.getElementById('sc-aspect').onchange=()=>this.updateResolutions(opts.resolutions);
      document.getElementById('showcase-modal').style.display='flex';
    }catch(e){ this.toast('加载配置失败','error'); } },
  updateResolutions(res){ const a=document.getElementById('sc-aspect').value; const r=res[a]||[]; document.getElementById('sc-resolution').innerHTML=r.map(x=>`<option>${x}</option>`).join(''); },
  async generateShowcase(){ const cfg={mode:document.getElementById('sc-mode').value,aspect_ratio:document.getElementById('sc-aspect').value,resolution:document.getElementById('sc-resolution').value,bg_color:document.getElementById('sc-bg-color').value};
    try{ const d=await API.post('/showcase',{image_id:this.showcaseImageId,config:cfg}); this.closeModal('showcase-modal'); this.toast('展示图已生成: '+d.filename); }catch(e){ this.toast('失败: '+e.message,'error'); } },

  // ── 单张重新分析 ──
  async reclassifySingle(id){ try{ await API.post('/classify/reclassify',{image_ids:[id],options:{color:true,histogram:true}}); this.toast('已提交重新分析'); setTimeout(()=>this.loadDetail(id),2000); }catch(e){this.toast('失败: '+e.message,'error');} },

  // ── 设置 ──
  async showSettings(){ try{ const info=await API.get('/system/info'); this.showInfo('系统信息',`${info.app_name} v${info.version}\n作者: ${info.author}\n平台: ${info.platform}\n图片: ${info.image_count} 张\n数据目录: ${info.data_dir}\n缩略图: ${info.thumbnail_count} 张 (${(info.thumbnail_size/1048576).toFixed(1)} MB)`); }catch(e){this.toast('失败','error');} },
};

document.addEventListener('DOMContentLoaded', () => app.init());
window.addEventListener('message', (e) => {
  if (e.data && e.data.type === 'geoFilter') {
    app.closeModal('map-modal');
    app.filterByGeo(e.data.country, e.data.province, e.data.city);
  }
});
