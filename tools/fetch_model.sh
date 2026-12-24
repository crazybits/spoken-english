#!/bin/bash
# 下载评分用的音素识别模型(约 318 MB,Apache-2.0),分段并行、可重复运行。
set -e
cd "$(dirname "$0")/../model"
B=https://huggingface.co/onnx-community/wav2vec2-lv-60-espeak-cv-ft-ONNX/resolve/main
SIZE=317712852; N=8; CHUNK=$((SIZE / N + 1))
[ -f vocab.json ] || curl -sfL --retry 5 -o vocab.json $B/vocab.json
[ -f model_int8.onnx ] && [ "$(stat -f%z model_int8.onnx)" = $SIZE ] && exit 0
pids=()
for i in $(seq 0 $((N - 1))); do
  a=$((i * CHUNK)); b=$((a + CHUNK - 1)); [ $b -ge $SIZE ] && b=$((SIZE - 1))
  curl -sfL --retry 8 --retry-all-errors -r $a-$b -o part.$i $B/onnx/model_quantized.onnx & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
for i in $(seq 0 $((N - 1))); do cat part.$i; done > model_int8.tmp
[ "$(stat -f%z model_int8.tmp)" = $SIZE ] || { echo "模型下载不完整,请重试"; exit 1; }
mv model_int8.tmp model_int8.onnx; rm -f part.*
