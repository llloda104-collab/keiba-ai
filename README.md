# スマホ競馬シミュレーター

## これは何か

スマホのSafariから使う前提のWebアプリです。

日付・会場・レースを選択
→ JRAの「開催場別出馬表・レーシングプログラムPDF」一覧から該当会場のPDFを取得
→ 指定レース部分を抽出
→ CSV化
→ シミュレーション
→ 買い目表示

## ローカル起動

```bash
pip install -r requirements.txt
python app.py
```

ブラウザで開く。

```bash
http://127.0.0.1:5050
```

## スマホで使う場合

Renderなどにデプロイしてください。

### Renderの設定例

Build Command:

```bash
pip install -r requirements.txt
```

Start Command:

```bash
gunicorn app:app
```

## 注意

JRAの開催場別PDFは、JRAが公開している当該開催分のみ取得できます。
レースごとの accessD.pdf は固定URLに見えますが、URLだけで日付・場・レースを単純指定する仕様ではありません。
そのため、このアプリはJRAのPDF一覧ページから会場PDFを取得する方式にしています。

PDFの表組みはテキスト抽出時に崩れることがあるため、CSV補正欄で修正してからシミュレーションしてください。
