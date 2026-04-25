#!/usr/bin/python3
# -*- coding: UTF-8 -*-
import argparse
import sys
import logging
import pymysql

# 配置日志
def setup_logging(verbose=0):
    """
    配置日志系统
    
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
        handlers=[
            # logging.FileHandler("main.log"),  # 将日志输出到文件
            logging.StreamHandler()  # 同时将日志输出到控制台
        ],
    )


def check_column_exists(
    cursor, db_name: str, table_name: str, column_name: str
) -> bool:
    """
    检查数据表中是否存在指定的字段

    Args:
        cursor: 数据库游标
        db_name: 数据库名
        table_name: 表名
        column_name: 字段名

    Returns:
        bool: 字段是否存在
    """
    sql = """
        SELECT COUNT(*)
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = %s
        AND TABLE_NAME = %s
        AND COLUMN_NAME = %s
    """
    cursor.execute(sql, (db_name, table_name, column_name))
    result = cursor.fetchone()
    return result[0] > 0


def print_progress(current, total, prefix='', suffix='', length=50, fill='█'):
    """
    显示进度条
    
    Args:
        current: 当前进度
        total: 总数
        prefix: 前缀文字
        suffix: 后缀文字
        length: 进度条长度
        fill: 进度条填充字符
    """
    percent = ("{0:.1f}").format(100 * (current / float(total)))
    filled_length = int(length * current // total)
    bar = fill * filled_length + '-' * (length - filled_length)
    sys.stdout.write(f'\r{prefix} |{bar}| {percent}% {suffix}')
    sys.stdout.flush()
    if current == total:
        print()


def create_table(host, port, user, passwd, db_pre, tb_pre, db_num, tb_num):
    """
    创建数据库表

    根据提供的参数，在指定的数据库中创建表。
    使用模板表(db_pre0.tb_pre0)作为基础，创建多个相同结构的表。

    Args:
        host (str): 数据库主机地址
        port (int): 数据库端口
        user (str): 数据库用户名
        passwd (str): 数据库密码
        db_pre (str): 数据库名称前缀
        tb_pre (str): 表名前缀
        db_num (int): 要创建的数据库数量
        tb_num (int): 每个数据库中要创建的表数量

    Returns:
        None
    """
    tb_template = db_pre + "0." + tb_pre + "0"
    total_tables = db_num * tb_num
    current_progress = 0

    print_progress(current_progress, total_tables, prefix='创建表进度:', suffix='完成', length=50)

    for db_idx in range(db_num):
        db_name = db_pre + str(db_idx)
        db_con = pymysql.connect(
            host=host,
            user=user,
            password=passwd,
            database=db_name,
            port=port,
            charset="utf8",
        )
        db_cur = db_con.cursor()

        for tb_idx in range(tb_num):
            new_tb = db_name + "." + tb_pre + str(tb_idx)
            if new_tb == tb_template:
                current_progress += 1
                print_progress(current_progress, total_tables, prefix='创建表进度:', suffix='完成', length=50)
                continue
            sql = "create table if not exists " + new_tb + " like " + tb_template
            logging.info(sql)
            try:
                db_cur.execute(sql)
                db_con.commit()
            except pymysql.Error as err:
                logging.error(f"MySQL Error: {err}")

            current_progress += 1
            print_progress(current_progress, total_tables, prefix='创建表进度:', suffix='完成', length=50)

        db_cur.close()
        db_con.close()


def update_table(host, port, user, passwd, db_pre, tb_pre, db_num, tb_num):
    """
    更新数据库表结构

    根据提供的参数，在指定的数据库中的表中添加'status'字段。
    检查每个表是否已存在该字段，如不存在则添加。

    Args:
        host (str): 数据库主机地址
        port (int): 数据库端口
        user (str): 数据库用户名
        passwd (str): 数据库密码
        db_pre (str): 数据库名称前缀
        tb_pre (str): 表名前缀
        db_num (int): 要更新的数据库数量
        tb_num (int): 每个数据库中要更新的表数量

    Returns:
        None
    """
    total_tables = db_num * tb_num
    current_progress = 0

    print_progress(current_progress, total_tables, prefix='更新表进度:', suffix='完成', length=50)

    for db_idx in range(db_num):
        db_name = db_pre + str(db_idx)
        db_con = pymysql.connect(
            host=host,
            user=user,
            password=passwd,
            database=db_name,
            port=port,
            charset="utf8",
        )
        db_cur = db_con.cursor()

        tb_idx = 0
        while tb_idx < tb_num:
            table_name = tb_pre + str(tb_idx)
            if check_column_exists(db_cur, db_name, table_name, "status"):
                tb_idx += 1
                logging.info(f"field already exists in {table_name}")
                current_progress += 1
                print_progress(current_progress, total_tables, prefix='更新表进度:', suffix='完成', length=50)
                continue

            new_tb = db_name + "." + tb_pre + str(tb_idx)
            sql = (
                "alter table "
                + new_tb
                + " add column `status` tinyint(4) NOT NULL DEFAULT '0' COMMENT '0:正常 -1:卸载 -2:长时间未活跃'"
            )
            logging.info(sql)
            try:
                db_cur.execute(sql)
                db_con.commit()
            except pymysql.Error as err:
                logging.error(f"MySQL Error: {err}")
                # 唯一字段冲突
                if err.args[0] == 1062:
                    current_progress += 1
                    print_progress(current_progress, total_tables, prefix='更新表进度:', suffix='完成', length=50)
                    continue
                # Unknown table 表不存在
                if err.args[0] == 1051:
                    current_progress += 1
                    print_progress(current_progress, total_tables, prefix='更新表进度:', suffix='完成', length=50)
                    continue

            tb_idx = tb_idx + 1
            current_progress += 1
            print_progress(current_progress, total_tables, prefix='更新表进度:', suffix='完成', length=50)

        db_cur.close()
        db_con.close()


def delete_table(host, port, user, passwd, db_pre, tb_pre, db_num, tb_num):
    """
    删除数据库表

    根据提供的参数，在指定的数据库中删除表。

    """
    total_tables = db_num * tb_num
    current_progress = 0

    print_progress(current_progress, total_tables, prefix='删除表进度:', suffix='完成', length=50)

    for db_idx in range(db_num):
        db_name = db_pre + str(db_idx)
        db_con = pymysql.connect(
            host=host,
            user=user,
            password=passwd,
            database=db_name,
            port=port,
            charset="utf8",
        )
        db_cur = db_con.cursor()

        for tb_idx in range(tb_num):
            tb_name = db_name + "." + tb_pre + str(tb_idx)
            sql = "drop table if exists " + tb_name
            logging.info(sql)
            try:
                db_cur.execute(sql)
                db_con.commit()
            except pymysql.Error as err:
                logging.error(f"MySQL Error: {err}")

            current_progress += 1
            print_progress(current_progress, total_tables, prefix='删除表进度:', suffix='完成', length=50)

        db_cur.close()
        db_con.close()


def main():
    """
    主函数，解析命令行参数并执行相应的操作。

    根据提供的参数，执行创建表、更新表字段或删除表的操作。


    """
    parser = argparse.ArgumentParser(
        description="MySQL 分库分表，新建表、修改字段、删除表工具"
    )

    parser.add_argument("--create", action="store_true", help="创建表")
    parser.add_argument("--update", action="store_true", help="更新表字段")
    parser.add_argument("--delete", action="store_true", help="删除表")
    parser.add_argument("-v", "--verbose", action="count", default=0,
                       help="输出详细日志(-v=INFO级别，-vv=DEBUG级别)")

    parser.add_argument("--host", type=str, default="", help="数据库主机地址")
    parser.add_argument("--port", type=int, default=3306, help="数据库端口")
    parser.add_argument("--user", type=str, default="", help="数据库用户名")
    parser.add_argument("--passwd", type=str, default="", help="数据库密码")
    parser.add_argument("--db_pre", type=str, default="", help="数据库名前缀")
    parser.add_argument("--tb_pre", type=str, default="", help="表名前缀")
    parser.add_argument("--db_num", type=int, default=1, help="数据库数量(分库数)")
    parser.add_argument( "--tb_num", type=int, default=1, help="表数量(分表数)")

    args = parser.parse_args()

    # 配置日志
    setup_logging(args.verbose)

    host = args.host
    port = args.port
    user = args.user
    passwd = args.passwd
    db_pre = args.db_pre
    tb_pre = args.tb_pre
    db_num = args.db_num
    tb_num = args.tb_num

    if args.create:
        create_table(host, port, user, passwd, db_pre, tb_pre, db_num, tb_num)
        sys.exit(0)
    elif args.update:
        update_table(host, port, user, passwd, db_pre, tb_pre, db_num, tb_num)
        sys.exit(0)
    elif args.delete:
        delete_table(host, port, user, passwd, db_pre, tb_pre, db_num, tb_num)
        sys.exit(0)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
