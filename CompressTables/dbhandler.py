"""数据库操作辅助函数。"""

import logging
import time
from datetime import datetime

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


def poll_compressing_result(
    db_conn: pymysql.Connection,
    table_name: str,
    start_timestamp: int,
    timeout: int,
) -> tuple[bool, str]:
    """
    轮询压缩结果，处理长时间执行导致连接断开的场景。

    Args:
        db_conn: 数据库连接
        table_name: 全限定表名
        start_timestamp: 开始执行时间戳
        timeout: 超时时间

    Returns:
        tuple[bool, str]: 是否成功、结果消息
    """
    success = False
    message = ""
    cursor = db_conn.cursor()

    try:
        while int(time.time()) - start_timestamp < timeout:
            result, err_code, message = is_table_compressed(table_name, cursor)
            if result:
                message = (
                    '执行成功\n>开始时间：<font color="comment">'
                    + datetime.fromtimestamp(start_timestamp).strftime("%Y-%m-%d %H:%M:%S")
                    + '</font>\n>结束时间：<font color="comment">'
                    + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    + "</font>"
                )
                success = True
                break

            if err_code == 0:
                logging.info("polling. compressing...")
                time.sleep(60)
                continue

            if err_code == 2013:
                cursor.close()
                db_conn.ping(reconnect=True)
                cursor = db_conn.cursor()
                logging.info("connection lost, reconnect success")
                continue

            logging.info(message)
            break
    finally:
        cursor.close()

    return success, message
