#!/usr/bin/python3
# -*- coding: UTF-8 -*-
"""MySQL 分表压缩工具。"""

import argparse
import logging
import os
import shlex
import shutil
import subprocess
import sys
from datetime import datetime
from typing import Any

import pymysql
import yaml

import dbhandler
import dbname
import message
import timeperiod


def normalize_subprocess_output(output: str | bytes | None) -> str:
    """
    统一 subprocess 输出类型，兼容 mypy 对 TimeoutExpired 的类型推断。

    Args:
        output: subprocess 输出

    Returns:
        str: 规范化后的文本
    """
    if output is None:
        return ""
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output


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


def get_pt_osc_config(config: dict[str, Any]) -> tuple[str, list[str]]:
    """
    提取 pt-online-schema-change 配置。

    Args:
        config: 配置内容

    Returns:
        tuple[str, list[str]]: 可执行文件路径、额外参数列表
    """
    pt_osc_config = config.get("pt_osc", {})
    binary = pt_osc_config.get("binary", "pt-online-schema-change")
    extra_args = pt_osc_config.get("extra_args", [])

    if not isinstance(binary, str) or not binary.strip():
        raise ValueError("config[pt_osc][binary] must be a non-empty string")
    if not isinstance(extra_args, list) or not all(
        isinstance(arg, str) and arg.strip() for arg in extra_args
    ):
        raise ValueError("config[pt_osc][extra_args] must be a list of strings")

    return binary, extra_args


def build_pt_osc_command(
    binary: str,
    extra_args: list[str],
    database_config: dict[str, Any],
    table_name: str,
    execute: bool,
) -> tuple[list[str], str]:
    """
    构造 pt-online-schema-change 命令。

    Args:
        binary: 可执行文件路径
        extra_args: 额外参数
        database_config: 数据库连接配置
        table_name: 全限定表名
        execute: 是否真实执行，False 时使用 --dry-run

    Returns:
        tuple[list[str], str]: 命令参数列表、脱敏后的日志命令
    """
    try:
        database_name, short_table_name = table_name.split(".", maxsplit=1)
    except ValueError as err:
        raise ValueError(
            f"table_name must be in the format database.table: {err}"
        ) from err

    dsn = (
        f"h={database_config['host']},P={database_config['port']},"
        f"u={database_config['user']},p={database_config['password']},"
        f"D={database_name},t={short_table_name}"
    )
    masked_dsn = (
        f"h={database_config['host']},P={database_config['port']},"
        f"u={database_config['user']},p=****,"
        f"D={database_name},t={short_table_name}"
    )

    mode_flag = "--execute" if execute else "--dry-run"

    command = [
        binary,
        "--alter=ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=8",
        mode_flag,
        *extra_args,
        dsn,
    ]
    masked_command = [
        binary,
        "--alter=ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=8",
        mode_flag,
        *extra_args,
        masked_dsn,
    ]
    return command, shlex.join(masked_command)


def check_pt_osc_binary(binary: str) -> tuple[bool, str]:
    """
    检查 pt-online-schema-change 是否已安装且可执行。

    Args:
        binary: 可执行文件路径或名称

    Returns:
        tuple[bool, str]: 是否可用、说明信息
    """
    resolved_path = shutil.which(binary)
    if resolved_path:
        return True, resolved_path

    if os.path.sep in binary and os.path.isfile(binary) and os.access(binary, os.X_OK):
        return True, binary

    return False, f"{binary} not found or not executable"


def run_pt_osc(
    binary: str,
    extra_args: list[str],
    database_config: dict[str, Any],
    table_name: str,
    timeout: int,
    execute: bool,
) -> tuple[bool, str, str]:
    """
    通过 pt-online-schema-change 执行表压缩。

    Args:
        binary: 可执行文件路径
        extra_args: 额外参数
        database_config: 数据库连接配置
        table_name: 全限定表名
        timeout: 执行超时秒数
        execute: 是否真实执行，False 时为 dry-run

    Returns:
        tuple[bool, str, str]: 是否成功、日志命令、输出信息
    """
    command, masked_command = build_pt_osc_command(
        binary, extra_args, database_config, table_name, execute
    )

    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return False, masked_command, f"{binary} not found"
    except subprocess.TimeoutExpired as err:
        stdout = normalize_subprocess_output(err.stdout).strip()
        stderr = normalize_subprocess_output(err.stderr).strip()
        output = "\n".join(part for part in [stdout, stderr] if part)
        if output:
            output = f"\n{output}"
        return False, masked_command, f"pt-online-schema-change timeout after {timeout}s{output}"

    output = "\n".join(
        part for part in [result.stdout.strip(), result.stderr.strip()] if part
    )
    if result.returncode != 0:
        return False, masked_command, output or "pt-online-schema-change failed"
    return True, masked_command, output


def validate_table_for_pt_osc(
    cursor: pymysql.cursors.Cursor,
    table_name: str,
) -> tuple[bool, str]:
    """
    校验目标表是否满足 pt-online-schema-change 的基本要求。

    Args:
        cursor: 数据库游标
        table_name: 全限定表名

    Returns:
        tuple[bool, str]: 是否通过、结果说明
    """
    metadata, err_code, err_msg = dbhandler.get_table_metadata(table_name, cursor)
    if err_code != 0:
        return False, err_msg
    if metadata is None:
        return False, err_msg or f"table metadata not found: {table_name}"
    if metadata["engine"] != "InnoDB":
        return False, f"{table_name} engine is {metadata['engine']}, expected InnoDB"
    if not metadata["has_primary_key"]:
        return False, f"{table_name} does not have a PRIMARY KEY"
    return True, ""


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
    pt_osc_binary: str,
    pt_osc_extra_args: list[str],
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
        pt_osc_binary: pt-online-schema-change 可执行文件
        pt_osc_extra_args: pt-online-schema-change 额外参数列表

    Returns:
        int: 进程退出码
    """
    available, pt_osc_check_message = check_pt_osc_binary(pt_osc_binary)
    if not available:
        logging.error("pt-online-schema-change check failed: %s", pt_osc_check_message)
        notify(webhook, environment, pt_osc_check_message, "")
        return 1
    logging.info("pt-online-schema-change found: %s", pt_osc_check_message)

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

                valid, validation_message = validate_table_for_pt_osc(cursor, table_name)
                if not valid:
                    logging.error("table validation failed: %s", validation_message)
                    notify(webhook, environment, validation_message, "")
                    return 1

                start_time = datetime.now()
                start_text = start_time.strftime("%Y-%m-%d %H:%M:%S")
                dry_run_success, dry_run_command, dry_run_output = run_pt_osc(
                    pt_osc_binary,
                    pt_osc_extra_args,
                    database_config,
                    table_name,
                    timeout,
                    False,
                )
                logging.info("begin dry-run command: %s", dry_run_command)
                if dry_run_output:
                    logging.info("pt-online-schema-change dry-run output:\n%s", dry_run_output)

                if not dry_run_success:
                    notify(
                        webhook,
                        environment,
                        dry_run_output or "pt-online-schema-change dry-run failed",
                        dry_run_command,
                    )
                    return 1

                success, sql, output = run_pt_osc(
                    pt_osc_binary,
                    pt_osc_extra_args,
                    database_config,
                    table_name,
                    timeout,
                    True,
                )
                logging.info("begin exec command: %s", sql)
                if output:
                    logging.info("pt-online-schema-change execute output:\n%s", output)

                if not success:
                    notify(webhook, environment, output or "pt-online-schema-change execute failed", sql)
                    return 1

                db_conn.ping(reconnect=True)
                is_compressed, err_code, err_msg = dbhandler.is_table_compressed(
                    table_name, cursor
                )
                if err_code != 0:
                    logging.error("check compressed status failed after pt-osc: %s", err_msg)
                    notify(webhook, environment, err_msg, sql)
                    return 1
                if not is_compressed:
                    msg = "pt-online-schema-change finished but row format is not Compressed"
                    logging.error(msg)
                    notify(webhook, environment, msg, sql)
                    return 1

                end_text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                logging.info("end exec command")
                if notify_success > 0:
                    msg = (
                        '成功\n>开始时间：<font color="comment">'
                        f"{start_text}"
                        '</font>\n>结束时间：<font color="comment">'
                        f"{end_text}</font>"
                    )
                    notify(webhook, environment, msg, sql)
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
        pt_osc_binary, pt_osc_extra_args = get_pt_osc_config(config)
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
            pt_osc_binary,
            pt_osc_extra_args,
        )
    )


if __name__ == "__main__":
    main()
