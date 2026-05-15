#!/usr/bin/python3
# -*- coding: UTF-8 -*-
"""归并慢 SQL CSV 中结构相同的语句。"""

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable


SQL_COLUMN = "SQL"
EXEC_TIME_COLUMN = "执行时间(秒)"
ROWS_EXAMINED_COLUMN = "Rows_examined"
ROWS_SENT_COLUMN = "Rows_sent"

NUMBER_PATTERN = re.compile(r"(?<![\w$])[-+]?\d+(?:\.\d+)?(?![\w$])")
IDENTIFIER_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
IDENTIFIER_DIGIT_PATTERN = re.compile(r"\d+")


@dataclass
class AggregateStats:
    """同类 SQL 的聚合统计。"""

    normalized_sql: str
    count: int = 0
    exec_time_sum: float = 0.0
    rows_examined_sum: float = 0.0
    rows_sent_sum: float = 0.0

    def add(self, exec_time: float, rows_examined: float, rows_sent: float) -> None:
        """累加一条记录。"""
        self.count += 1
        self.exec_time_sum += exec_time
        self.rows_examined_sum += rows_examined
        self.rows_sent_sum += rows_sent

    def to_row(self) -> dict[str, str]:
        """导出为 CSV 行。"""
        return {
            "归并SQL": self.normalized_sql,
            "次数": str(self.count),
            "平均执行时间(秒)": format_exec_time(self.exec_time_sum / self.count),
            "平均Rows_examined": format_rounded_int(self.rows_examined_sum / self.count),
            "平均Rows_sent": format_rounded_int(self.rows_sent_sum / self.count),
        }


@dataclass(frozen=True)
class Token:
    """SQL token。"""

    kind: str
    text: str


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="归并慢 SQL CSV 中结构相同的语句")
    parser.add_argument("input_csv", type=Path, help="输入 CSV 文件路径")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="输出 CSV 文件路径，默认在输入文件旁边生成 *_merged.csv",
    )
    return parser.parse_args()


def format_exec_time(value: float) -> str:
    """耗时保留两位小数。"""
    return f"{value:.2f}"


def format_rounded_int(value: float) -> str:
    """四舍五入为整数。"""
    return str(int(round(value)))


def normalize_sql(sql: str) -> str:
    """将 SQL 归一化为可比较的结构形式。"""
    stripped_sql = sql.strip()
    string_replaced = replace_string_literals(stripped_sql)
    number_replaced = NUMBER_PATTERN.sub("?", string_replaced)
    tokens = tokenize_sql(number_replaced)
    collapsed_tokens = collapse_in_lists(tokens)
    return render_tokens(collapsed_tokens)


def replace_string_literals(sql: str) -> str:
    """将字符串字面量替换为 '?'。"""
    result: list[str] = []
    index = 0
    length = len(sql)

    while index < length:
        char = sql[index]
        if char != "'":
            result.append(char)
            index += 1
            continue

        result.append("'?'")
        index += 1
        while index < length:
            current = sql[index]
            if current == "\\":
                index += 2
                continue
            if current == "'":
                if index + 1 < length and sql[index + 1] == "'":
                    index += 2
                    continue
                index += 1
                break
            index += 1

    return "".join(result)


def tokenize_sql(sql: str) -> list[Token]:
    """将 SQL 拆分为 token。"""
    tokens: list[Token] = []
    index = 0
    length = len(sql)

    while index < length:
        char = sql[index]

        if char.isspace():
            index += 1
            continue

        if char == "'":
            if sql[index : index + 3] == "'?'":
                tokens.append(Token("placeholder", "'?'"))
                index += 3
                continue

        if char == "?":
            tokens.append(Token("placeholder", "?"))
            index += 1
            continue

        if char == "`":
            end_index = index + 1
            while end_index < length and sql[end_index] != "`":
                end_index += 1

            identifier = sql[index + 1 : end_index].strip().lower()
            if identifier:
                tokens.append(Token("word", identifier))
            index = min(end_index + 1, length)
            continue

        identifier_match = IDENTIFIER_PATTERN.match(sql, index)
        if identifier_match:
            text = normalize_identifier(identifier_match.group(0))
            tokens.append(Token("word", text))
            index = identifier_match.end()
            continue

        if char in "(),.;":
            tokens.append(Token("punct", char))
            index += 1
            continue

        if char in "<>!=" and index + 1 < length:
            combined = sql[index : index + 2]
            if combined in {"<=", ">=", "!=", "<>"}:
                tokens.append(Token("operator", combined))
                index += 2
                continue

        tokens.append(Token("operator", char))
        index += 1

    return tokens


def normalize_identifier(identifier: str) -> str:
    """归一化标识符，将分表名中的数字段折叠为 ?。"""
    lowered = identifier.lower()
    return IDENTIFIER_DIGIT_PATTERN.sub("?", lowered)


def collapse_in_lists(tokens: list[Token]) -> list[Token]:
    """将 IN 多值列表统一折叠为 IN(?)。"""
    collapsed: list[Token] = []
    index = 0
    total = len(tokens)

    while index < total:
        token = tokens[index]
        if token.kind == "word" and token.text == "in" and index + 1 < total:
            end_index = match_placeholder_list(tokens, index + 1)
            if end_index is not None:
                collapsed.append(Token("word", "in(?)"))
                index = end_index + 1
                continue

        collapsed.append(token)
        index += 1

    return collapsed


def match_placeholder_list(tokens: list[Token], start_index: int) -> int | None:
    """判断从左括号开始是否为纯占位符 IN 列表，允许末尾截断。"""
    if tokens[start_index].text != "(":
        return None

    index = start_index + 1
    placeholder_count = 0
    expect_placeholder = True

    while index < len(tokens):
        token = tokens[index]
        if expect_placeholder:
            if token.kind != "placeholder":
                return None
            placeholder_count += 1
            expect_placeholder = False
            index += 1
            continue

        if token.text == ",":
            expect_placeholder = True
            index += 1
            continue

        if token.text == ")":
            return index if placeholder_count > 0 else None

        return None

    if placeholder_count > 0 and not expect_placeholder:
        return len(tokens) - 1

    return None


def render_tokens(tokens: Iterable[Token]) -> str:
    """按统一格式拼接 token。"""
    parts: list[str] = []
    previous_text = ""

    for token in tokens:
        text = token.text
        if not parts:
            parts.append(text)
            previous_text = text
            continue

        if should_add_space(previous_text, text):
            parts.append(" ")
        parts.append(text)
        previous_text = text

    return "".join(parts)


def should_add_space(previous: str, current: str) -> bool:
    """决定 token 之间是否补空格。"""
    if current in {",", ")", ".", ";"}:
        return False
    if previous in {"(", "."}:
        return False
    if previous == ",":
        return current != ")"
    if current == "(":
        return False
    return True


def read_rows(input_csv: Path) -> list[dict[str, str]]:
    """读取输入 CSV。"""
    with input_csv.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return list(reader)


def build_output_path(input_csv: Path, output_csv: Path | None) -> Path:
    """构造输出文件路径。"""
    if output_csv is not None:
        return output_csv
    return input_csv.with_name(f"{input_csv.stem}_merged.csv")


def aggregate_rows(rows: list[dict[str, str]]) -> list[AggregateStats]:
    """按归并 SQL 聚合统计。"""
    grouped: dict[str, AggregateStats] = {}

    for row in rows:
        sql = row[SQL_COLUMN]
        normalized_sql = normalize_sql(sql)

        stats = grouped.get(normalized_sql)
        if stats is None:
            stats = AggregateStats(normalized_sql=normalized_sql)
            grouped[normalized_sql] = stats

        stats.add(
            exec_time=float(row[EXEC_TIME_COLUMN]),
            rows_examined=float(row[ROWS_EXAMINED_COLUMN]),
            rows_sent=float(row[ROWS_SENT_COLUMN]),
        )

    return sorted(grouped.values(), key=lambda item: (-item.count, item.normalized_sql))


def write_rows(output_csv: Path, aggregated_rows: list[AggregateStats]) -> None:
    """写出结果 CSV。"""
    fieldnames = [
        "归并SQL",
        "次数",
        "平均执行时间(秒)",
        "平均Rows_examined",
        "平均Rows_sent",
    ]

    with output_csv.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for item in aggregated_rows:
            writer.writerow(item.to_row())


def main() -> None:
    """程序入口。"""
    args = parse_args()
    rows = read_rows(args.input_csv)
    aggregated_rows = aggregate_rows(rows)
    output_csv = build_output_path(args.input_csv, args.output)
    write_rows(output_csv, aggregated_rows)
    print(f"已输出 {len(aggregated_rows)} 条归并结果到: {output_csv}")


if __name__ == "__main__":
    main()
