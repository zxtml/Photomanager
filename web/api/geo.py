"""地理位置 API 蓝图。"""

from __future__ import annotations

from flask import Blueprint, request

from web.errors import ok, APIError
from web.services.dto import image_to_dict

bp = Blueprint("geo", __name__, url_prefix="/api/v1/geo")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


def _get_task_mgr():
    from flask import current_app
    return current_app.config["task_manager"]


@bp.route("/locations", methods=["GET"])
def list_locations():
    """所有地理位置。"""
    hub = _get_hub()
    locations = hub.db_manager.get_all_geo_locations()
    return ok(locations)


@bp.route("/stats", methods=["GET"])
def geo_stats():
    """地理位置统计（按国家+省份分组）。"""
    hub = _get_hub()
    stats = hub.db_manager.get_geo_stats()
    return ok(stats)


@bp.route("/image/<int:image_id>", methods=["GET"])
def get_geo(image_id):
    """获取图片的地理位置。"""
    hub = _get_hub()
    geo = hub.db_manager.get_geo_location(image_id)
    return ok(geo)


@bp.route("/image/<int:image_id>", methods=["POST"])
def set_geo(image_id):
    """手动设置图片地理位置。

    Body: {"place_name": "北京市"} 或 {"latitude": 39.9, "longitude": 116.4, ...}
    """
    hub = _get_hub()
    data = request.get_json(silent=True) or {}

    if "place_name" in data:
        # 通过地名搜索
        from core.geo_parser import GeoParser
        parser = GeoParser()
        result = parser.geocode_by_name(data["place_name"])
        if not result:
            raise APIError("地名搜索失败，请检查网络或更换关键词")
        hub.db_manager.upsert_geo_location(
            image_id,
            result.get("country"),
            result.get("province"),
            result.get("city"),
            result.get("latitude"),
            result.get("longitude"),
            is_manual=True,
        )
        return ok(result)
    else:
        hub.db_manager.upsert_geo_location(
            image_id,
            data.get("country"),
            data.get("province"),
            data.get("city"),
            data.get("latitude"),
            data.get("longitude"),
            is_manual=True,
        )
        return ok({"saved": True})


@bp.route("/image/<int:image_id>", methods=["DELETE"])
def delete_geo(image_id):
    """删除图片地理位置。"""
    hub = _get_hub()
    hub.db_manager.delete_geo_location(image_id)
    return ok({"deleted": True})


@bp.route("/map", methods=["GET"])
def map_html():
    """生成地图 HTML 页面，引用本地 Leaflet 静态文件，无 CDN 依赖。"""
    from flask import Response
    hub = _get_hub()
    stats = hub.db_manager.get_geo_stats()

    # 加载内联 Leaflet
    from pathlib import Path
    leaflet_dir = Path(__file__).parent.parent.parent / "resources" / "web" / "vendor" / "leaflet"
    leaflet_js = ""
    leaflet_css = ""
    js_path = leaflet_dir / "leaflet.js"
    css_path = leaflet_dir / "leaflet.css"
    if js_path.exists():
        leaflet_js = js_path.read_text(encoding="utf-8")
    if css_path.exists():
        leaflet_css = css_path.read_text(encoding="utf-8")

    # 用 Flask 静态文件路径引用 Leaflet（不内联，避免 HTML 过大）
    css_tag = '<link rel="stylesheet" href="/static/vendor/leaflet/leaflet.css"/>'
    js_tag = '<script src="/static/vendor/leaflet/leaflet.js"></script>'

    valid = [s for s in stats if s.get("latitude") is not None and s.get("longitude") is not None]
    if not valid:
        return Response("<html><body><h2>暂无GPS数据</h2></body></html>", mimetype="text/html")

    center_lat = sum(s["latitude"] for s in valid) / len(valid)
    center_lon = sum(s["longitude"] for s in valid) / len(valid)

    markers = []
    for s in valid:
        lat = s["latitude"]
        lon = s["longitude"]
        count = s.get("count", 0)
        country = (s.get("country") or "").replace("'", "\\'").replace('"', '\\"')
        province = (s.get("province") or "").replace("'", "\\'").replace('"', '\\"')
        city = (s.get("city") or "").replace("'", "\\'").replace('"', '\\"')
        color = "#e74c3c" if count > 3000 else "#e67e22" if count > 500 else "#f1c40f" if count > 100 else "#3498db"
        radius = min(5 + count * 0.3, 25)
        markers.append(
            f'    {{lat:{lat},lng:{lon},count:{count},color:"{color}",r:{radius},'
            f'country:"{country}",province:"{province}",city:"{city}"}}'
        )
    markers_js = ",\n".join(markers)

    html = f"""<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8"/>
{css_tag}
<style>*{{margin:0;padding:0;box-sizing:border-box}}html,body,#map{{width:100%;height:100%}}.legend{{position:absolute;bottom:20px;left:20px;z-index:1000;background:#fff;padding:10px 14px;border-radius:6px;box-shadow:0 2px 8px rgba(0,0,0,.2);font-family:sans-serif;font-size:12px;line-height:1.6}}.legend b{{display:block;margin-bottom:4px;font-size:13px}}.leaflet-popup-content a{{cursor:pointer}}</style>
</head><body>
<div id="map"></div>
<div class="legend"><b>照片数量</b><span style="color:#3498db">●</span> 1-100<br><span style="color:#f1c40f">●</span> 101-500<br><span style="color:#e67e22">●</span> 501-3000<br><span style="color:#e74c3c">●</span> >3000</div>
{js_tag}
<script>
var map=L.map('map').setView([{center_lat},{center_lon}],5);
// 离线瓦片（zoom 3-9）
L.tileLayer('/static/vendor/map-tiles/{{z}}/{{x}}/{{y}}.png',{{maxZoom:9,minZoom:1,attribution:'&copy; 高德(离线)',errorTileUrl:''}}).addTo(map);
// 在线瓦片（zoom 10+）
L.tileLayer('https://webrd0{{s}}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={{x}}&y={{y}}&z={{z}}',{{subdomains:['1','2','3','4'],attribution:'&copy; 高德地图',maxZoom:18,minZoom:10}}).addTo(map);
var data=[{markers_js}];
data.forEach(function(d){{
  var mk=L.circleMarker([d.lat,d.lng],{{radius:d.r,fillColor:d.color,color:d.color,fillOpacity:.7,weight:2}});
  mk.bindPopup('<div style="font-family:sans-serif;min-width:140px"><b>'+d.country+' '+d.province+' '+d.city+'</b><br>照片: '+d.count+'<br><a href="#" id="geoLink" style="color:#3498db;cursor:pointer">查看此位置图片</a></div>');
  mk.on('popupopen',function(e){{
    var link=e.popup.getElement().querySelector('#geoLink');
    if(link)link.onclick=function(ev){{ev.preventDefault();window.parent.postMessage({{type:'geoFilter',country:d.country,province:d.province,city:d.city}},'*');}};
  }});
  mk.addTo(map);
}});
</script>
</body></html>"""

    return Response(html, mimetype="text/html")
@bp.route("/parse", methods=["POST"])
def parse_gps():
    """批量解析图片GPS。"""
    from web.tasks.classify_task import ClassifyTask

    data = request.get_json(silent=True) or {}
    image_ids = data.get("image_ids")

    # 使用 GeoWorker 的逻辑，通过 task_manager 执行
    hub = _get_hub()
    task_mgr = _get_task_mgr()

    # 简化：直接同步执行（小批量）
    images = hub.db_manager.get_all_images()
    if image_ids:
        images = [img for img in images if img.id in image_ids]

    from core.geo_parser import GeoParser
    parser = GeoParser()
    found = 0
    skipped = 0

    # 批量查询已有 geo_location 记录
    existing_geo: dict[int, dict] = {}
    try:
        rows = hub.db_manager.conn.execute(
            "SELECT image_id, country, latitude, longitude FROM geo_locations"
        ).fetchall()
        for r in rows:
            existing_geo[r[0]] = {"country": r[1], "latitude": r[2], "longitude": r[3]}
    except Exception:
        pass

    for img in images:
        if not img.path or not img.id:
            continue

        existing = existing_geo.get(img.id)

        # 情况1: 有记录且有country → 跳过
        if existing and existing.get("country"):
            skipped += 1
            continue

        # 情况2: 有记录有坐标但无country → 重新逆地理编码
        if existing and existing.get("latitude") is not None:
            geo_info = parser.reverse_geocode(existing["latitude"], existing["longitude"])
            hub.db_manager.upsert_geo_location(
                img.id, geo_info.get("country"), geo_info.get("province"),
                geo_info.get("city"), existing["latitude"], existing["longitude"],
                is_manual=False,
            )
            if geo_info.get("country"):
                found += 1
            continue

        # 情况3: 有记录但无坐标 → 跳过
        if existing:
            skipped += 1
            continue

        # 情况4: 无记录 → 从EXIF解析
        gps = parser.parse_gps_from_exif(img.path)
        if gps:
            geo_info = parser.reverse_geocode(gps["latitude"], gps["longitude"])
            hub.db_manager.upsert_geo_location(
                img.id, geo_info.get("country"), geo_info.get("province"),
                geo_info.get("city"), gps["latitude"], gps["longitude"],
                is_manual=False,
            )
            found += 1
        else:
            hub.db_manager.upsert_geo_location(
                img.id, None, None, None, None, None, is_manual=False,
            )

    return ok({"processed": len(images), "geo_found": found, "skipped": skipped})


@bp.route("/auto-tag", methods=["POST"])
def auto_tag():
    """启动自动打标任务（异步，带进度）。"""
    from web.tasks.auto_tag_task import AutoTagTask

    task_id = _get_task_mgr().submit(AutoTagTask())
    return ok({"task_id": task_id})
