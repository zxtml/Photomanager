/**
 * ThumbRangeManager — 缩略图范围管理器
 *
 * 管理当前页 ± preloadRange 页的缩略图生命周期。
 *
 * 核心策略：
 * 1. 翻页后注册当前页缩略图 ID 到 activeThumbIds
 * 2. 预加载上下 preloadRange 页的缩略图（通过 Image() 预取到浏览器缓存）
 * 3. 清理超出 (currentPage ± preloadRange) 范围的 <img> src（设为占位 GIF）
 * 4. 重新进入范围时从浏览器缓存恢复 src
 *
 * 配合 app.js 使用，需在 app.js 之前加载。
 */

class ThumbRangeManager {
  constructor() {
    this.currentPage = 1;
    this.pageSize = 60;
    this.preloadRange = 2;
    this.totalPages = 0;
    this._pageImageIds = new Map();    // page → imageIds[]
    this._activeThumbIds = new Set();  // 当前活跃的缩略图 ID
    /** 1×1 透明 GIF data URI — 用于清除 <img> src 时释放解码内存 */
    this.PLACEHOLDER_GIF = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
  }

  /**
   * 初始化配置。
   * @param {number} pageSize - 每页图片数量。
   * @param {number} preloadRange - 上下预加载页数。
   */
  init(pageSize, preloadRange) {
    this.pageSize = pageSize || 60;
    this.preloadRange = preloadRange || 2;
    this._pageImageIds.clear();
    this._activeThumbIds.clear();
    this.currentPage = 1;
    this.totalPages = 0;
  }

  /**
   * 设置总页数。
   * @param {number} total - 总页数。
   */
  setTotalPages(total) {
    this.totalPages = total || 0;
  }

  /**
   * 设置当前页码。
   * @param {number} page - 当前页码。
   */
  setCurrentPage(page) {
    this.currentPage = page || 1;
  }

  /**
   * 注册某页的图片 ID 列表，并更新活跃缩略图集合。
   *
   * 存储 page → imageIds 映射，然后重新计算 activeThumbIds
   * （当前页 ± preloadRange 范围内所有 ID），最后调用 cleanup()。
   *
   * @param {number} page - 页码。
   * @param {number[]} imageIds - 该页的图片 ID 列表。
   */
  registerPage(page, imageIds) {
    if (!imageIds || !Array.isArray(imageIds)) return;
    this._pageImageIds.set(page, imageIds);
    this._updateActiveThumbIds();
    this.cleanup();
  }

  /**
   * 获取当前活跃缩略图 ID 集合。
   * @returns {Set<number>} 活跃缩略图 ID 集合。
   */
  getActiveThumbIds() {
    return this._activeThumbIds;
  }

  /**
   * 重新计算活跃缩略图集合。
   *
   * 遍历 currentPage ± preloadRange 范围内的所有页，
   * 将其图片 ID 合并到 _activeThumbIds。
   * @private
   */
  _updateActiveThumbIds() {
    this._activeThumbIds.clear();
    for (let offset = -this.preloadRange; offset <= this.preloadRange; offset++) {
      const page = this.currentPage + offset;
      if (page < 1 || (this.totalPages > 0 && page > this.totalPages)) continue;
      const ids = this._pageImageIds.get(page);
      if (ids) {
        ids.forEach(id => this._activeThumbIds.add(id));
      }
    }
  }

  /**
   * 预加载上下 preloadRange 页的缩略图。
   *
   * 使用 new Image() 对象预取缩略图到浏览器 HTTP 缓存，
   * 翻页时 <img src> 直接命中缓存，无需重新网络请求。
   */
  preloadAdjacent() {
    for (let offset = -this.preloadRange; offset <= this.preloadRange; offset++) {
      if (offset === 0) continue;  // 跳过当前页（已渲染）
      const page = this.currentPage + offset;
      if (page < 1 || (this.totalPages > 0 && page > this.totalPages)) continue;
      const ids = this._pageImageIds.get(page);
      if (!ids) continue;
      ids.forEach(id => {
        const img = new Image();
        img.src = API.thumbUrl(id);
      });
    }
  }

  /**
   * 清理超出活跃范围的 <img> src。
   *
   * 遍历 DOM 中所有 .thumb-img，若其图片 ID 不在 activeThumbIds 中，
   * 将 src 设为占位 GIF（释放浏览器图片解码内存）。
   * 保留 DOM 结构（.thumb-card 不删除），便于快速恢复。
   */
  cleanup() {
    document.querySelectorAll('.thumb-img').forEach(img => {
      const card = img.closest('.thumb-card');
      if (!card) return;
      const id = parseInt(card.dataset.id);
      if (isNaN(id)) return;
      if (!this._activeThumbIds.has(id)) {
        img.src = this.PLACEHOLDER_GIF;
      }
    });
  }

  /**
   * 恢复单个 <img> 的 src（从浏览器缓存加载，无网络请求）。
   *
   * @param {HTMLImageElement} imgElement - <img> 元素。
   * @param {number} imageId - 图片 ID。
   */
  restoreSrc(imgElement, imageId) {
    if (imgElement && this._activeThumbIds.has(imageId)) {
      imgElement.src = API.thumbUrl(imageId);
    }
  }

  /**
   * 翻页入口 — 翻页后调用。
   *
   * 执行流程：
   * 1. setCurrentPage(page)
   * 2. _updateActiveThumbIds()（基于已注册的页数据）
   * 3. cleanup()（清理已离开范围的缩略图）
   *
   * 注意：新页的图片 ID 需在 loadPage() 获取数据后通过
   * registerPage() 注册，然后调用 preloadAdjacent()。
   *
   * @param {number} page - 新页码。
   */
  onPageChanged(page) {
    this.setCurrentPage(page);
    this._updateActiveThumbIds();
    this.cleanup();
  }
}
