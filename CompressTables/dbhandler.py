"""数据库操作辅助函数。"""

import logging
from typing import Any

import pymysql


def is_table_compressed(
    full_table_name: str, cursor: pymysql.cursors.Cursor
) -> tuple[bool, int, str]:
    """
    判断表是否已压缩，避免重复执行压缩。

    Args:
        full_table_name: 全限定表名，格式为 database_name.table_name
        cursor: 数据库游标

    Returns:
        tuple[bool, int, str]: 是否已压缩、错误码、错误信息
    """
    try:
        database_name, table_name = full_table_name.split(".", maxsplit=1)
    except ValueError as err:
        message = (
            "full_table_name must be in the format "
            f"'database_name.table_name': {err}"
        )
        logging.error(message)
        return False, -1, message

    query = """
        SELECT TABLE_NAME, ROW_FORMAT
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = %s
        AND TABLE_NAME = %s
    """

    try:
        cursor.execute(query, (database_name, table_name))
        result = cursor.fetchone()
        return result is not None and result[1] == "Compressed", 0, ""
    except pymysql.Error as err:
        logging.error("is_table_compressed mysql error: %s", err)
        return False, err.args[0], str(err)


def get_table_metadata(
    full_table_name: str, cursor: pymysql.cursors.Cursor
) -> tuple[dict[str, Any] | None, int, str]:
    """
    查询表元数据。

    Args:
        full_table_name: 全限定表名，格式为 database_name.table_name
        cursor: 数据库游标

    Returns:
        tuple[dict[str, Any] | None, int, str]: 元数据、错误码、错误信息
    """
    try:
        database_name, table_name = full_table_name.split(".", maxsplit=1)
    except ValueError as err:
        message = (
            "full_table_name must be in the format "
            f"'database_name.table_name': {err}"
        )
        logging.error(message)
        return None, -1, message

    table_query = """
        SELECT ENGINE
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = %s
        AND TABLE_NAME = %s
    """
    primary_key_query = """
        SELECT COUNT(*)
        FROM INFORMATION_SCHEMA.STATISTICS
        WHERE TABLE_SCHEMA = %s
        AND TABLE_NAME = %s
        AND INDEX_NAME = 'PRIMARY'
    """

    try:
        cursor.execute(table_query, (database_name, table_name))
        table_result = cursor.fetchone()
        if table_result is None:
            return None, 0, f"table not found: {full_table_name}"

        cursor.execute(primary_key_query, (database_name, table_name))
        primary_key_result = cursor.fetchone()
        return {
            "engine": table_result[0],
            "has_primary_key": primary_key_result is not None and primary_key_result[0] > 0,
        }, 0, ""
    except pymysql.Error as err:
        logging.error("get_table_metadata mysql error: %s", err)
        return None, err.args[0], str(err)
