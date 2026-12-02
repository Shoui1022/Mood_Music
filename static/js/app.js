// app.js - Mood Music の画面の動き
//
// ・表情の判定は face-api（ブラウザで動く表情認識ライブラリ）で行い、映像は外に送らない
// ・判定した気分は「オーラ」（7色の光）として写真の上に描く
// ・プレイリストの作成はサーバーの /api/playlist に依頼する

const CONFIG = JSON.parse(document.getElementById('config').textContent);
const MOODS = CONFIG.moods;
const MOOD_KEYS = Object.keys(MOODS);

// 表情認識ライブラリ（@vladmandic/face-api 1.7.15、MIT ライセンス）はアプリに同梱している
const FACE_API_URL = '/static/vendor/face-api/face-api.esm.js';
const MODEL_URL = '/static/vendor/face-api/model/';

// face-api の感情名 → このアプリの感情名
const EXPRESSION_TO_MOOD = {
    happy: 'happy', sad: 'sad', angry: 'angry', disgusted: 'disgust',
    fearful: 'fear', surprised: 'surprise', neutral: 'neutral',
};
const SMOOTHING = 0.25;   // 判定のぶれを抑える度合い（小さいほどゆっくり変化）
const DETECT_INTERVAL = 150;

const $ = (id) => document.getElementById(id);
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const state = {
    tab: 'face',
    direction: 'match',
    scores: null,        // 表情の判定結果（なめらかにしたもの）
    faceMood: null,      // 今いちばん強い感情
    keywordMood: null,   // キーワードモードで選んだ気分
    genres: new Set(),
    lastPlaylistId: null,
    busy: false,
    cameraOn: false,
    stream: null,        // カメラの映像
    faceapi: null,       // 一度読み込んだ表情認識ライブラリ
    loopTimer: null,     // 表情の判定を繰り返すタイマー
};

// 映像の上に出す英語の表示
const EMOTION_BADGES = {
    happy: 'HAPPY!! 😀', sad: 'SAD… 😢', angry: 'ANGRY!! 😠', disgust: 'DISGUST… 🤢',
    fear: 'FEAR!? 😨', surprise: 'SURPRISE!? 😲', neutral: 'NEUTRAL 😐',
};

function showBadge(mood) {
    const badge = $('emotion-badge');
    const text = EMOTION_BADGES[mood] ?? '';
    if (badge.textContent === text) return;
    badge.textContent = text;
    badge.hidden = !text || state.tab !== 'face';
    if (!reduceMotion) {
        badge.classList.remove('is-pop');
        void badge.offsetWidth;  // アニメーションをやり直すため
        badge.classList.add('is-pop');
    }
}

function currentWeights() {
    if (state.tab === 'face') return state.scores;
    if (state.keywordMood) {
        return Object.fromEntries(MOOD_KEYS.map((k) => [k, k === state.keywordMood ? 1 : 0.1]));
    }
    return null;
}

function currentMood() {
    return state.tab === 'face' ? state.faceMood : state.keywordMood;
}

function refreshPhoto() {
    const mood = currentMood();

    const faceTab = state.tab === 'face';
    $('video').hidden = !faceTab || !state.cameraOn;
    $('camera-placeholder').hidden = !faceTab || state.cameraOn;
    if (!faceTab) $('camera-status').hidden = true;
    $('emotion-badge').hidden = !faceTab || !state.cameraOn || !state.faceMood;

    const keywordText = keywordTitle();
    $('photo-keyword').hidden = faceTab || !keywordText;
    $('photo-keyword').textContent = keywordText;

    const word = $('mood-now');
    word.textContent = mood ? MOODS[mood].label
        : faceTab ? '気分を読み取ると、ここに名前が出ます。' : '気分を選ぶと、ここに名前が出ます。';
    word.classList.toggle('is-empty', !mood);
    $('bars').hidden = !faceTab || !state.scores;
    $('camera-stop').hidden = !faceTab || !state.cameraOn;
}

// ---------- 作成ボタンの状態 ----------

function updateCreateButton() {
    let ready = false;
    let hint = '';
    if (state.tab === 'face') {
        ready = Boolean(state.faceMood);
        hint = ready
            ? `「${MOODS[state.faceMood].label}」のプレイリストを作ります。`
            : 'カメラを起動して、顔を映してください。';
    } else {
        ready = state.genres.size > 0 || $('keywords').value.trim() !== '' || Boolean(state.keywordMood);
        hint = ready ? '' : 'キーワード・ジャンル・気分のどれかを選んでください。';
    }
    $('create').disabled = !ready || state.busy;
    $('create-hint').textContent = state.busy ? '' : hint;
}

// ---------- タブ・選択肢 ----------

document.querySelectorAll('.tab').forEach((tab) => {
    tab.addEventListener('click', () => {
        state.tab = tab.dataset.tab;
        document.querySelectorAll('.tab').forEach((t) => {
            const active = t === tab;
            t.classList.toggle('is-active', active);
            t.setAttribute('aria-selected', String(active));
        });
        document.querySelectorAll('.tab-panel').forEach((panel) => {
            panel.hidden = panel.dataset.panel !== state.tab;
        });
        refreshPhoto();
        updateCreateButton();
    });
});

document.querySelectorAll('.segmented button').forEach((button) => {
    button.addEventListener('click', () => {
        state.direction = button.dataset.direction;
        document.querySelectorAll('.segmented button').forEach((b) => {
            const active = b === button;
            b.classList.toggle('is-active', active);
            b.setAttribute('aria-checked', String(active));
        });
    });
});

function makeChip(label, onToggle, extraClass = '') {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = `chip ${extraClass}`.trim();
    chip.textContent = label;
    chip.setAttribute('aria-pressed', 'false');
    chip.addEventListener('click', () => onToggle(chip));
    return chip;
}

function setPressed(chip, on) {
    chip.classList.toggle('is-active', on);
    chip.setAttribute('aria-pressed', String(on));
}

for (const [value, label] of Object.entries(CONFIG.genres)) {
    $('genre-chips').append(makeChip(label, (chip) => {
        if (state.genres.has(value)) {
            state.genres.delete(value);
        } else if (state.genres.size < 5) {
            state.genres.add(value);
        }
        setPressed(chip, state.genres.has(value));
        refreshPhoto();
        updateCreateButton();
    }));
}

for (const [value, mood] of Object.entries(MOODS)) {
    const chip = makeChip(mood.label, () => {
        state.keywordMood = state.keywordMood === value ? null : value;
        document.querySelectorAll('#mood-chips .chip').forEach((c) => setPressed(c, false));
        if (state.keywordMood) setPressed(chip, true);
        refreshPhoto();
        updateCreateButton();
    });
    $('mood-chips').append(chip);
}

$('keywords').addEventListener('input', () => {
    refreshPhoto();
    updateCreateButton();
});

function keywordTitle() {
    const keywords = $('keywords').value.trim();
    const genreLabels = [...state.genres].map((g) => CONFIG.genres[g]);
    return keywords || genreLabels.slice(0, 2).join(' と ') || '';
}

// ---------- カメラと表情の判定 ----------

function renderBars() {
    const list = $('bars');
    if (!list.children.length) {
        for (const [key, mood] of Object.entries(MOODS)) {
            const li = document.createElement('li');
            li.dataset.mood = key;
            li.innerHTML = '<span class="bar-name"></span><span class="bar"><span></span></span><span class="bar-value">0%</span>';
            li.querySelector('.bar-name').textContent = mood.label;
            list.append(li);
        }
    }
    for (const li of list.children) {
        const value = Math.round((state.scores?.[li.dataset.mood] ?? 0) * 100);
        li.querySelector('.bar > span').style.width = `${value}%`;
        li.querySelector('.bar-value').textContent = `${value}%`;
        li.classList.toggle('is-top', li.dataset.mood === state.faceMood);
    }
}

function showCameraStatus(text) {
    const status = $('camera-status');
    status.hidden = !text || state.tab !== 'face';
    status.textContent = text ?? '';
}

async function loadFaceApi() {
    if (state.faceapi) return state.faceapi;
    const faceapi = await import(FACE_API_URL);
    await faceapi.tf.setBackend('webgl').catch(() => faceapi.tf.setBackend('cpu'));
    await faceapi.tf.ready();
    await Promise.all([
        faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL),
        faceapi.nets.faceExpressionNet.loadFromUri(MODEL_URL),
    ]);
    state.faceapi = faceapi;
    return faceapi;
}

async function startCamera() {
    const button = $('camera-start');
    button.disabled = true;
    button.textContent = '準備しています…';
    showCameraStatus(null);

    try {
        const faceapi = await loadFaceApi();
        state.stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: 'user' }, audio: false });
        const video = $('video');
        video.srcObject = state.stream;
        await video.play();
        state.cameraOn = true;
        button.disabled = false;
        refreshPhoto();
        detectLoop(faceapi, video);
    } catch (error) {
        console.error(error);
        button.disabled = false;
        button.textContent = 'もう一度試す';
        const denied = error?.name === 'NotAllowedError';
        showCameraStatus(denied
            ? 'カメラの使用が許可されていません。アドレスバー横のカメラのアイコンから許可してください。'
            : 'カメラか表情認識の準備に失敗しました。ページを読み込み直して、もう一度お試しください。');
    }
}

function detectLoop(faceapi, video) {
    const options = new faceapi.TinyFaceDetectorOptions({ inputSize: 224, scoreThreshold: 0.5 });

    const tick = async () => {
        const result = await faceapi.detectSingleFace(video, options).withFaceExpressions();
        if (!state.cameraOn) return;  // 判定中にカメラが止められた
        if (result) {
            showCameraStatus(null);
            const next = {};
            for (const [expression, value] of Object.entries(result.expressions)) {
                const mood = EXPRESSION_TO_MOOD[expression];
                if (!mood) continue;
                const previous = state.scores?.[mood] ?? value;
                next[mood] = previous + (value - previous) * SMOOTHING;
            }
            state.scores = next;
            state.faceMood = Object.entries(next).sort((a, b) => b[1] - a[1])[0][0];
            renderBars();
            showBadge(state.faceMood);
            if (state.tab === 'face') refreshPhoto();
            updateCreateButton();
        } else {
            showCameraStatus('顔が見つかりません。カメラに顔を向けてください。');
        }
        if (state.cameraOn) state.loopTimer = setTimeout(tick, DETECT_INTERVAL);
    };
    tick();
}

function stopCamera() {
    state.cameraOn = false;
    clearTimeout(state.loopTimer);
    state.stream?.getTracks().forEach((track) => track.stop());  // カメラのランプも消える
    state.stream = null;
    $('video').srcObject = null;
    showCameraStatus(null);
    $('emotion-badge').textContent = '';

    // 最後に読み取った気分は残しておき、そのまま作成できるようにする
    $('camera-message').textContent = state.faceMood
        ? `カメラを止めました。最後に読み取った「${MOODS[state.faceMood].label}」でプレイリストを作れます。`
        : 'カメラを止めました。';
    $('camera-start').textContent = 'もう一度起動';
    refreshPhoto();
    $('camera-start').focus();
}

$('camera-start').addEventListener('click', startCamera);
$('camera-stop').addEventListener('click', stopCamera);

// ---------- 表紙画像を作る（オーラ写真） ----------

async function drawCover(weights, title) {
    const size = 640;
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = size;
    const ctx = canvas.getContext('2d');

    await document.fonts.load('80px "Dela Gothic One"').catch(() => {});

    ctx.fillStyle = '#1E1C28';
    ctx.fillRect(0, 0, size, size);

    // 強い感情ほど大きく濃い光にする
    const entries = MOOD_KEYS.map((k) => [k, weights ? (weights[k] ?? 0) : 0.35]);
    const spots = [[0.2, 0.22], [0.82, 0.25], [0.18, 0.8], [0.84, 0.82], [0.5, 0.08], [0.5, 0.95], [0.05, 0.5]];
    ctx.globalCompositeOperation = 'screen';
    if ('filter' in ctx) ctx.filter = 'blur(30px)';
    const glow = (color, x, y, radius, strength) => {
        const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius);
        const alpha = Math.round(Math.min(1, strength) * 255).toString(16).padStart(2, '0');
        gradient.addColorStop(0, color + alpha);
        gradient.addColorStop(0.25, color + alpha);
        gradient.addColorStop(1, color + '00');
        ctx.fillStyle = gradient;
        ctx.fillRect(0, 0, size, size);
    };
    entries.forEach(([key, value], i) => {
        const [x, y] = spots[i];
        glow(MOODS[key].color, x * size, y * size, size * (0.3 + value * 0.5), 0.08 + value * 0.92);
    });
    // いちばん強い気分は、中央にも大きく光らせる
    const [topKey, topValue] = [...entries].sort((a, b) => b[1] - a[1])[0];
    if (weights) glow(MOODS[topKey].color, size * 0.55, size * 0.45, size * 0.6, 0.5 + topValue * 0.4);
    ctx.filter = 'none';
    ctx.globalCompositeOperation = 'source-over';

    // タイトル
    ctx.fillStyle = '#FBFBFD';
    ctx.textBaseline = 'alphabetic';
    let fontSize = 120;
    const font = (s) => `${s}px "Dela Gothic One", sans-serif`;
    ctx.font = font(fontSize);
    while (ctx.measureText(title).width > size - 96 && fontSize > 40) {
        fontSize -= 4;
        ctx.font = font(fontSize);
    }
    ctx.fillText(title, 48, size - 64);
    ctx.font = '28px "Dela Gothic One", sans-serif';
    ctx.fillText('Mood Music', 48, 76);

    return canvas.toDataURL('image/jpeg', 0.88);
}

// ---------- プレイリストを作る ----------

function showResultState(name) {
    for (const id of ['result-empty', 'result-loading', 'result-body']) {
        $(id).hidden = id !== name;
    }
    $('result-error').hidden = true;
}

function showError(message) {
    $('result-error').textContent = message;
    $('result-error').hidden = false;
}

async function postJSON(url, body) {
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    if (response.status === 401 && data.login) {
        window.location.href = '/';
        throw new Error(data.error);
    }
    if (!response.ok) throw new Error(data.error || 'うまくいきませんでした。もう一度お試しください。');
    return data;
}

function setPlayerTrack(url) {
    // 1曲ずつ埋め込む（非公開プレイリストは埋め込みで表示できないため）
    const id = url?.split('/track/')[1]?.split('?')[0];
    if (id) $('player').src = `https://open.spotify.com/embed/track/${id}?utm_source=generator&theme=0`;
}

function renderResult(data, coverDataUrl, caption) {
    $('result-cover').src = coverDataUrl;
    $('result-kind').textContent = caption;
    $('result-title').textContent = data.playlist.name.replace(/^Mood Music｜/, '').replace(/｜[^｜]*$/, '');
    $('result-open').href = data.playlist.url;
    $('play-message').textContent = '';

    const list = $('tracks');
    list.replaceChildren();
    data.tracks.forEach((track, index) => {
        const li = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'track';
        const art = document.createElement(track.image ? 'img' : 'span');
        if (track.image) {
            art.src = track.image;
            art.alt = '';
        } else {
            art.className = 'noimg';
        }
        const text = document.createElement('span');
        text.className = 'track-text';
        const name = document.createElement('strong');
        name.textContent = track.name;
        const artist = document.createElement('small');
        artist.textContent = track.artists;
        text.append(name, artist);
        button.append(art, text);
        button.addEventListener('click', () => {
            setPlayerTrack(track.url);
            list.querySelectorAll('.track').forEach((b) => b.classList.remove('is-playing'));
            button.classList.add('is-playing');
        });
        if (index === 0) button.classList.add('is-playing');
        li.append(button);
        list.append(li);
    });
    setPlayerTrack(data.tracks[0]?.url);
    showResultState('result-body');
}

$('create').addEventListener('click', async () => {
    if (state.busy) return;
    state.busy = true;
    updateCreateButton();
    showResultState('result-loading');
    $('result').scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });

    const today = new Date().toLocaleDateString('ja-JP', { month: 'long', day: 'numeric' });
    const directionLabel = state.direction === 'lift' ? '切り替える' : '寄り添う';
    const common = {
        direction: state.direction,
        count: Number($('count').value),
        include_top: $('include-top').checked,
    };
    let body, coverTitle, caption;
    const weights = currentWeights();

    if (state.tab === 'face') {
        const mood = state.faceMood;
        coverTitle = MOODS[mood].label;
        caption = `${today}、表情から（${directionLabel}）`;
        body = { ...common, mode: 'face', mood };
    } else {
        coverTitle = keywordTitle() || MOODS[state.keywordMood]?.label || 'Mix';
        caption = `${today}、キーワード・ジャンルから`;
        body = {
            ...common, mode: 'keyword', keywords: $('keywords').value.trim(),
            genres: [...state.genres], mood: state.keywordMood,
        };
    }

    const cover = await drawCover(weights, coverTitle);
    body.cover = cover.split(',')[1];

    try {
        const data = await postJSON('/api/playlist', body);
        state.lastPlaylistId = data.playlist.id;
        renderResult(data, cover, caption);
        loadRecent();
    } catch (error) {
        showResultState(state.lastPlaylistId ? 'result-body' : 'result-empty');
        showError(error.message);
    } finally {
        state.busy = false;
        updateCreateButton();
    }
});

$('result-play').addEventListener('click', async () => {
    try {
        const data = await postJSON('/api/play', { playlist_id: state.lastPlaylistId });
        $('play-message').textContent = data.message;
    } catch (error) {
        $('play-message').textContent = error.message;
    }
});

// ---------- 最近作ったプレイリスト ----------

async function loadRecent() {
    const row = $('recent');
    try {
        const response = await fetch('/api/recent');
        if (!response.ok) throw new Error();
        const { playlists } = await response.json();
        row.replaceChildren();
        if (!playlists.length) {
            const p = document.createElement('p');
            p.className = 'hint';
            p.textContent = '最初の1枚を作ると、ここに並びます。';
            row.append(p);
            return;
        }
        for (const item of playlists) {
            const a = document.createElement('a');
            a.className = 'recent-item print';
            a.href = item.url;
            a.target = '_blank';
            a.rel = 'noopener';
            let img;
            if (item.image) {
                img = document.createElement('img');
                img.alt = '';
                img.src = item.image;
            } else {
                img = document.createElement('span');
                img.className = 'recent-placeholder';
            }
            const name = document.createElement('span');
            name.textContent = item.name.replace(/^Mood Music｜/, '').replace(/｜/g, ' ');
            a.append(img, name);
            row.append(a);
        }
    } catch {
        row.replaceChildren();
        const p = document.createElement('p');
        p.className = 'hint';
        p.textContent = '一覧を読み込めませんでした。';
        row.append(p);
    }
}

refreshPhoto();
updateCreateButton();
loadRecent();
