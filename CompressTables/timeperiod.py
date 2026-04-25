"""时间周期计算。"""

import calendar
from datetime import datetime, timedelta


def get_past_timestamp(period: str, index: int) -> int:
    """
    根据分表周期计算过去某个时间点的时间戳。

    Args:
        period: 周期，支持 day/week/month/year
        index: 往前推多少个周期

    Returns:
        int: 目标时间戳
    """
    now = datetime.now()

    if period == "day":
        target_time = now - timedelta(days=index)
    elif period == "week":
        target_time = now - timedelta(weeks=index)
    elif period == "month":
        year = now.year
        month = now.month - index
        while month <= 0:
            month += 12
            year -= 1

        last_day = calendar.monthrange(year, month)[1]
        day = min(now.day, last_day)
        target_time = now.replace(year=year, month=month, day=day)
    elif period == "year":
        year = now.year - index
        if now.month == 2 and now.day == 29 and not calendar.isleap(year):
            day = 28
        else:
            day = now.day
        target_time = now.replace(year=year, day=day)
    else:
        raise ValueError("invalid period, must be one of: day, week, month, year")

    return int(target_time.timestamp())
