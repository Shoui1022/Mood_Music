### app.py - メインアプリケーションの入り口 ###
#
# 画面は1ページ（templates/app.html）で、操作に応じて JavaScript が
# このサーバーの「/api/...」に問い合わせる形にしている。
# 表情の判定はブラウザの中で行うので、顔の映像がサーバーに送られることはない。

import os
import re
import sys
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, session, url_for

import auth
import moods
import playlist
import user

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY')
# ほかのサイトからログイン中のセッションを使われないようにする
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

MAX_KEYWORD_LENGTH = 40
ALLOWED_COUNTS = (10, 20, 30)


def login_required(view):
    """ログインしていなければログイン画面へ戻す"""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not auth.get_valid_token():
            return redirect(url_for('login_page'))
        return view(*args, **kwargs)
    return wrapper


def api_login_required(view):
    """/api/... 用：ログインしていなければエラーを返す"""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not auth.get_valid_token():
            return jsonify(error='ログインの有効期限が切れました。もう一度ログインしてください。', login=True), 401
        return view(*args, **kwargs)
    return wrapper


@app.before_request
def use_loopback_address():
    # Spotify の戻り先は 127.0.0.1 なので、localhost で開いた場合は 127.0.0.1 に揃える
    # （揃えないとログイン情報を入れたクッキーが別物扱いになり、ログインに失敗する）
    if request.host.startswith('localhost'):
        return redirect(request.url.replace('://localhost', '://127.0.0.1', 1))


@app.errorhandler(playlist.SpotifyError)
def handle_spotify_error(error):
    return jsonify(error=str(error)), 502


# ---------- 画面 ----------

@app.route('/')
def login_page():
    if auth.get_valid_token():
        return redirect(url_for('main_page'))
    return render_template('login.html', auth_url=auth.get_auth_url())


@app.route('/callback')
def callback():
    if request.args.get('error'):
        return render_template('login.html', auth_url=auth.get_auth_url(),
                               message='Spotify でのログインが取り消されました。'), 400
    if not auth.is_valid_state(request.args.get('state')):
        return render_template('login.html', auth_url=auth.get_auth_url(),
                               message='不正なログイン要求の可能性があるため中止しました。もう一度お試しください。'), 400

    code = request.args.get('code')
    if not code or not auth.get_token(code):
        return render_template('login.html', auth_url=auth.get_auth_url(),
                               message='Spotify からログイン情報を受け取れませんでした。'), 400

    return redirect(url_for('main_page'))


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login_page'))


@app.route('/app')
@login_required
def main_page():
    return render_template('app.html', display_name=user.get_display_name(),
                           config=moods.public_config())


# ---------- 画面から呼ばれる窓口 ----------

def _clean_keywords(text):
    # 検索の条件として特別な意味を持つ記号を取り除き、長さを制限する
    text = re.sub(r'[:"]', ' ', str(text or ''))
    return ' '.join(text.split())[:MAX_KEYWORD_LENGTH]


def _clean_cover(data):
    # 表紙画像（base64 形式の JPEG）。Spotify の上限は 256KB
    if not isinstance(data, str) or not data:
        return None
    data = data.split(',', 1)[-1]
    if len(data) > 256 * 1024 or not re.fullmatch(r'[A-Za-z0-9+/=]+', data):
        return None
    return data


@app.route('/api/playlist', methods=['POST'])
@api_login_required
def api_create_playlist():
    body = request.get_json(silent=True) or {}
    mode = body.get('mode')
    direction = 'lift' if body.get('direction') == 'lift' else 'match'
    count = body.get('count') if body.get('count') in ALLOWED_COUNTS else 20
    include_top = bool(body.get('include_top'))
    mood = body.get('mood') if body.get('mood') in moods.MOODS else None

    if mode == 'face':
        mood = mood or moods.DEFAULT_MOOD
        genres = moods.genres_for(mood, direction)
        keywords = ''
        label = moods.MOODS[mood]['label']
        title = f'{label}{"から切り替え" if direction == "lift" else ""}'
        description = f'表情から読み取った気分「{label}」をもとに Mood Music が作成しました。'
    elif mode == 'keyword':
        keywords = _clean_keywords(body.get('keywords'))
        genres = [g for g in (body.get('genres') or []) if g in moods.GENRES][:5]
        if not genres and mood:
            genres = moods.genres_for(mood, direction)
        if not genres and not keywords:
            return jsonify(error='キーワードかジャンルを1つ以上選んでください。'), 400
        parts = ([keywords] if keywords else []) + [moods.GENRES.get(g, g) for g in genres[:3]]
        title = ' × '.join(parts)
        description = 'キーワード・ジャンルをもとに Mood Music が作成しました。'
    else:
        return jsonify(error='作成方法の指定が正しくありません。'), 400

    tracks = playlist.collect_tracks(genres, keywords, count=count, include_top=include_top)
    if not tracks:
        return jsonify(error='条件に合う曲が見つかりませんでした。キーワードやジャンルを変えてお試しください。'), 404

    created = playlist.create_playlist(
        playlist.make_playlist_name(title), description, tracks,
        cover_base64=_clean_cover(body.get('cover')),
    )
    session['playlist_id'] = created['id']
    return jsonify(playlist=created, tracks=[playlist.summarize_track(t) for t in tracks])


@app.route('/api/recent')
@api_login_required
def api_recent():
    return jsonify(playlists=playlist.get_recent_playlists())


@app.route('/api/play', methods=['POST'])
@api_login_required
def api_play():
    body = request.get_json(silent=True) or {}
    playlist_id = body.get('playlist_id') or session.get('playlist_id')
    if not playlist_id or not re.fullmatch(r'[A-Za-z0-9]+', playlist_id):
        return jsonify(error='再生するプレイリストがありません。'), 400
    device_name = playlist.play_playlist(playlist_id)
    return jsonify(message=f'「{device_name}」で再生を始めました。')


if __name__ == '__main__':
    missing = auth.missing_settings()
    if not app.secret_key:
        missing.append('FLASK_SECRET_KEY')
    if missing:
        sys.exit('.env に次の設定がありません: ' + ', '.join(missing) +
                 '\n.env.example をコピーして .env を作り、値を入れてください。')

    # 127.0.0.1 で起動する（Spotify の戻り先と揃えるため）
    app.run(host='127.0.0.1', port=8080, debug=True)
