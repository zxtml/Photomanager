"""地图视图模块。

生成 Vanilla JS + Leaflet + 高德地图瓦片的 HTML，
嵌入 QWebEngineView 显示。点击标记通过 title 变化触发筛选。
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from PyQt6.QtCore import pyqtSignal, QUrl, Qt
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from utils.logger import get_logger

logger = get_logger(__name__)

_LEAFLET_DIR = Path(__file__).parent.parent / "resources" / "web" / "vendor" / "leaflet"
_LEAFLET_JS_CACHE: str | None = None
_LEAFLET_CSS_CACHE: str | None = None


def _load_leaflet_js() -> str:
    global _LEAFLET_JS_CACHE
    if _LEAFLET_JS_CACHE is None:
        js_path = _LEAFLET_DIR / "leaflet.js"
        _LEAFLET_JS_CACHE = js_path.read_text(encoding="utf-8") if js_path.exists() else ""
    return _LEAFLET_JS_CACHE


def _load_leaflet_css() -> str:
    global _LEAFLET_CSS_CACHE
    if _LEAFLET_CSS_CACHE is None:
        css_path = _LEAFLET_DIR / "leaflet.css"
        _LEAFLET_CSS_CACHE = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
    return _LEAFLET_CSS_CACHE


def get_tier_color(count: int) -> str:
    if count <= 0:
        return "#cccccc"
    elif count <= 100:
        return "#3498db"
    elif count <= 500:
        return "#f1c40f"
    elif count <= 3000:
        return "#e67e22"
    else:
        return "#e74c3c"


class MapView(QWidget):
    """地图视图组件。"""

    location_selected = pyqtSignal(str, str, str)  # country, province, city

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        try:
            from PyQt6.QtWebEngineWidgets import QWebEngineView
            self.web_view = QWebEngineView()
            # 用 titleChanged 信号传递点击数据（避免 URL Punycode 问题）
            self.web_view.titleChanged.connect(self._on_title_changed)
            layout.addWidget(self.web_view)
        except ImportError:
            logger.warning("PyQt6-WebEngine 未安装，地图视图不可用")
            label = QLabel("地图视图需要 PyQt6-WebEngine 组件\n请安装: pip install PyQt6-WebEngine")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(label)
            self.web_view = None

    def _on_title_changed(self, title: str) -> None:
        """title 变化回调，检测标记点击。"""
        if title.startswith("FILTER:"):
            # 格式: FILTER:country:province:city
            parts = title[len("FILTER:"):].split(":")
            country = parts[0] if len(parts) > 0 else ""
            province = parts[1] if len(parts) > 1 else ""
            city = parts[2] if len(parts) > 2 else ""
            self.location_selected.emit(country, province, city)

    def update_map(self, geo_stats: list[dict[str, Any]]) -> None:
        """更新地图内容。"""
        if self.web_view is None:
            return

        if not geo_stats:
            self.web_view.setUrl(QUrl("about:blank"))
            return

        try:
            map_dir = os.path.join(tempfile.gettempdir(), "photomanager_map")
            os.makedirs(map_dir, exist_ok=True)

            # 复制 Leaflet 文件
            import shutil
            for name in ["leaflet.js", "leaflet.css"]:
                src = _LEAFLET_DIR / name
                dst = os.path.join(map_dir, name)
                if src.exists():
                    shutil.copy2(str(src), dst)

            # 复制离线瓦片目录（用符号链接避免复制大文件）
            tiles_src = _LEAFLET_DIR.parent / "map-tiles"
            tiles_dst = os.path.join(map_dir, "tiles")
            if tiles_src.exists() and not os.path.exists(tiles_dst):
                # Windows 不支持符号链接，用目录连接
                try:
                    import subprocess
                    subprocess.run(["cmd", "/c", "mklink", "/J", tiles_dst, str(tiles_src)],
                                  capture_output=True, check=False)
                except Exception:
                    shutil.copytree(str(tiles_src), tiles_dst)

            html = self._generate_html(geo_stats)

            html_path = os.path.join(map_dir, "index.html")
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html)

            self.web_view.setUrl(QUrl.fromLocalFile(html_path))
            logger.info("地图已更新: %d 个位置", len(geo_stats))

        except Exception as exc:
            logger.error("地图生成失败: %s", exc, exc_info=True)

    def _generate_html(self, geo_stats: list[dict[str, Any]]) -> str:
        """生成 Leaflet HTML 页面，用相对路径引用 leaflet.js/css。"""
        valid = [s for s in geo_stats if s.get("latitude") is not None and s.get("longitude") is not None]
        if not valid:
            return "<html><body><h2>无有效坐标</h2></body></html>"

        center_lat = sum(s["latitude"] for s in valid) / len(valid)
        center_lon = sum(s["longitude"] for s in valid) / len(valid)

        markers = []
        for s in valid:
            lat = s["latitude"]
            lon = s["longitude"]
            count = s.get("count", 0)
            # 用 base64 编码避免特殊字符问题
            import base64
            country = base64.b64encode((s.get("country") or "").encode()).decode()
            province = base64.b64encode((s.get("province") or "").encode()).decode()
            city = base64.b64encode((s.get("city") or "").encode()).decode()
            color = get_tier_color(count)
            radius = min(5 + count * 0.3, 25)
            # 显示用的原始名称
            display = f"{s.get('country','')} {s.get('province','')} {s.get('city','')}".replace("'", "\\'").replace('"', '\\"')
            markers.append(
                f'    {{lat:{lat},lng:{lon},count:{count},color:"{color}",r:{radius},'
                f'c:"{country}",p:"{province}",ci:"{city}",name:"{display}"}}'
            )
        markers_js = ",\n".join(markers)

        return f"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8"/>
<link rel="stylesheet" href="leaflet.css"/>
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  html,body {{ width:100%; height:100%; }}
  #map {{ width:100%; height:100%; }}
  .legend {{
    position:absolute; bottom:20px; left:20px; z-index:1000;
    background:white; padding:10px 14px; border-radius:6px;
    box-shadow:0 2px 8px rgba(0,0,0,0.2);
    font-family:sans-serif; font-size:12px; line-height:1.6;
  }}
  .legend b {{ display:block; margin-bottom:4px; font-size:13px; }}
  .leaflet-popup-content a {{ cursor:pointer; color:#3498db; }}
</style>
</head>
<body>
<div id="map"></div>
<div class="legend">
  <b>照片数量</b>
  <span style="color:#3498db">●</span> 1-100<br>
  <span style="color:#f1c40f">●</span> 101-500<br>
  <span style="color:#e67e22">●</span> 501-3000<br>
  <span style="color:#e74c3c">●</span> >3000
</div>
<script src="leaflet.js"></script>
<script>
var map = L.map('map').setView([{center_lat}, {center_lon}], 5);

// 先加载本地离线瓦片（zoom 3-9），再叠加在线瓦片
var offlineLayer = L.tileLayer('tiles/{{z}}/{{x}}/{{y}}.png', {{
  maxZoom: 9, minZoom: 1,
  attribution: '&copy; 高德地图(离线)',
  errorTileUrl: ''  // 加载失败不显示红叉
}});
offlineLayer.addTo(map);

// 在线瓦片（zoom 10+ 用高德在线）
var onlineLayer = L.tileLayer('https://webrd0{{s}}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={{x}}&y={{y}}&z={{z}}', {{
  subdomains: ['1','2','3','4'],
  attribution: '&copy; 高德地图',
  maxZoom: 18, minZoom: 10
}});
onlineLayer.addTo(map);

var markers = [
{markers_js}
];

markers.forEach(function(d) {{
  var marker = L.circleMarker([d.lat, d.lng], {{
    radius: d.r,
    fillColor: d.color,
    color: d.color,
    fillOpacity: 0.7,
    weight: 2
  }});

  // 用 base64 编码传递数据，通过 title 变化通知 Python
  var filterTitle = "FILTER:" + d.c + ":" + d.p + ":" + d.ci;
  var popupHtml = '<div style="font-family:sans-serif;min-width:140px">' +
    '<b>' + d.name + '</b><br>' +
    '照片数量: ' + d.count + '<br>' +
    '<a href="#" class="geo-filter-link" style="color:#3498db;cursor:pointer">查看此位置图片</a></div>';

  marker.bindPopup(popupHtml);
  // 用闭包捕获 filterTitle，popup 打开时绑定 click 事件
  marker.on("popupopen", (function(ft) {{
    return function(e) {{
      var link = e.popup.getElement().querySelector(".geo-filter-link");
      if (link) {{
        link.addEventListener("click", function(ev) {{
          ev.preventDefault();
          document.title = ft;
        }});
      }}
    }};
  }})(filterTitle));
  marker.addTo(map);
}});
</script>
</body>
</html>"""

    def cleanup(self) -> None:
        map_dir = os.path.join(tempfile.gettempdir(), "photomanager_map")
        if os.path.exists(map_dir):
            import shutil
            try:
                shutil.rmtree(map_dir)
            except OSError:
                pass
