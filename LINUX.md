# VOX Air 0.2 Linux版

`VOX Air/` 配下のソフトウェアを Linux (x86_64) で動かすためのローカル環境と起動方法です。
`voxair-maker/` は Linux 移植の対象外で、同梱・公開物への追加・実行時の参照や依存はありません。

## ソース公開物に含まれないファイル

このリポジトリの公開ソースには、次のファイルを含めていません。VOX Air 0.2 の配布物にある同じ配置のファイルを用意してから起動します。

- `VOX Air/app/light/app/models/ears.safetensors` と `pitch.safetensors`（100MBを超えるモデル）
- `VOX Air/app/light/app/voices/`（100MBを超える声モデルを含む）
- `VOX Air/app/light/lib/`（Windows用DLL）
- `VOX Air/app/python/`（Windows同梱Python）
- `voxair-maker/`（Windows用の声登録パック）

## 必要なもの

- Linux x86_64
- `uv`、または `curl` / `wget`（`uv` が無い場合はセットアップが `.tools/` へ自動取得します）
- `pactl`（PipeWire または PulseAudio の仮想マイク機能を使う場合。無くても起動できます）
- Web Audio の `AudioContext`、`AudioWorklet`、`navigator.mediaDevices`、`setSinkId` に対応したブラウザー
  - Chrome / Chromium 系を推奨します。Firefox は `setSinkId` に対応しないため、送り先の切り替えに制限があります。
- NVIDIA GPU は任意です。`setup-linux.sh` がGPUの世代に合わせて CUDA 12.8 / 12.6 版を選び、NVIDIA GPUが無ければCPU版を入れます。実行時にCUDAが使えなければCPUへ切り替わります。

## セットアップと起動

リポジトリ直下で実行します。`sudo` やシステムパッケージの導入はしません。

```bash
./setup-linux.sh
./start-linux.sh
```

`setup-linux.sh` はリポジトリ内の `.venv/` に Python 3.12 の仮想環境を作り、`uv` で依存パッケージを導入します。`uv` が無い環境では `.tools/uv` へ自動取得します。
Python の取得先とキャッシュは `.tools/` に置きます（`.venv/` と `.tools/` は `.gitignore` 済みです）。
`start-linux.sh` は環境が未準備なら `setup-linux.sh` を自動で実行してから、`VOX Air/app/light/app/start.py` を起動します。

```bash
./start-linux.sh 8765            # ポートを指定
./start-linux.sh --headless      # ブラウザーを開かない
VOX_NO_BROWSER=1 ./start-linux.sh
```

サーバーは `127.0.0.1` だけで待ち受けます。`Ctrl+C` または `SIGTERM` で終了します。

サーバー起動後、既定の声と音声変換の準備をバックグラウンドで行います。画面を開いている間に準備が進み、準備後に「話しはじめる」を押すと待ち時間が短くなります。`VOX_PRELOAD=0` で無効にできます。

## 動く機能

- 日本語モードのライブ音声変換（同梱の `ears.safetensors`・`pitch.safetensors` と声フォルダを使用）
  - 同梱の声 `384048b4e25f`（標準）で動作を確認しています。
  - `steady` / `fast` / `instant` の3つの「声の遅れ」を選べます。
  - Linux でネイティブの `libvvx.so` が無い場合、`VOX Air/app/light/voxlight/convert_torch.py` の PyTorch 実装に切り替わります。起動時のログに使用デバイス（CUDA または CPU）と精度が出ます。
  - `VOX_DEVICE=cpu` を設定すると CPU を強制できます。この環境（RTX 5060 Ti / CUDA 12.8）での実測では、`fast` は 1 ブロック 4800 サンプルあたり中央値 約14ms、`instant` 約12ms、`steady` 約16msです。CPU では1ブロックあたり約280〜420msで、実時間には間に合いません。
  - GPU処理の待ち合わせを減らし、モデル読み込みを並列化しました。起動後は既定の声をバックグラウンドで準備します。
- 同梱の声の一覧・試聴・名前と高さの変更・声のファイル（ZIP）の追加
- 仮想マイク `vox` / `vox_mic` の作成と削除（下記）
- 英語モードと声の登録以外の既存の日本語モード機能

## Linux版で未対応の機能

Linux では Windows 用のネイティブライブラリ（`vja.dll` / `ven.dll` / `vmind.dll` / `vsay.dll`）が無いため、英語モードは動作しません。
ネイティブの `vvx.dll` も再ビルドできないため、日本語変換は PyTorch 実装で代替しています。

- 英語モード: 画面では選択不可と表示されます。`POST /api/english`、`DELETE /api/english`、`/ws` の `mode` 切替、`/they` はクラッシュせず、日本語の未対応メッセージを返します。
- 声の登録（maker）: 画面では登録できない旨を表示し、「新しい声を登録する」ボタンを隠します。`/api/make`、`/api/make/recording`、`/api/make/data`、`/api/make/{what}` と登録パック ZIP の追加は、クラッシュせず日本語の未対応メッセージを返します。
- `voxair-maker/` を参照する機能はありません。

## 仮想マイク（PipeWire / PulseAudio）

Linux では起動時に `pactl` で null sink と、そのモニターを通常のマイクとして使える remap source を作成し、終了時に削除します。

```text
pactl load-module module-null-sink sink_name=vox sink_properties=device.description=VOX_Air
pactl load-module module-remap-source master=vox.monitor source_name=vox_mic source_properties=device.description=VOX_Air_Mic
```

- すでに同じ `vox` sink や `vox_mic` source が残っている場合は、起動時に古いモジュールを外してから作り直します。終了時にモジュールを unload します。
- `pactl` が無い、音声サーバーに接続できないなどの場合は、警告を出して仮想マイクなしで起動を続けます。
- 仮想マイクを作らない場合は `VOX_VIRTUAL_MIC=0` を設定します。
- 使い方: ブラウザーの「送り先」で `VOX_Air`（sink 名 `vox`）を選び、VRChat や Discord のマイク設定で `VOX_Air_Mic`（source 名 `vox_mic`）を選びます。モニターを直接選べるアプリでは `Monitor of VOX_Air` でも動作します。
- VOX Air 自身のマイクは物理マイクのままにしてください。`VOX_Air_Mic` を VOX Air のマイクに選ぶと変換後の声を再入力するループになります。
- 画面の自動検出は `CABLE Input` / `VB-Audio` に加えて `VOX_Air` / `vox` 系のラベルにも対応しています。Linux の初期設定画面では VB-CABLE ではなく PipeWire 向けの案内を表示します。

## 英語モード・登録パックの扱い

- 英語モードのデータはダウンロードしません。`/api/state` の `english` は `linux: true`、`have: false`、`note` に未対応メッセージを返します。
- 声の登録パック（`voxair-maker/` を含む ZIP）は `/api/voices` でも受け付けず、未対応メッセージを返します。

## 環境変数

| 環境変数 | 既定値 | 用途 |
| --- | --- | --- |
| `VOX_DEVICE` | `auto` | `cpu` でCPUを強制、`cuda` でCUDAを要求。未指定はCUDAがあれば使用 |
| `VOX_VIRTUAL_MIC` | `1` | `0` で仮想マイク `vox` / `vox_mic` を作らない |
| `VOX_PRELOAD` | `1` | `0` で起動時のバックグラウンド準備を行わない |
| `VOX_NO_BROWSER` | 未設定 | `1` でブラウザーを開かない（`--headless` と同じ） |
| `VOX_HOST` | 未設定 | 追加で許可するホスト名。ローカル以外から開く試験用 |
| `VOX_BACKEND` | `vulkan` | Windows版のネイティブ推論バックエンド。LinuxのPyTorch版では未使用 |
| `VOX_MODELS` | `models` | モデルフォルダのパス |
| `VOX_LIB` | `lib` | ネイティブライブラリのフォルダ |
| `VOX_MAKER` / `VOX_MAKER_DATA` | 隣接フォルダ | 声の登録用。Linux版では未対応 |
| `PYTORCH_CUDA_ALLOC_CONF` | `expandable_segments:True` | `start-linux.sh` が未設定時に設定するCUDAアロケータ設定 |

## ライセンス

PyTorch フォールバックのネットワーク実装と変換処理は、MIT ライセンスの上流 VOX Air（`https://github.com/heynegix/vox-air`）と RVC（Retrieval-based-Voice-Conversion-WebUI）に由来します。
`VOX Air/licenses/VOX-Air-MIT.txt`、`VOX Air/licenses/RVC-MIT.txt`、`VOX Air/licenses/PyTorch-fallback-NOTICE.txt`、および `VOX Air/app/light/voxlight/torch_nets/LICENSE.RVC` を参照してください。
`setup-linux.sh` が導入する Python パッケージのライセンスは、`.venv` 内の各パッケージに含まれます。

## 元の状態に戻す

作業前の基準はタグ `baseline-0.2`（コミット `a2d1bff`）です。追跡ファイルの変更をすべて元に戻すには次を実行します（未追跡ファイルは残ります）。

```bash
git reset --hard baseline-0.2
```

`voxair-maker/` は変更していません。
