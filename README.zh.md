# Universal SRA Downloader

NCBI/ENA Sequence Read Archive (SRA) 数据的跨平台下载工具。

## 功能特性

- **多种查询类型**：Project、Study、Sample、Run List
- **双数据库支持**：ENA (European Nucleotide Archive) 和 NCBI (SRA)
- **两种数据源**：`fastq`（默认）或 `submitted`（原始格式）
- **下载方式**：aria2c（多连接、断点续传）或 curl（备用）
- **跨平台**：Windows、macOS、Linux
- **自带 GUI**：基于 tkinter 的图形界面（无需额外依赖）
- **批量处理**：NCBI 大项目按 500 条分批获取，避免请求过长
- **断点续传**：aria2c `-c` / curl `-C -`
- **MD5 校验**：可选的下载完成后完整性校验

## 环境要求

- **Python 3.10+**（Python 版本）
- **PowerShell 5.1+**（PowerShell 版本，仅 Windows）
- **aria2c**（可选，推荐用于并行下载）
- **curl**（aria2c 不可用时自动回退）

## 文件清单

| 文件 | 说明 |
|------|------|
| `download_sra.py` | Python CLI 主脚本（跨平台） |
| `download_sra_gui.py` | tkinter GUI 界面 |
| `download_sra.ps1` | PowerShell CLI 脚本（仅 Windows） |
| `test_download_sra.py` | Python 测试套件 |
| `test_download_sra.ps1` | PowerShell 测试套件 |

## 安装

```bash
git clone <仓库地址>
cd sra
# 检查 Python 版本
python --version
```

无需安装任何 Python 第三方库，仅使用标准库。

## CLI 使用（Python）

### 基本示例

```bash
# ENA Project
python download_sra.py --project PRJEB110936

# NCBI Project
python download_sra.py --project PRJNA257197 --database ncbi

# ENA Study
python download_sra.py --study ERP012128

# NCBI Study
python download_sra.py --study SRP045416 --database ncbi

# ENA Sample
python download_sra.py --sample SAMEA122059347

# NCBI Sample
python download_sra.py --sample SRS908519 --database ncbi

# Run 列表（多条）
python download_sra.py --runlist ERR16933177,ERR16933178
python download_sra.py --runlist SRR1972917,SRR1972918 --database ncbi
```

### 完整参数

```bash
python download_sra.py --project PRJEB110936 \
  --database ena \
  --source fastq \
  --outdir fastq \
  --manifestdir sra_manifests \
  --parallel 4 \
  --connections 8 \
  --metadata-only \
  --skip-existing \
  --verify-md5 \
  --use-curl \
  --proxy http://proxy.example.com:8080 \
  --aria2c-path /usr/local/bin/aria2c
```

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--project`、`--study`、`--sample`、`--runlist` |（必填，互斥）| 查询编号 |
| `--database` | `ena` | `ena` 或 `ncbi` |
| `--source` | `fastq` | `fastq` 或 `submitted` |
| `--outdir` | `fastq` | 下载目标目录 |
| `--manifestdir` | `sra_manifests` | 元数据/下载计划输出目录 |
| `--parallel` | `4` | aria2c 同时下载任务数（`-j`） |
| `--connections` | `8` | aria2c 单文件连接数（`-x`、`-s`） |
| `--metadata-only` | false | 仅获取元数据，不下载文件 |
| `--skip-existing` | false | 跳过已存在的文件 |
| `--verify-md5` | false | 下载完成后校验 MD5 |
| `--use-curl` | false | 强制使用 curl 代替 aria2c |
| `--proxy` | `""` | HTTP/HTTPS 代理地址 |
| `--aria2c-path` | `""` | 自定义 aria2c 可执行文件路径 |

## GUI 使用（Python）

```bash
python download_sra_gui.py
```

弹出 tkinter 窗口，支持输入查询编号、选择数据库、配置选项，实时显示子进程输出日志，并支持终止任务。

## CLI 使用（PowerShell）

```powershell
# ENA Project
.\download_sra.ps1 -Project PRJEB110936

# NCBI Project
.\download_sra.ps1 -Project PRJNA257197 -Database ncbi

# 仅获取元数据
.\download_sra.ps1 -Study ERP012128 -MetadataOnly

# 使用代理
.\download_sra.ps1 -Project PRJEB110936 -Proxy "http://proxy:8080"
```

| 参数 | 类型 | 说明 |
|------|------|------|
| `-Project`、`-Study`、`-Sample`、`-RunList` | string | 查询编号（互斥） |
| `-Database` | `ena`/`ncbi` | 数据源数据库 |
| `-Source` | `fastq`/`submitted` | 文件类型 |
| `-OutDir` | string | 下载目录 |
| `-ManifestDir` | string | 元数据目录 |
| `-Parallel` | int | aria2c 并行任务数 |
| `-ConnectionsPerFile` | int | aria2c 单文件连接数 |
| `-MetadataOnly` | switch | 仅获取元数据 |
| `-SkipExisting` | switch | 跳过已有文件 |
| `-VerifyMd5` | switch | 校验 MD5 |
| `-UseCurl` | switch | 强制使用 curl |
| `-Aria2Path` | string | 自定义 aria2c 路径 |
| `-Proxy` | string | 代理地址 |

## 测试

### Python 测试

```bash
python test_download_sra.py
```

自动运行 8 项最小化测试（ENA/NCBI × Project/Study/Sample/RunList），仅验证元数据获取，不下载文件。

### PowerShell 测试

```powershell
.\test_download_sra.ps1
```

## 输出文件

以 `PRJEB110936` 为例：

```
sra_manifests/
  PRJEB110936.read_run.tsv          # 原始 ENA/NCBI 元数据
  PRJEB110936.sample_metadata.tsv   # 整理后的样本元数据
  PRJEB110936.fastq.download_plan.tsv  # 下载链接、文件名、MD5、大小
  PRJEB110936.fastq.aria2.txt       # aria2c 输入文件
fastq/
  *.fastq.gz                         # 下载的序列文件
```

## 架构说明

- **ENA**：调用 `filereport` API（`read_run` 结果），返回 TSV 格式
- **NCBI**：调用 E-utilities（`esearch` → `efetch` + `runinfo`），返回 CSV 格式
- **分批策略**：NCBI efetch 使用 POST 请求，每批 500 条 ID，避免 URI 过长
- **单条记录防护**：PowerShell 中 `ConvertFrom-Csv` / `.ToArray()` 在单条记录时会被解包为对象而非数组，已在关键位置用 `@()` 强制数组化

## License

MIT
