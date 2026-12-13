"""春节日期：用于限定福袋的发放时间。"""

from datetime import date, timedelta

# 正月初一的公历日期
NEW_YEAR_DAYS = {
    2027: (2, 6), 2028: (1, 26), 2029: (2, 13), 2030: (2, 3), 2031: (1, 23), 2032: (2, 11),
    2033: (1, 31), 2034: (2, 19), 2035: (2, 8), 2036: (1, 28),
}


def is_spring_festival(day: date) -> bool:
    """是否在除夕至正月初七期间"""
    if day.year not in NEW_YEAR_DAYS:
        return False
    first = date(day.year, *NEW_YEAR_DAYS[day.year])
    return first - timedelta(days=1) <= day <= first + timedelta(days=6)
