# MySQLTool

面向 MySQL 分库分表场景的脚本集合，目前包含三个工具：

- `CreateAlterTables`：批量创建、修改、删除分库分表。
- `CompressTables`：按时间规则批量压缩 InnoDB 分表。
- `MergeSlowSQL`：归并慢 SQL CSV 中结构相同的语句并输出聚合结果。

## 环境要求

- Python 3.9+
- MySQL 5.7 / 8.0

建议安装依赖：

```bash
pip3 install pymysql pyyaml requests
```

并确保本机已安装 Percona Toolkit 中的 `pt-online-schema-change`。

## 目录说明

```text
.
├── CreateAlterTables/
│   └── main.py
├── CompressTables/
│   ├── config.yml
│   ├── dbhandler.py
│   ├── dbname.py
│   ├── main.py
│   ├── message.py
│   └── timeperiod.py
├── MergeSlowSQL/
│   ├── main.py
│   ├── README.md
│   └── test.csv
```

## CreateAlterTables

`CreateAlterTables` 用于批量操作分库分表结构，适合初始化大量分表、统一加字段、清理历史表。

### 功能

- 批量创建表：基于模板表复制结构
- 批量更新表：按条件为表增加字段
- 批量删除表
- 控制台进度条展示执行进度

### 运行方式

```bash
cd CreateAlterTables
python3 main.py --create \
  --host 127.0.0.1 \
  --port 3306 \
  --user root \
  --passwd your_password \
  --db_pre app_db_ \
  --tb_pre orders_ \
  --db_num 8 \
  --tb_num 32 \
  -v
```

常用模式：

- 创建表：`--create`
- 更新表结构：`--update`
- 删除表：`--delete`

常用参数：

- `--host`：数据库地址
- `--port`：数据库端口
- `--user`：数据库用户名
- `--passwd`：数据库密码
- `--db_pre`：库名前缀
- `--tb_pre`：表名前缀
- `--db_num`：分库数量
- `--tb_num`：每个库的分表数量
- `-v` / `-vv`：日志级别

### 当前实现说明

- 创建表使用 `db_pre0.tb_pre0` 作为模板表。
- 更新表示例逻辑为：为目标表补充 `status` 字段。
- 删除表使用 `DROP TABLE IF EXISTS`。

如果你的业务字段或模板规则不同，建议先修改 `CreateAlterTables/main.py` 中对应逻辑，再执行。

## CompressTables

`CompressTables` 用于压缩按时间分表的 InnoDB 表，适合历史表归档、冷数据降存储等场景。

### 功能

- 支持单库多表、多库多表
- 支持顺序遍历分库
- 支持按月份取模路由到单个分库
- 支持按 `day/week/month/year` 回推历史时间
- 支持长时间执行后的轮询确认
- 支持企业微信 webhook 通知

### 配置

执行前先编辑 `CompressTables/config.yml`。

关键字段说明：

- `environment`：环境名称，仅用于通知展示
- `timeout_s`：单张表压缩最长等待时间，单位秒
- `pt_osc.binary`：`pt-online-schema-change` 可执行文件路径
- `pt_osc.extra_args`：传给 `pt-online-schema-change` 的额外参数列表
- `notification.webhook_url`：企业微信机器人 webhook，留空则不通知
- `notification.success`：是否发送成功通知，`1` 为发送，`0` 为不发送
- `database`：MySQL 连接信息
- `compress`：需要执行的项目列表
- `<project>.db_pre`：库名或库名前缀
- `<project>.db_num`：分库数量，单库填 `1`
- `<project>.db_sharding`：分库策略，支持 `sequential` 和 `time_mod`
- `<project>.tb_pre`：表名前缀
- `<project>.tb_format`：时间格式，例如月表 `%Y%m`、日表 `%Y%m%d`
- `<project>.period`：时间回推周期，支持 `day/week/month/year`
- `<project>.startTimeAgo`：从多少个周期前开始执行
- `<project>.execCount`：连续处理多少个周期

### 运行方式

```bash
cd CompressTables
python3 main.py config.yml -v
```

日志级别：

- 默认：`WARNING`
- `-v`：`INFO`
- `-vv`：`DEBUG`

### 示例

`config.yml` 中已经提供了以下示例项目：

- `sample_monthly_project`
- `sample_dailyy_project`
- `sample_yearly_project`

### 注意事项

- 压缩 SQL 为：
- 压缩通过 `pt-online-schema-change` 执行，核心参数等价于：

```bash
pt-online-schema-change \
  --alter "ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=8" \
  --execute \
  h=127.0.0.1,P=3306,u=user,p=password,D=db_name,t=table_name
```

- 脚本执行前会先检查本机是否安装 `pt-online-schema-change`。
- 脚本会校验目标表是否为 `InnoDB`，且是否存在 `PRIMARY KEY`。
- 每张表都会先执行一次 `--dry-run`，确认通过后再执行正式 `--execute`。
- 请确认目标实例、表引擎、主键条件、表空间设置均满足 `pt-online-schema-change` 与压缩要求。
- 大表压缩耗时较长，建议先在测试环境验证，并按需调整 `pt_osc.extra_args`。
- 请预留 `pt-online-schema-change` 所需权限，例如创建触发器、创建临时表、重命名表等。

## 开源使用建议

- 不要提交真实数据库连接信息和 webhook。
- 先在测试环境执行，确认分库分表命名规则正确。
- 建议对大批量变更分批执行，避免长事务或锁表影响业务。

## MergeSlowSQL

`MergeSlowSQL` 用于归并慢 SQL 导出文件中结构相同的语句，适合分析高频慢查询模板。

### 功能

- 将数字参数替换为 `?`
- 将字符串参数替换为 `'?'`
- 将 `IN` 参数列表统一归并为 `IN(?)`
- 将分表名中的数字或日期后缀替换为 `?`
- 对相同结构 SQL 统计出现次数
- 对 `执行时间(秒)`、`Rows_examined`、`Rows_sent` 计算平均值
- 按次数倒序输出 CSV

### 运行方式

```bash
cd MergeSlowSQL
python3 main.py test.csv
```

如需指定输出文件：

```bash
python3 main.py test.csv -o test_merged.csv
```
