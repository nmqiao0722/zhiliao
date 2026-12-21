#!/bin/sh
set -eu
M="$HOME/.cache/zhiliao-v11"
mkdir -p "$M"
cd "$M"
if [ ! -x env/bin/python ]; then "${PYTHON:-python3.12}" -m venv env; fi
. env/bin/activate
python -m pip install cmake ninja numpy==2.5.5 tokenizers==0.21.4 onnxruntime==1.32.0
CMAKE_BUILD_PARALLEL_LEVEL=3 CMAKE_ARGS="-DGGML_METAL=OFF -DGGML_ACCELERATE=ON" python -m pip install llama-cpp-python==0.3.16
get(){
 if [ ! -e "$1" ];then curl --retry 3 -fLsS -C - "https://huggingface.co/$2" -o "$1.part";echo "$3  $1.part"|shasum -a 256 -c -;mv "$1.part" "$1";fi
 echo "$3  $1"|shasum -a 256 -c -
}
get model.gguf Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf 74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db
get larger.gguf Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e
get model_quantized.onnx Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781/onnx/model_quantized.onnx 15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc
get tokenizer.json Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781/tokenizer.json 48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26
