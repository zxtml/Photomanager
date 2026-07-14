"""时间轴与时间树 API 蓝图。"""

from __future__ import annotations

from flask import Blueprint, request

from web.errors import ok

bp = Blueprint("timeline", __name__, url_prefix="/api/v1/timeline")


def _get_hub():
    from flask import current_app
    return current_app.config["service_hub"]


@bp.route("/years", methods=["GET"])
def get_years():
    """所有年份。"""
    hub = _get_hub()
    years = hub.db_manager.get_distinct_years()
    return ok({"years": years})


@bp.route("/years/<year>/months", methods=["GET"])
def get_months(year):
    """指定年份的月份。"""
    hub = _get_hub()
    months = hub.db_manager.get_distinct_months(year)
    return ok({"year": year, "months": months})


@bp.route("/years/<year>/months/<month>/days", methods=["GET"])
def get_days(year, month):
    """指定年月的日期。"""
    hub = _get_hub()
    days = hub.db_manager.get_distinct_days(year, month)
    return ok({"year": year, "month": month, "days": days})


@bp.route("/distribution", methods=["GET"])
def distribution():
    """时间分布统计。

    Query: granularity=month/day/year
    """
    hub = _get_hub()
    granularity = request.args.get("granularity", "month")
    images = hub.db_manager.get_all_images()

    groups: dict[str, int] = {}
    for img in images:
        if not img.shoot_time:
            continue
        time_str = img.shoot_time
        if granularity == "year":
            key = time_str[:4] if len(time_str) >= 4 else "未知"
        elif granularity == "month":
            key = time_str[:7] if len(time_str) >= 7 else "未知"
        elif granularity == "day":
            key = time_str[:10] if len(time_str) >= 10 else "未知"
        else:
            key = time_str[:7]

        groups[key] = groups.get(key, 0) + 1

    sorted_groups = dict(sorted(groups.items()))
    return ok({"granularity": granularity, "distribution": sorted_groups})
