# Repository Guidelines

## Project Structure & Module Organization
This repository contains two standalone Python tools for MySQL sharding operations. `CreateAlterTables/main.py` handles bulk create, alter, and drop actions for sharded tables. `CompressTables/` contains the compression workflow: `main.py` is the CLI entrypoint, `config.yml` is the sample configuration, and helper modules such as `dbhandler.py`, `dbname.py`, `message.py`, and `timeperiod.py` hold reusable logic. There is no dedicated `tests/` or `assets/` directory at present.

## Build, Test, and Development Commands
Install dependencies before local work:

```bash
pip3 install pymysql pyyaml requests ruff mypy
```

Run the table management tool from the repo root:

```bash
python3 CreateAlterTables/main.py --create --host 127.0.0.1 --port 3306 --user root --passwd xxx --db_pre app_db_ --tb_pre orders_ --db_num 8 --tb_num 32 -v
```

Run the compression tool with the sample config:

```bash
python3 CompressTables/main.py CompressTables/config.yml -v
```

Run static checks before opening a PR:

```bash
ruff check CompressTables CreateAlterTables
mypy main.py dbhandler.py dbname.py message.py timeperiod.py  # run in CompressTables/
mypy main.py  # run in CreateAlterTables/
```

## Coding Style & Naming Conventions
Follow the existing Python style: 4-space indentation, `snake_case` for functions and variables, and short module names. Keep CLI scripts simple and favor small helper functions over deeply nested logic. Match the current logging format and use docstrings for non-trivial functions. Use `ruff check` for linting and keep code compatible with `mypy`; because both tools are script-style directories, run type checks from each tool directory instead of from the repo root.

## Testing Guidelines
There is no automated runtime test suite yet. Validate changes with `ruff` and `mypy`, then run the affected script against a safe dev or staging MySQL instance using a minimal shard count. Keep sample configuration values in `CompressTables/config.yml` non-sensitive, and never commit real database credentials or webhook URLs.

## Commit & Pull Request Guidelines
Git history is minimal (`Initial commit`, `update`), so prefer short imperative commit subjects such as `add retry for compression polling` or `document config fields`. Pull requests should describe the operational scenario, list the command used for verification, and call out any SQL side effects or required config changes. Include logs or screenshots only when they clarify runtime behavior.
