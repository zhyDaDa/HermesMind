import os
from datetime import datetime, timedelta, timezone
from typing import Optional, Union

""" 时间函数使用说明
关于时间认准以下函数(参数填空则为当前时间, 给int表示时间戳)：

- `get_time_str()`：返回一个人话表述的时间字符串，格式如 2026年1月21日(周三)14:53:26
- `get_time_int()`：返回当前时间戳，单位秒
- `get_time_datetime()`：返回当前时间的 datetime 对象，带时区信息
- `seconds_until()`：计算从现在到目标时间的秒数差
"""


def get_tz_offset_hours() -> int:
    """Configured timezone offset hours (default +8)."""
    return int(os.getenv("TIMEZONE_OFFSET_HOURS", "8"))


def get_tz_offset_str() -> str:
    """Offset string like +08:00 for SQL CONVERT_TZ."""
    offset = get_tz_offset_hours()
    sign = "+" if offset >= 0 else "-"
    return f"{sign}{abs(offset):02d}:00"


def get_tz() -> timezone:
    """Get project timezone from env TIMEZONE_OFFSET_HOURS (default +8)."""
    return timezone(timedelta(hours=get_tz_offset_hours()))


def now_tz() -> datetime:
    """Current aware datetime with configured timezone."""
    return datetime.now(tz=get_tz())


def now_weekday() -> str:
    """Current weekday name in chinese."""
    weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    return weekdays[now_tz().weekday()]


def make_datetime(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    """Create aware datetime in configured timezone."""
    return datetime(year, month, day, hour, minute, 0, tzinfo=get_tz())


def get_time_datetime(timestamp: Optional[int] = None) -> datetime:
    """当前时间的 datetime 对象，带时区信息"""
    return (
        now_tz()
        if timestamp is None
        else datetime.fromtimestamp(timestamp, tz=get_tz())
    )


def get_time_str(timestamp: Optional[int] = None) -> str:
    """一个人话表述的时间字符串，格式如 2026年1月21日(周三)14:53:26"""
    now = get_time_datetime(timestamp) if timestamp else now_tz()
    return f"{now.year}年{now.month}月{now.day}日({now_weekday()}){now.hour:02d}:{now.minute:02d}:{now.second:02d}"


def get_time_int(timestamp: Optional[int] = None) -> int:
    """时间戳"""
    now = get_time_datetime(timestamp) if timestamp else now_tz()
    return int(now.timestamp())


def seconds_until(
    target: Union[datetime, int], now: Optional[Union[datetime, int]] = None
) -> int:
    """Seconds from now to target.

    Supports two usage patterns:
    - `target` is a timezone-aware `datetime` and `now` is optionally a `datetime`.
    - `target` is an epoch `int` (seconds) and `now` is optionally an epoch `int`.
    """
    if isinstance(target, datetime):
        now_dt = now if isinstance(now, datetime) else now_tz()
        return int((target - now_dt).total_seconds())
    else:
        now_int = now if isinstance(now, int) else get_time_int()
        return int(target - now_int)


class TimeUtil:
    """时间工具类，参数可以填时间戳或空
    - get_time_str()：返回一个人话表述的时间字符串，格式如 2026年1月21日(周三)14:53:26
    - get_time_int()：返回当前时间戳，单位秒
    - get_time_datetime()：返回当前时间的 datetime 对象，带时区信息
    - seconds_until()：计算从现在到目标时间的秒数差
    """

    @staticmethod
    def get_time_str(timestamp: Optional[int] = None) -> str:
        return get_time_str(timestamp)

    @staticmethod
    def get_time_int(timestamp: Optional[int] = None) -> int:
        return get_time_int(timestamp)

    @staticmethod
    def get_time_datetime(timestamp: Optional[int] = None) -> datetime:
        return get_time_datetime(timestamp)

    @staticmethod
    def seconds_until(
        target: Union[datetime, int], now: Optional[Union[datetime, int]] = None
    ) -> int:
        return seconds_until(target, now)
