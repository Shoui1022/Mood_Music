### app.py - メインアプリケーションの入り口 ###

import os
import sys
import time
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request, session, url_for

import auth
import playlist
import user

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('FLASK_SECRET_KEY')

# 感情の英語名（表情認識ライブラリが返す名前）と、画面に出す日本語名
EMOTION_LABELS = {
    'happy': '喜び',
    'sad': '悲しみ',
    'angry': '怒り',
    'disgust': '嫌悪',
    'fear': '恐れ',
    'surprise': '驚き',
    'neutral': '平常',
}

# 表情認識の準備には時間がかかるので、最初に使うときに一度だけ準備する
_emotion_detector = None


def get_emotion_detector():
    global _emotion_detector
    if _emotion_detector is None:
        try:
            from fer.fer import FER  # fer 25 以降はこちら
        except ImportError:
            from fer import FER      # 古い版の fer
        _emotion_detector = FER(mtcnn=True)
    return _emotion_detector


def detect_emotion(max_frames=60, samples_needed=5):
    """カメラ映像から表情を読み取り、感情ごとの強さ（0〜1）を返す。
    1枚だけだとぶれやすいので、顔が写った数枚分の結果を平均する。
    カメラが使えなければ例外、顔が見つからなければ None を返す。"""
    import cv2

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise RuntimeError('カメラを起動できませんでした。カメラが接続されているか、使用の許可が出ているか確認してください。')

    detector = get_emotion_detector()
    samples = []
    try:
        for _ in range(max_frames):
            ret, frame = cap.read()
            if not ret:
                time.sleep(0.1)
                continue
            faces = detector.detect_emotions(frame)
            if faces:
                samples.append(faces[0]['emotions'])
                if len(samples) >= samples_needed:
                    break
    finally:
        cap.release()

    if not samples:
        return None

    return {
        emotion: sum(s[emotion] for s in samples) / len(samples)
        for emotion in samples[0]
    }


def login_required(view):
    """ログインしていなければログイン画面へ戻す"""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get('access_token'):
            return redirect(url_for('login_page'))
        return view(*args, **kwargs)
    return wrapper


def show_message(title, message, link=None, link_text=None):
    return render_template('result.html', title=title, message=message,
                           link=link, link_text=link_text)


@app.before_request
def use_loopback_address():
    # Spotify の戻り先は 127.0.0.1 なので、localhost で開いた場合は 127.0.0.1 に揃える
    # （揃えないとログイン情報を入れたクッキーが別物扱いになり、ログインに失敗する）
    if request.host.startswith('localhost'):
        return redirect(request.url.replace('://localhost', '://127.0.0.1', 1))


@app.errorhandler(playlist.SpotifyError)
def handle_spotify_error(error):
    return show_message('エラー', str(error)), 502


@app.route('/')
def login_page():
    if session.get('access_token'):
        return redirect(url_for('menu_page'))
    return render_template('login.html', auth_url=auth.get_auth_url())


@app.route('/callback')
def callback():
    if request.args.get('error'):
        return show_message('ログインできませんでした', 'Spotify でのログインが取り消されました。'), 400
    if not auth.is_valid_state(request.args.get('state')):
        return show_message('ログインできませんでした', '不正なログイン要求の可能性があるため、処理を中止しました。最初からやり直してください。'), 400

    code = request.args.get('code')
    if not code or not auth.get_token(code):
        return show_message('ログインできませんでした', 'Spotify からログイン情報を受け取れませんでした。'), 400

    return redirect(url_for('menu_page'))


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login_page'))


@app.route('/menu')
@login_required
def menu_page():
    return render_template('menu.html', display_name=user.get_display_name(),
                           has_playlist=bool(session.get('playlist_id')))


@app.route('/playlists')
@login_required
def playlists_page():
    return render_template('playlists.html', playlists=playlist.get_playlists())


@app.route('/emotion_playlist')
@login_required
def emotion_playlist():
    try:
        emotions = detect_emotion()
    except RuntimeError as error:
        return show_message('カメラを使えませんでした', str(error)), 500

    if emotions is None:
        # 顔が見つからなかったときは「平常」として扱う
        emotions = {'neutral': 1.0}
        print('顔が認識されませんでした。「平常」として扱います。')

    dominant = max(emotions, key=emotions.get)
    label = EMOTION_LABELS.get(dominant, dominant)
    print(f"最も強い感情: {dominant} {emotions}")

    track_uris = playlist.get_tracks_for_emotion(dominant)
    created = playlist.create_playlist(f'Mood Music：{label}のプレイリスト', track_uris)

    scores = sorted(
        ((EMOTION_LABELS.get(e, e), round(v * 100)) for e, v in emotions.items()),
        key=lambda item: item[1], reverse=True,
    )
    return render_template('result.html',
                           title=f'今の気分は「{label}」',
                           message=f'{len(track_uris)}曲の非公開プレイリスト「{created["name"]}」を作成しました。',
                           scores=scores,
                           link=created['url'], link_text='Spotify で開く',
                           show_play=True)


@app.route('/play')
@login_required
def play():
    playlist_id = session.get('playlist_id')
    if not playlist_id:
        return show_message('再生できません', '先に「表情からプレイリストを作成」でプレイリストを作ってください。')
    device_name = playlist.play_playlist(playlist_id)
    return show_message('再生を開始しました', f'「{device_name}」でプレイリストを再生しています。')


if __name__ == '__main__':
    missing = auth.missing_settings()
    if not app.secret_key:
        missing.append('FLASK_SECRET_KEY')
    if missing:
        sys.exit('.env に次の設定がありません: ' + ', '.join(missing) +
                 '\n.env.example をコピーして .env を作り、値を入れてください。')

    # 127.0.0.1 で起動する（Spotify の戻り先と揃えるため）
    app.run(host='127.0.0.1', port=8080, debug=True)
