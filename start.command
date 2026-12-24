#!/bin/bash
# 双击启动。首次在新电脑上运行会自动安装依赖和下载模型。
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "首次运行,正在安装依赖…"
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || { echo "依赖安装失败"; read -r; exit 1; }
fi
mkdir -p model
[ -f model/model_int8.onnx ] || { echo "正在下载评分模型(约 318 MB)…"; tools/fetch_model.sh || { read -r; exit 1; }; }
exec .venv/bin/python server.py
