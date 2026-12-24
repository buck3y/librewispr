#!/usr/bin/env bash
# Train Text Edit a little on one invented person and measure it, on a computer of your choice (Mac with Apple silicon, NVIDIA card, or just a processor).
#   research/overnight/train.sh nurse 2b
# Downloads about 4 GB into ~/.cache/sotto-overnight. Stop it whenever you like: started again, it carries on after the last finished round.
set -euo pipefail
who=${1:-nurse} size=${2:-2b}
here=$(cd "$(dirname "$0")" && pwd) root=$here/../.. work=${WORK:-$HOME/.cache/sotto-overnight}
mkdir -p "$work" && cd "$work"
[ -d env ] || { uv venv -q --python 3.12 env; uv pip install -q --python env/bin/python torch "transformers>=5.27" peft gguf sentencepiece safetensors numpy; }
[ -d llama.cpp ] || git clone -q --depth 1 --branch b13683 https://github.com/ggml-org/llama.cpp
get() { [ -f "$2" ] || { curl -fL# -o "$2.part" "$1"; mv "$2.part" "$2"; }; }
hf=https://huggingface.co
case $size in
  2b)   base=Qwen/Qwen3.5-2B rev=15852e8c16360a2fea060d615a32b45270f8a8fc gguf=openwhispr-text-edit-2b-v1-Q4_K_M.gguf from=c4bd05d030210d4da0389a15e17e991e0d932c1b ;;
  0.8b) base=Qwen/Qwen3.5-0.8B rev=2fc06364715b967f1860aea9cf38778875588b17 gguf=openwhispr-text-edit-0.8b-v1-Q8_0.gguf from=10d3c105d746f24f3ea7e18b151fef77ef62a39b ;;
esac
get "$hf/OpenWhispr/openwhispr-text-edit-$size-GGUF/resolve/$from/$gguf" "$gguf"
mkdir -p "base-$size"; for f in config.json tokenizer.json tokenizer_config.json chat_template.jinja merges.txt vocab.json; do get "$hf/$base/resolve/$rev/$f" "base-$size/$f"; done
until env/bin/python "$here/textedit.py" train "$gguf" "base-$size" "$here/pairs/$who.json" "adapter-$who-$size" --minutes 600; do [ $? = 75 ] || exit 1; done
env/bin/python llama.cpp/convert_lora_to_gguf.py "adapter-$who-$size" --base "base-$size" --outfile "adapter-$who-$size/adapter.gguf" --outtype f16
cat "adapter-$who-$size/state.json"; echo
echo "Now measure it (LibreWispr needs its own copy of the model, from the Models page):"
echo "  cd $root && WHO=$who CLEANER=text-edit-$size ADAPTER=$work/adapter-$who-$size/adapter.gguf CACHE=$work uv run python evals/month.py HEARD.json test 1.0 today"
