# Mood Music

カメラで表情を読み取って今の気分（感情）を判定し、その気分に合った Spotify のプレイリストを自動で作る Web アプリです。

<!-- 画面の画像を docs/images/ に保存したら、下の行の先頭と末尾の記号を外してください
![ログイン画面](docs/images/login.png)
![メニュー画面](docs/images/menu.png)
![作成結果の画面](docs/images/result.png)
-->

## できること

- Spotify アカウントでログイン
- カメラで数秒間表情を読み取り、7つの感情（喜び・悲しみ・怒り・嫌悪・恐れ・驚き・平常）の強さを判定
- 最も強く出た感情に合わせて、感情ごとに用意した元プレイリストから10曲をランダムに選び、非公開のプレイリストを作成
- 作成したプレイリストを、開いている Spotify アプリでそのまま再生
- 自分のプレイリスト一覧を表示

## しくみ

```
ブラウザ ──> Flask（app.py）
               ├─ カメラ映像を取得（OpenCV）
               ├─ 表情から感情を判定（FER）
               └─ Spotify Web API
                    ├─ ログイン（auth.py）
                    ├─ 表示名の取得（user.py）
                    └─ 曲の取得・プレイリスト作成・再生（playlist.py）
```

表情の判定は1枚の画像だけだとぶれやすいため、顔が写った数枚分の結果を平均してから最も強い感情を選んでいます。

## 使った技術

| 分類 | 技術 |
| --- | --- |
| 言語 | Python |
| Web の仕組み | Flask（画面は Jinja2 のテンプレート、HTML / CSS / JavaScript） |
| カメラ映像の取得 | OpenCV |
| 表情からの感情判定 | FER（表情認識ライブラリ） |
| 音楽サービスとの連携 | Spotify Web API（ログインには OAuth 2.0 の認可コード方式を使用） |
| 設定の管理 | python-dotenv（秘密の情報はコードに書かず .env から読み込む） |

## 動かし方

### 1. 準備するもの

- Python 3.10 以上
- カメラ付きのパソコン
- Spotify Premium のアカウント（2026年2月以降、開発中のアプリを使うには Premium が必要です）

### 2. Spotify 側の設定

1. [Spotify for Developers のダッシュボード](https://developer.spotify.com/dashboard) でアプリを作成する
2. 「Redirect URIs」に `http://127.0.0.1:8080/callback` を登録する（`localhost` は使えません）
3. 「Web API」を使うアプリとして保存する

### 3. 感情ごとの元プレイリストを用意する

Spotify の仕様で、曲を読み取れるのは**自分が作成した、または共同編集しているプレイリストだけ**です。
感情ごとにプレイリストを作り、その ID を `playlist.py` の `EMOTION_PLAYLIST_IDS` に設定してください。
ID は、Spotify でプレイリストの「共有 → リンクをコピー」で得た URL の `https://open.spotify.com/playlist/` の後ろの部分です。

### 4. インストールと起動

```bash
python -m venv venv
source venv/bin/activate        # Windows は venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # .env を作って値を入れる
python app.py
```

`.env` に入れる値は次のとおりです。

| 名前 | 内容 |
| --- | --- |
| `SPOTIFY_CLIENT_ID` | ダッシュボードの Client ID |
| `SPOTIFY_CLIENT_SECRET` | ダッシュボードの「View client secret」で表示される値 |
| `SPOTIFY_REDIRECT_URI` | `http://127.0.0.1:8080/callback`（ダッシュボードに登録したものと同じ） |
| `FLASK_SECRET_KEY` | `python -c "import secrets; print(secrets.token_hex(32))"` で作った文字列 |

起動したら、ブラウザで http://127.0.0.1:8080 を開きます。
初めてカメラを使うときは、ターミナル（または使っているエディタ）にカメラの使用許可を求められることがあります。

## ファイル構成

```
app.py              画面の切り替えと、カメラでの感情判定
auth.py             Spotify へのログイン
user.py             ユーザーの表示名の取得
playlist.py         曲の取得・プレイリストの作成・再生
templates/          画面の HTML
static/css/         見た目（CSS）
static/js/          ボタンの動き（JavaScript）
.env.example        .env のひな形
requirements.txt    必要なライブラリ
```

## 工夫した点

- **秘密の情報の管理**：Client Secret などはコードに書かず `.env` から読み込み、`.gitignore` で GitHub に上がらないようにしています
- **ログインの安全対策**：ログインのたびにランダムな合言葉（state）を発行し、Spotify から戻ってきたときに一致するか確認することで、なりすましのログイン要求を防いでいます
- **Spotify の仕様変更への対応**：2024年11月の「おすすめ曲」機能の提供終了、2026年2月の開発中アプリ向けの制限（プレイリスト作成・曲の取得の新しい窓口への移行など）に合わせて作り直しました
- **判定の安定化**：表情の判定結果を数枚分平均し、一瞬の表情の変化に左右されにくくしています

## 今後やりたいこと

- ログインの有効期限（約1時間）が切れたときに、自動で更新する
- カメラ映像を画面に映しながら判定する
- 感情ごとの元プレイリストを、画面から選べるようにする
