### auth.py - Spotify 認証（ログイン）関連の処理 ###
#
# 秘密の情報（Client ID / Client Secret など）はコードに直接書かず、
# app.py と同じフォルダにある .env ファイルから読み込む。

import os
import secrets
import time
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv
from flask import session

load_dotenv()

CLIENT_ID = os.getenv('SPOTIFY_CLIENT_ID')
CLIENT_SECRET = os.getenv('SPOTIFY_CLIENT_SECRET')
# Spotify は 2025年11月以降「localhost」を戻り先に使えないため、127.0.0.1 を使う
REDIRECT_URI = os.getenv('SPOTIFY_REDIRECT_URI', 'http://127.0.0.1:8080/callback')

# このアプリが Spotify に求める権限
SCOPE = ' '.join([
    'user-read-private',          # 表示名の取得
    'user-top-read',              # よく聴くアーティストの取得
    'playlist-read-private',      # 自分のプレイリスト一覧の取得
    'playlist-modify-private',    # 非公開プレイリストの作成・曲の追加
    'playlist-modify-public',     # 表紙画像の設定に必要
    'ugc-image-upload',           # 表紙画像の設定
    'user-read-playback-state',   # 再生できる端末の取得
    'user-modify-playback-state', # 再生の開始
])

AUTH_URL = 'https://accounts.spotify.com/authorize'
TOKEN_URL = 'https://accounts.spotify.com/api/token'


def missing_settings():
    """.env に足りない設定の名前を返す（すべてそろっていれば空のリスト）"""
    required = {
        'SPOTIFY_CLIENT_ID': CLIENT_ID,
        'SPOTIFY_CLIENT_SECRET': CLIENT_SECRET,
    }
    return [name for name, value in required.items() if not value]


def get_auth_url():
    """Spotify のログイン画面の URL を作る。
    なりすまし対策として、毎回ランダムな合言葉（state）を付けてセッションに覚えておく。"""
    state = secrets.token_urlsafe(16)
    session['oauth_state'] = state
    query_params = {
        'client_id': CLIENT_ID,
        'response_type': 'code',
        'redirect_uri': REDIRECT_URI,
        'scope': SCOPE,
        'state': state,
    }
    return f"{AUTH_URL}?{urlencode(query_params)}"


def is_valid_state(state):
    """Spotify から戻ってきた合言葉が、こちらで発行したものと一致するか確認する"""
    expected = session.pop('oauth_state', None)
    return bool(state) and state == expected


def _request_token(payload):
    response = requests.post(TOKEN_URL, data=payload, auth=(CLIENT_ID, CLIENT_SECRET), timeout=10)
    if response.status_code != 200:
        print(f"エラー: トークンの取得に失敗しました ({response.status_code}) {response.text}")
        return False

    token_data = response.json()
    session['access_token'] = token_data['access_token']
    # 更新用のトークンは、更新時に新しいものが返ってこないこともある
    if token_data.get('refresh_token'):
        session['refresh_token'] = token_data['refresh_token']
    session['expires_at'] = time.time() + token_data.get('expires_in', 3600)
    return True


def get_token(auth_code):
    """認証コードをアクセストークンに交換し、セッションに保存する"""
    return _request_token({
        'grant_type': 'authorization_code',
        'code': auth_code,
        'redirect_uri': REDIRECT_URI,
    })


def get_valid_token():
    """使えるアクセストークンを返す。期限切れが近ければ自動で更新する（約1時間で切れるため）"""
    access_token = session.get('access_token')
    if not access_token:
        return None
    if time.time() < session.get('expires_at', 0) - 60:
        return access_token

    refresh_token = session.get('refresh_token')
    if refresh_token and _request_token({'grant_type': 'refresh_token', 'refresh_token': refresh_token}):
        return session['access_token']

    session.clear()
    return None
