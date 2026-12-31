<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo-light.svg" alt="VOX Air" width="420">
  </picture>
</p>

<p align="center"><b>英語でも話せる、リアルタイムのボイスチェンジャー</b><br>VRChatやDiscordで使えます。声も会話も、PCの外に送りません。</p>

<p align="center"><b><a href="https://negix.booth.pm/items/9584628">BOOTHで無料ダウンロード（Windows）</a></b></p>

> **このフォークについて**：VOX Air 0.2 のLinux移植版を `VOX Air/` に追加しています。Linuxでのセットアップと起動は [LINUX.md](LINUX.md) と `start-linux.sh` を参照してください。

| 日本語で話すと、英語で届く | 相手の英語に、日本語の字幕 | 好きな声を登録 |
| --- | --- | --- |
| ![英語モードの画面。日本語で話した内容の英訳が並んでいる](docs/images/english.png) | ![相手の英語に日本語の字幕がついた画面](docs/images/subtitles.png) | ![登録する音声を選ぶ画面](docs/images/register.png) |

- **日本語モード**：話した声を、その場で別の声に変えます
- **英語モード**：日本語で話すと英語に翻訳し、変換後の声で読み上げます。日本語の声は相手に聞こえません
- **字幕**：相手の英語に日本語の字幕をつけます。自分の英語をVRChatの頭上に表示することもできます
- **声の登録**：20秒以上の音声から、新しい声を登録できます

## 2つの版があります

| | 配布版（0.2） | ソースコード版（0.1） |
| --- | --- | --- |
| 向いている人 | すぐに使いたい人 | 中身を見たい人、Linuxで使いたい人 |
| 入手先 | [BOOTH](https://negix.booth.pm/items/9584628)（無料） | このリポジトリ |
| OS | Windows 10 / 11 | Windows 10 / 11、Linux |
| 始め方 | ZIPを展開して開くだけ | 初回に約7GBを自動でインストール |
| 英語モード、字幕 | あり | なし |
| 声の登録 | あり（無料の追加パック） | あり |

上流リポジトリのソースコード版は0.1です。このフォークでは、VOX Air 0.2 のLinux移植版を `VOX Air/` に追加しています。Windows用のネイティブ部品・同梱Python・モデルは含みません。

### Linux移植版（このフォーク）

VOX Air 0.2 のLinux移植版は `VOX Air/` にあります。日本語モードのライブ変換とPipeWire仮想マイクに対応し、英語モードと声の登録は未対応です。詳しくは [LINUX.md](LINUX.md) を参照してください。

## 配布版（0.2）

1. [BOOTH](https://negix.booth.pm/items/9584628)から `VOX_Air_0.2.zip` をダウンロードします
2. ZIPを右クリックして「すべて展開」を選びます
3. できたフォルダーの「VOX Air」をダブルクリックし、画面の案内のとおりに進めます

新しい声を登録したい場合だけ、同じページの「声の登録パック」もダウンロードします。こちらは展開せずに、アプリの設定から選びます。

| 必要なもの | |
| --- | --- |
| OS | Windows 10 / 11（64ビット） |
| グラフィックボード | NVIDIA GeForce。RadeonとArcは動作未確認です |
| 空きVRAM | 日本語モードは約1GB、英語モードは約4GB |
| 空き容量 | 約0.8GB。英語モードを使う場合は、さらに約2GB |
| ブラウザー | ChromeかEdge |

声の登録には、空きVRAM 3.3GB以上、メモリ16GB以上、空き容量 約10GB（2分未満の音声から登録する場合は、さらに約8GB）が必要です。

VRChatやDiscordで使うには、無料の仮想マイク「[VB-CABLE](https://vb-audio.com/Cable/)」も必要です。

声の遅れの目安（NVIDIA L4で測定。マイクと出力機器の分は別）

- 日本語モード：約0.25秒
- 英語モード：短い一言で、話し終わってから約1.3秒

GeForceではまだ測っていません。翻訳は間違うことがあるので、大事な話には使わないでください。

> [!NOTE]
> [Releases](https://github.com/heynegix/vox-air/releases)にあるのは、英語モードで使うデータです。アプリが自動でダウンロードするので、手動で入れる必要はありません。

## ソースコード版（0.1）

NVIDIAのグラフィックボードが必要です。

- **Windows**：「Code」→「Download ZIP」でダウンロードして展開し、`start.bat` を開きます
- **Linux**：`git clone https://github.com/heynegix/vox-air && cd vox-air && ./start.sh`

必要なもの、声の登録のしかた、困ったときは、[0.1の使い方](docs/source-0.1.md)にまとめています。

## お願い

登録してよいのは、**自分の声か、本人から許可を得た声だけ**です。なりすましや、人をだますことには使わないでください。

不具合の報告や質問は、[Issues](https://github.com/heynegix/vox-air/issues)へどうぞ。

VRChat公式のソフトではありません。

## ライセンス

[MIT](LICENSE)。使っているソフトウェアとAIモデルのライセンスは、0.1は [THIRD_PARTY.md](THIRD_PARTY.md)、配布版はZIPの中の `licenses` フォルダーにあります。
