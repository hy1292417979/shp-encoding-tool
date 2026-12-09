# SHP 编码转换工具 1.2.2

本机桌面工具，检测或转换 Shapefile 配套 DBF 的 GBK/UTF-8 编码；原输入不覆盖，具体操作见 使用说明.txt。
Windows 源码运行：安装 Python、tkinterdnd2，使用 python app.py。测试核心转换逻辑：python -m unittest discover -v（使用生成的合成记录，不需要业务图层）。
生成 Windows 发行包：安装 PyInstaller 与 tkinterdnd2，然后在仓库目录运行 pyinstaller SHP编码转换.spec。发布 EXE、临时目录、SHP/DBF 及客户数据不入库。
