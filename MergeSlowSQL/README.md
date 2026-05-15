# MergeSlowSQL

将慢 SQL 导出的 CSV 归并成按 SQL 结构聚合的结果文件。

## 功能

- 将 SQL 中的数字参数替换为 `?`
- 将 SQL 中的字符串参数替换为 `'?'`
- 将 `IN (...)` 的参数列表统一归并为 `IN(?)`
- 将分表名中的数字或日期后缀替换为 `?`
- 对相同结构的 SQL 统计次数
- 对 `执行时间(秒)`、`Rows_examined`、`Rows_sent` 计算平均值
- `平均执行时间(秒)` 保留两位小数
- `平均Rows_examined`、`平均Rows_sent` 四舍五入为整数
- 按 SQL 次数倒序输出 CSV

## 用法

```bash
cd MergeSlowSQL
python3 main.py test.csv
```

指定输出文件：

```bash
python3 main.py test.csv -o test_merged.csv
```

输出列：

- `归并SQL`
- `次数`
- `平均执行时间(秒)`
- `平均Rows_examined`
- `平均Rows_sent`
