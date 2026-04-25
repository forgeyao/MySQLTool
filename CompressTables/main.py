#!/usr/bin/python3
# -*- coding: UTF-8 -*-
"""MySQL 分表压缩工具。"""

import argparse
import logging
import sys
from datetime import datetime
from typing import Any

import pymysql
import yaml

import dbhandler
import dbname
import message
import timeperiod


def setup_logging(verbose: int = 0) -> None:
    """
    配置日志系统。

    Args:
        verbose: 详细程度，0=WARNING，1=INFO，2=DEBUG
    """
    if verbose >= 2:
        level = logging.DEBUG
    elif verbose == 1:
        level = logging.INFO
    else:
        level = logging.WARNING

    logging.basicConfig(
        level=level,
        format="%(asctime)s|%(levelname)s|%(filename)s:%(lineno)d|%(message)s",
        handlers=[logging.StreamHandler()],
    )


def parse_args() -> argparse.Namespace:
    """
    解析命令行参数。

    Returns:
        argparse.Namespace: 参数对象
    """
    parser = argparse.ArgumentParser(description="MySQL 分表压缩工具")
    parser.add_argument("config", type=str, help="YAML 配置文件路径")
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="输出详细日志(-v=INFO级别，-vv=DEBUG级别)",
    )
    return parser.parse_args()


def load_config(config_path: str) -> dict[str, Any]:
    """
    读取 YAML 配置文件。

    Args:
        config_path: 配置文件路径

    Returns:
        dict[str, Any]: 配置内容
    """
    with open(config_path, "r", encoding="utf-8") as file:
        return yaml.safe_load(file)


def build_compress_tables(config: dict[str, Any]) -> list[str]:
    """
    根据配置生成需要压缩的表列表。

    Args:
        config: 配置内容

    Returns:
        list[str]: 全限定表名列表
    """
    compress_tables: list[str] = []
    compress_projects = config["compress"]

    if not compress_projects:
        raise ValueError("config[compress] is empty")

    for project in compress_projects:
        logging.debug("project: %s, timeout_s: %s", project, config["timeout_s"])

        db_pre = config[project]["db_pre"]
        db_num = config[project]["db_num"]
        tb_pre = config[project]["tb_pre"]
        tb_format = config[project]["tb_format"]
        period = config[project]["period"]
        start_time_ago = config[project]["startTimeAgo"]
        exec_count = config[project]["execCount"]
        db_sharding = config[project].get("db_sharding", "sequential")

        for index in range(exec_count):
            compress_time = timeperiod.get_past_timestamp(period, start_time_ago + index)
            table_name = dbname.get_tb(tb_pre, compress_time, tb_format)

            if db_num <= 1:
                compress_tables.append(f"{db_pre}.{table_name}")
            elif db_sharding == "time_mod":
                database_name = dbname.get_db(db_pre, db_num, compress_time)
                compress_tables.append(f"{database_name}.{table_name}")
            else:
                for db_index in range(db_num):
                    compress_tables.append(f"{db_pre}{db_index}.{table_name}")

    return compress_tables


def get_notification_config(config: dict[str, Any]) -> tuple[str, str, int]:
    """
    提取通知配置。

    Args:
        config: 配置内容

    Returns:
        tuple[str, str, int]: environment, webhook, notify_success
    """
    environment = config["environment"]
    webhook = config["notification"]["webhook_url"]
    notify_success = config["notification"]["success"]
    return environment, webhook, notify_success


def get_database_config(config: dict[str, Any]) -> dict[str, Any]:
    """
    提取数据库连接配置。

    Args:
        config: 配置内容

    Returns:
        dict[str, Any]: 数据库连接参数
    """
    database_config = config["database"]
    return {
        "host": database_config["host"],
        "port": database_config["port"],
        "user": database_config["username"],
        "password": database_config["password"],
        "database": database_config["db"],
    }


def notify(webhook: str, environment: str, content: str, sql: str = "") -> None:
    """
    发送通知；未配置 webhook 时仅打印日志。

    Args:
        webhook: Webhook 地址
        environment: 环境标识
        content: 消息内容
        sql: 相关 SQL
    """
    if not webhook:
        logging.info("skip notification because webhook is empty")
        return
    message.send_msg_to_wechat(webhook, environment, content, sql)


def compress_tables(
    database_config: dict[str, Any],
    tables: list[str],
    webhook: str,
    environment: str,
    notify_success: int,
    timeout: int,
) -> int:
    """
    执行表压缩。

    Args:
        database_config: 数据库连接配置
        tables: 需要压缩的表
        webhook: 通知地址
        environment: 环境标识
        notify_success: 成功时是否通知
        timeout: 轮询超时时间

    Returns:
        int: 进程退出码
    """
    db_conn = pymysql.connect(**database_config)

    try:
        for table_name in tables:
            db_conn.ping(reconnect=True)
            cursor = db_conn.cursor()

            try:
                is_compressed, err_code, err_msg = dbhandler.is_table_compressed(
                    table_name, cursor
                )
                if err_code != 0:
                    logging.error("check compressed status failed: %s", err_msg)
                    notify(webhook, environment, err_msg, "")
                    return 1

                if is_compressed:
                    msg = f"Success. {table_name} is already compressed"
                    logging.info(msg)
                    notify(webhook, environment, msg, "")
                    continue

                start_time = datetime.now()
                start_text = start_time.strftime("%Y-%m-%d %H:%M:%S")
                sql = (
                    f"alter table {table_name} "
                    "row_format=compressed key_block_size=8"
                )
                logging.info("begin exec sql: %s", sql)

                try:
                    cursor.execute(sql)
                    db_conn.commit()
                    end_text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    logging.info("end exec sql")
                    if notify_success > 0:
                        msg = (
                            '成功\n>开始时间：<font color="comment">'
                            f"{start_text}"
                            '</font>\n>结束时间：<font color="comment">'
                            f"{end_text}</font>"
                        )
                        notify(webhook, environment, msg, sql)
                except pymysql.Error as err:
                    msg = f"MySQL Error: {err}"
                    logging.error(msg)
                    db_conn.ping(reconnect=True)
                    logging.info("reconnect success")

                    if err.args[0] == 2013:
                        success, poll_msg = dbhandler.poll_compressing_result(
                            db_conn,
                            table_name,
                            int(start_time.timestamp()),
                            timeout,
                        )
                        if success:
                            logging.info("polling success. %s", poll_msg)
                            notify(webhook, environment, poll_msg, sql)
                            continue
                        msg = poll_msg or msg

                    notify(webhook, environment, msg, sql)
                    return 1
            finally:
                cursor.close()
    finally:
        db_conn.close()

    logging.info("end")
    return 0


def main() -> None:
    """主函数。"""
    args = parse_args()
    setup_logging(args.verbose)

    try:
        config = load_config(args.config)
        environment, webhook, notify_success = get_notification_config(config)
        timeout = config["timeout_s"]
        tables = build_compress_tables(config)
        database_config = get_database_config(config)
    except (FileNotFoundError, yaml.YAMLError, KeyError, ValueError) as err:
        logging.error("load config failed: %s", err)
        sys.exit(1)

    if not tables:
        logging.error("no table to compress")
        notify(webhook, environment, "Error: no table to compress", "")
        sys.exit(1)

    logging.info("需要压缩的数据库表:")
    for table_name in tables:
        logging.info(" %s", table_name)

    sys.exit(
        compress_tables(
            database_config,
            tables,
            webhook,
            environment,
            notify_success,
            timeout,
        )
    )


if __name__ == "__main__":
    main()
