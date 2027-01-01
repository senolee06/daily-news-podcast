"""python test_main.py：文件解析的最小檢查"""
from main import parse_doc

body = "今天的新聞" * 130  # 650 字
ok = parse_doc(f"﻿日期：2026-12-08\n\n{body}\n===來源===\n中央社 https://a.b/c\n", "2026-12-08")
assert ok == (body, "中央社 https://a.b/c")
assert parse_doc(f"日期：2026-12-07\n\n{body}", "2026-12-08") is None  # 日期不符
assert parse_doc("日期：2026-12-08\n\n太短\n===來源===\nx", "2026-12-08") is None  # 太短
no_sep = parse_doc(f"日期: 2026-12-08\n\n{body} https://x.y/z", "2026-12-08")
assert no_sep and "http" not in no_sep[0] and no_sep[1] == ""  # 無分隔線：去網址
print("ok")
