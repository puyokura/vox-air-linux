# 使っているもの

VOX Air本体は [MITライセンス](LICENSE) です。上流のソースコード版0.1と、このフォークに追加したLinux移植版0.2で使っているものをまとめます。

## 上流のソースコード版（0.1）

| 場所 | もと | ライセンス |
| --- | --- | --- |
| `voxair/nets/*.py` | [Retrieval-based-Voice-Conversion-WebUI](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI)（必要な部分だけに整理） | MIT（[`LICENSE.RVC`](voxair/nets/LICENSE.RVC)） |
| `voxair/nets/campplus/` | [3D-Speaker](https://github.com/modelscope/3D-Speaker) | Apache-2.0（[`LICENSE`](voxair/nets/campplus/LICENSE)） |

### はじめて使うときにダウンロードするAIモデル

リポジトリには入っていません。それぞれの配布元から、決まった版をダウンロードします。

| モデル | 使いみち | ライセンス（配布元の表記） |
| --- | --- | --- |
| [lj1995/VoiceConversionWebUI](https://huggingface.co/lj1995/VoiceConversionWebUI)（HuBERT、RMVPE、RVC v2の学習前モデル） | 変換、学習 | MIT |
| [funasr/campplus](https://huggingface.co/funasr/campplus) | 声の似具合の確認 | Apache-2.0 |
| [openbmb/VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) | 素材の読み上げ | Apache-2.0 |
| [openai/whisper-large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) | 読み間違いの確認 | MIT |

### インストーラーが入れるライブラリ

PyTorch、torchaudio、NumPy、SciPy、soundfile、uvicorn、websockets、psutil（BSD）、Transformers、huggingface_hub、hf-xet、safetensors、SentencePiece、VoxCPM（Apache-2.0）、FastAPI、Pydantic、einops（MIT）、librosa（ISC）、[uv](https://github.com/astral-sh/uv)（MITまたはApache-2.0）。NVIDIAのCUDAライブラリはPyTorchに含まれていて、NVIDIAの利用条件に従います。

## Linux移植版（`src/`）

| 場所 | もと | ライセンス |
| --- | --- | --- |
| `src/voxlight/convert_torch.py`、`index_torch.py`、`torch_graph.py`、`fx/lively.py` | 上流VOX AirのPyTorch実装をLinux移植版向けに適合 | MIT（[`LICENSE`](LICENSE)） |
| `src/voxlight/torch_nets/*.py` | [Retrieval-based-Voice-Conversion-WebUI](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI) | MIT（[`LICENSE.RVC`](src/voxlight/torch_nets/LICENSE.RVC)） |
| `src/g2p.py`、`src/tagger.py`、`src/spell.py`、`src/words/` | [misaki](https://github.com/hexgrad/misaki)（VOX Airで変更あり） | Apache-2.0（[`LICENSE-Apache-2.0.txt`](src/LICENSE-Apache-2.0.txt)） |
| `src/phrases.py` | Haas-ASRの区切り規則（VOX Airで変更あり） | Apache-2.0（[`LICENSE-Apache-2.0.txt`](src/LICENSE-Apache-2.0.txt)） |
| `src/known.json` | JMnedict（Electronic Dictionary Research and Development Group）をもとに作成 | CC BY-SA 4.0（[`LICENSE-CC-BY-SA-4.0.txt`](src/LICENSE-CC-BY-SA-4.0.txt)） |
| `src/app/web/*.woff2` | BIZ UDPGothic、Barlow | SIL Open Font License 1.1（[`fonts-license.txt`](src/app/web/fonts-license.txt)） |
| 上記以外の `src/` のコード | VOX Air 0.2 | MIT（[`LICENSE`](LICENSE)） |

`src/app/models/ears.safetensors` と `pitch.safetensors`、`src/app/voices/` はリポジトリに含めていません。VOX Air 0.2の配布物にあるファイルを使います。モデルの元は lj1995/VoiceConversionWebUI のHuBERTとRMVPE（MIT）で、VOX Air 0.2向けに学習・変換されています。声フォルダはVOX Airで作ったものです。

Linux移植版で使うPythonパッケージ（PyTorch、transformers、safetensors、scipy、soundfile、psutilなど）は `setup-linux.sh` が `.venv/` に導入し、それぞれのライセンスは各パッケージに含まれます。英語モード用のデータとネイティブライブラリは使いません。
