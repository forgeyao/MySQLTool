"""生成分库分表名称。"""

from datetime import datetime


def get_tb(tb_pre: str, timestamp: int, fmt: str = "") -> str:
    """
    获取表名。

    Args:
        tb_pre: 表名前缀
        timestamp: 时间戳
        fmt: 日期格式，月表例如 %Y%m，日表例如 %Y%m%d

    Returns:
        str: 表名
    """
    return tb_pre + datetime.fromtimestamp(timestamp).strftime(fmt)


def get_db(db_pre: str, db_num: int, timestamp: int) -> str:
    """
    获取库名。

    Args:
        db_pre: 库名前缀
        db_num: 分库数量
        timestamp: 时间戳

    Returns:
        str: 库名
    """
    if db_num <= 0:
        raise ValueError("db_num must be greater than 0")

    month = datetime.fromtimestamp(timestamp).month
    return db_pre + str(month % db_num)
