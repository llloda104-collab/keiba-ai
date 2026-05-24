# Web版として公開する方法

このフォルダは、そのままRenderにアップすればWebアプリとして動きます。

## Renderでの設定

Build Command

```bash
pip install -r requirements.txt
```

Start Command

```bash
gunicorn app:app
```

## 公開後の使い方

スマホでRenderの公開URLを開きます。

1. 日付を選択
2. 会場を選択
3. レースを選択
4. JRA出馬表を取得
5. CSV欄を必要に応じて補正
6. シミュレーション実行

## 注意

JRA PDFの表組みは崩れる場合があります。
その場合はCSV欄で補正してください。
