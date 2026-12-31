# VOX Air Linux

`heynegix/vox-air` のフォークです。上流のソースコード版0.1に加え、VOX Air 0.2のLinux移植版を `src/` に置いています。声も会話もPCの外に送りません。

## 上流との違い

| 項目 | 上流 `heynegix/vox-air` | このフォーク |
| --- | --- | --- |
| 中心の構成 | ソースコード版0.1 | 上流0.1とLinux移植版0.2 |
| 移植版の対象 | なし | Linux x86_64 |
| セットアップ | `start.sh`（Python 3.11） | `setup-linux.sh` / `start-linux.sh`（Python 3.12） |
| ライブ変換 | PyTorch実装 | 0.2のLinux用PyTorchフォールバック |
| 英語モード・字幕 | なし | 未対応 |
| 声の登録 | あり | 未対応 |
| 仮想マイク | OSの設定 | PipeWireの `VOX_Air_Mic` を自動作成 |
| 同梱しないもの | モデルは初回取得 | Windows用DLL、同梱Python、100MB超のモデル、`voxair-maker` |
| ライセンス | MIT | MIT（第三者物は [THIRD_PARTY.md](THIRD_PARTY.md)） |

上流0.1の詳しい使い方は [docs/source-0.1.md](docs/source-0.1.md) にあります。

## インストール

### Linux移植版（0.2）

必要なものは、Linux x86_64、`uv` または `curl` / `wget`、`pactl`、ChromeかChromium系のブラウザーです。NVIDIA GPUは任意で、GPUが無ければCPU版PyTorchを導入します。

モデルと声はリポジトリに含めていません。VOX Air 0.2の配布物から次のファイルを配置します。

```bash
git clone https://github.com/puyokura/vox-air-linux
cd vox-air-linux
mkdir -p src/app/models src/app/voices
cp "VOX Air/app/light/app/models/ears.safetensors" "VOX Air/app/light/app/models/pitch.safetensors" src/app/models/
cp -r "VOX Air/app/light/app/voices/"* src/app/voices/
./setup-linux.sh
./start-linux.sh
```

`setup-linux.sh` はリポジトリ内の `.venv/` にPython 3.12環境を作り、GPUの世代に合わせてPyTorchのCUDA 12.8版、CUDA 12.6版、CPU版を選びます。`uv` が無い場合は `.tools/uv` へ自動取得します。`sudo` やシステムパッケージの導入はしません。

### 上流のソースコード版（0.1）

NVIDIAのグラフィックボードが必要です。

- Windows: リポジトリをZIPで展開し、`start.bat` を開きます。
- Linux: リポジトリ直下で `./start.sh` を実行します。

配布版0.2（Windows）は [BOOTH](https://negix.booth.pm/items/9584628) で入手できます。

## クイックスタート

```bash
./start-linux.sh
```

ブラウザーで `http://127.0.0.1:8765` が開きます。サーバー起動後に既定の声をバックグラウンドで準備するため、準備完了後の「話しはじめる」はすぐに始まります。画面の設定で、マイクに物理マイク、送り先に `VOX_Air` を選びます。

VRChatやDiscordで変換後の声を使うには、送り先を `VOX_Air` のまま、相手のソフトのマイク設定で `VOX_Air_Mic` を選びます。変換後の声を自分でも聞く場合は「自分でも聞く」をオンにし、イヤホンかヘッドセットを使ってください。

```bash
./start-linux.sh 8765            # ポートを指定
./start-linux.sh --headless      # ブラウザーを開かない
VOX_NO_BROWSER=1 ./start-linux.sh
```

音が途切れるときは、設定の「声の遅れ」を「安定を優先」にします。遅れを短くしたいときは「いちばん短く」を選びます。終了は `Ctrl+C` または `SIGTERM` です。

## コマンド

| コマンド | 用途 |
| --- | --- |
| `./start-linux.sh [PORT] [--headless]` | Linux移植版0.2を起動する。`--headless` または `VOX_NO_BROWSER=1` でブラウザーを開かない |
| `./setup-linux.sh` | Linux移植版のPython 3.12環境を `.venv/` に作成する |
| `./start.sh` | 上流0.1のインストールと起動（Linux） |
| `start.bat` | 上流0.1の起動（Windows） |

Linux移植版のサーバーは `127.0.0.1` だけで待ち受けます。

## 設定・認証

Linux移植版の設定はコマンドライン引数と次の環境変数で行います。認証はありません。

| 環境変数 | 既定 | 用途 |
| --- | --- | --- |
| `VOX_DEVICE` | `auto` | `cpu` でCPUを強制、`cuda` でCUDAを要求する |
| `VOX_VIRTUAL_MIC` | `1` | `0` で仮想マイク `vox` / `vox_mic` を作らない |
| `VOX_PRELOAD` | `1` | `0` で起動時のバックグラウンド準備を行わない |
| `VOX_NO_BROWSER` | 未設定 | `1` でブラウザーを開かない |
| `VOX_HOST` | 未設定 | 追加で許可するホスト名。設定時はブラウザーを自動で開かない |
| `VOX_MODELS` | `models` | モデルフォルダ。`src/app` からの相対パス |
| `VOX_HOME` | 未設定 | 声フォルダの親。未設定時は `src/app` |
| `VOX_LIB` | `src/lib` | ネイティブライブラリのフォルダ。Linux移植版では未使用 |
| `VOX_BACKEND` | `vulkan` | Windows版ネイティブ推論のバックエンド。Linux移植版では未使用 |
| `VOX_DATA` | 未設定 | 英語データの取得元。Linux移植版では未使用 |
| `VOX_MAKER` | `maker` | 声の登録パックのフォルダ。Linux移植版では未対応 |
| `VOX_MAKER_DATA` | `maker-data` | 声の登録用データのフォルダ。Linux移植版では未対応 |
| `VOX_CUDA` | 未設定 | 声の登録のGPU確認を上書きする。Linux移植版では未対応 |
| `VOX_VIRTUAL_MIC_MANAGED` | 未設定 | `start.py` が仮想マイクの二重管理を防ぐために内部で設定する |
| `KEY` | 未設定 | 英語モードの声の高さを半音で上書きする。Linux移植版では未使用 |
| `HESITATE` | `1` | 英語モードのつなぎ音。Linux移植版では未使用 |
| `SURE` | `0.5` | 英語の翻訳を読み上げる確信度の下限。Linux移植版では未使用 |
| `G2P_DIR` | `src/words` | 英語発音辞書のフォルダ |
| `PYTORCH_CUDA_ALLOC_CONF` | `expandable_segments:True` | `start-linux.sh` が未設定時に設定するCUDAアロケータ設定 |
| `UV_PYTHON_INSTALL_DIR` | `.tools/python` | `setup-linux.sh` が使うPythonの取得先 |
| `UV_CACHE_DIR` | `.tools/uv-cache` | `setup-linux.sh` が使うuvのキャッシュ先 |

上流0.1の環境変数と設定は [docs/source-0.1.md](docs/source-0.1.md) を参照してください。

### 仮想マイクと音声デバイス

Linux移植版は起動時にPipeWireまたはPulseAudioの `pactl` で、出力用の null sink `vox` と、そのモニターを通常のマイクとして使える remap source `vox_mic` を作成し、終了時に削除します。すでに残っている場合は起動時に張り直します。`pactl` が無い、または音声サーバーに接続できない場合は警告を出して仮想マイクなしで起動します。

VOX Air自身のマイクは物理マイクのままにしてください。`VOX_Air_Mic` をVOX Airのマイクに選ぶと変換後の声を再入力するループになります。

### フォルダ

| パス | 内容 |
| --- | --- |
| `src/app/models/` | `ears.safetensors`、`pitch.safetensors`。リポジトリには含めない |
| `src/app/voices/` | 登録した声。リポジトリには含めない |
| `.venv/`、`.tools/` | `setup-linux.sh` が作るPython環境とキャッシュ。Git管理外 |
| `maker/`、`maker-data/` | 上流の声登録機能が使う作業フォルダ。Linux移植版では未対応 |

## 制限

- 英語モード、字幕、声の登録はLinux移植版では未対応です。画面とAPIは未対応メッセージを返します。
- 変換にはChromeかChromium系のブラウザーが必要です。Firefoxは `setSinkId` に対応しないため、送り先を切り替えられません。
- CPU版PyTorchは実時間に間に合いません。NVIDIA GPUとCUDA版PyTorchを使ってください。
- モデル、声、Windows用ネイティブDLL、同梱Pythonはリポジトリに含めていません。VOX Air 0.2の配布物から必要なファイルだけを配置します。
