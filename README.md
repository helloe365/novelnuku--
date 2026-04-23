# crawl — 小说爬取与短语提取工具

简要说明：这是一个用于从小说文本爬取并提取短语/专有名词的轻量级 Python 工具集合，包含爬取与短语抽取两个主要脚本。

**主要功能**

- 爬取小说文本（`crawl_novel.py`）。
- 从文本中提取短语与专有名词（`extract_phrases.py`）。

**前提与依赖**

- Python 3.8+。
- 项目依赖见 `requirements.txt`，推荐在虚拟环境中安装。

**安装（Windows 示例）**

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

**运行示例**

- 爬取小说（根据 `crawl_novel.py` 内的配置或参数）：

```powershell
python crawl_novel.py
```

- 提取短语与专有名词：

```powershell
python extract_phrases.py
```

**输出**

- 输出文件位于 `output/` 目录，例如 `proper-nouns.tsv`、`term-glossary.tsv`、`term-glossary.md` 等。

**重要文件**

- `crawl_novel.py` — 爬取/抓取脚本。
- `extract_phrases.py` — 短语/专有名词提取脚本。
- `requirements.txt` — Python 依赖。
