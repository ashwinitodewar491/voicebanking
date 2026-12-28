"""Voice bot load test: each virtual user holds a real WebRTC voice conversation, no browser needed.

A virtual user repeats this until --duration is over:
  POST /start -> WebRTC offer -> wait for the welcome message -> ask --turns questions -> disconnect

Usage: python load-test/voice_load_test.py --users 5 --duration 120      (see README.md)
"""
import argparse
import asyncio
import csv
import hashlib
import io
import itertools
import json
import os
import random
import shutil
import sys
import time
import uuid
from collections import Counter
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import aiohttp
import av
import edge_tts
import numpy as np
from aiortc import (RTCConfiguration, RTCIceServer, RTCPeerConnection,
                    RTCSessionDescription)
from aiortc.mediastreams import MediaStreamError, MediaStreamTrack

import report

HERE = Path(__file__).resolve().parent
TARGET = HERE.parent / "target" / "voice-load"

# Addresses, phone numbers and the OTP are not kept in the repo: see setting() and the main README.md.
# Prod also needs --allow-prod, so nobody loads the live bot by accident.
ENVIRONMENTS = {"stage": "VB_STAGE_UI_URL", "dev": "VB_DEV_UI_URL", "prod": "VB_PROD_VOICE_URL"}
# The languages the app offers under /in, and the voice that speaks each one's questions.
VOICES = {
    "en": "en-IN-NeerjaNeural", "hi": "hi-IN-SwaraNeural", "ta": "ta-IN-PallaviNeural",
    "kn": "kn-IN-SapnaNeural", "te": "te-IN-ShrutiNeural", "ml": "ml-IN-SobhanaNeural",
    "bn": "bn-IN-TanishaaNeural", "mr": "mr-IN-AarohiNeural", "gu": "gu-IN-DhwaniNeural",
}

RATE = 48000
FRAME = RATE // 50             # 20 ms
RAW_RATE = 16000               # rate the web app uses for its raw-turn upload
CONNECT_TIMEOUT = 30
WELCOME_TIMEOUT = 30
SETTLE = 1.5                   # quiet time after the bot stops before the turn counts as finished


class StepError(Exception):
    """A failure with a short category, so the summary can group errors."""

    def __init__(self, category, detail=""):
        super().__init__(f"{category}: {detail}" if detail else category)
        self.category = category


# ---------------------------------------------------------------- settings

def read_env_file():
    """KEY=value lines from .env in the repo root, or from the file named in VB_ENV_FILE."""
    named = os.environ.get("VB_ENV_FILE", "").strip()
    path = Path(named) if named else HERE.parent / ".env"
    if not path.is_file():
        if named:
            sys.exit(f"VB_ENV_FILE points to a file that does not exist: {path}")
        return {}
    found = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, equals, value = line.partition("=")
        if equals and not key.strip().startswith("#"):
            found[key.strip()] = value.strip().strip("\"'")
    return found


def setting(name, file_values):
    """An environment variable (such as one set by Jenkins or a vault) wins over the .env file."""
    value = os.environ.get(name, "").strip() or file_values.get(name, "")
    if not value:
        sys.exit(f"{name} is not set. Add it to .env in the project root (see README.md), "
                 f"or set {name} as an environment variable.")
    return value


def addresses(env, url):
    """(login, voice, bank) addresses. The app adds /in to voice session calls only (stage), so an /in at the
    end of the given address is ignored for the others. Prod keeps customer data under a different path."""
    root = url.rstrip("/").removesuffix("/in")
    return root, root + ("/in" if env == "stage" else ""), root + ("/java-api" if env == "prod" else "/api/v1")


# ---------------------------------------------------------------- audio

async def load_question(text, voice):
    """Text -> 48 kHz mono int16 speech with silence trimmed off both ends. Cached on disk."""
    cache = TARGET / "audio" / (hashlib.sha256(f"{voice}|{text}".encode()).hexdigest()[:16] + ".npy")
    if cache.exists():
        return np.load(cache)
    mp3 = b""
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            mp3 += chunk["data"]
    resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
    parts = []
    with av.open(io.BytesIO(mp3)) as container:
        for frame in container.decode(audio=0):
            parts += [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
    pcm = np.concatenate(parts).astype(np.int16)
    loud = np.flatnonzero(np.abs(pcm.astype(np.int32)) > 300)
    pcm = pcm[loud[0]:loud[-1] + 1]
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.save(cache, pcm)
    return pcm


def read_questions(path, languages):
    """{language: [(kind, question), ...]}. Lines before the first [language] heading count as English."""
    found, language = {}, "en"
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            language = line[1:-1].strip().lower()
        elif line and not line.startswith("#"):
            kind, bar, text = line.partition("|")
            found.setdefault(language, []).append((kind.strip().lower(), text.strip()) if bar else ("", line))
    missing = [x for x in languages if not found.get(x)]
    if missing:
        sys.exit(f"{path} has no questions for: {', '.join(missing)}")
    return {x: found[x] for x in languages}


def pick(pool, count):
    """Random order, and no question repeats until all of them have been asked."""
    chosen = []
    while len(chosen) < count:
        chosen += random.sample(pool, len(pool))
    return chosen[:count]


class Microphone(MediaStreamTrack):
    """Sends silence until speak() is called, then the question in real time."""
    kind = "audio"

    def __init__(self):
        super().__init__()
        self._pcm = None
        self._pos = 0
        self._done = None
        self._pts = 0
        self._start = None

    async def speak(self, pcm):
        self._done = asyncio.get_running_loop().create_future()
        self._pcm, self._pos = pcm, 0
        await self._done

    async def recv(self):
        if self.readyState != "live":
            raise MediaStreamError
        if self._start is None:
            self._start = time.monotonic()
        delay = self._start + self._pts / RATE - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)

        data = np.zeros(FRAME, dtype=np.int16)
        if self._pcm is not None:
            part = self._pcm[self._pos:self._pos + FRAME]
            data[:len(part)] = part
            self._pos += FRAME
            if self._pos >= len(self._pcm):
                self._pcm = None
                if not self._done.done():
                    self._done.set_result(None)

        frame = av.AudioFrame.from_ndarray(data.reshape(1, -1), format="s16", layout="mono")
        frame.sample_rate = RATE
        frame.pts = self._pts
        frame.time_base = Fraction(1, RATE)
        self._pts += FRAME
        return frame


# ---------------------------------------------------------------- login

async def login(http, base, bank_base, phone, otp):
    """Same calls as the web app's OTP login, plus its lookup of the bank customer by phone."""
    device_id = hashlib.sha256(phone.encode()).hexdigest()

    async def call(method, path, host=base, **kw):
        async with http.request(method, host + path, **kw) as r:
            if r.status != 200:
                raise StepError("login_failed", f"{phone} {path} HTTP {r.status} {(await r.text())[:150]}")
            return await r.json()

    # Checked first, so an OTP is never requested for a number that is not a registered customer.
    bank = (await call("POST", "/customers/info/phone-number", bank_base,
                       json={"mobileNumber": phone}, headers={"deviceId": "false"})).get("data") or {}
    if not bank.get("customerId"):
        raise StepError("login_failed", f"no bank customer found for {phone}")
    await call("POST", "/auth/send-otp", json={"mobile_number": phone})
    tokens = await call("POST", "/auth/verify-otp",
                        json={"mobile_number": phone, "otp": otp, "device_id": device_id})
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    me = await call("GET", "/auth/me", headers=headers)
    return {"phone": phone, "device_id": device_id, "headers": headers, "me": me, "bank": bank,
            "truth": await bank_data(call, bank_base, bank["customerId"], headers)}


async def bank_data(call, bank_base, customer, headers):
    """Real balances and latest transactions, from the calls behind the app's home screen, to check replies
    against. None if they can't be read: the load test still runs, but those replies are not checked."""
    try:
        found = await call("POST", "/accounts/list", bank_base, json={"customerId": customer},
                           headers={"deviceId": "false"})
        accounts = []
        for a in found["data"]["accountList"]:
            ids = {"customerId": customer, "accountId": a["accountId"]}
            balance = await call("POST", "/api/balance", json=ids, headers=headers)
            recent = await call("POST", "/api/transactions/recent", headers=headers,
                                json={"accountId": a["accountId"], "page": 0, "size": 5})
            accounts.append({"type": a["accountType"].upper(), "balance": float(balance["balance"]),
                             "transactions": [float(t["amount"]) for t in recent.get("transactionList") or []]})
        return accounts
    except (StepError, aiohttp.ClientError, asyncio.TimeoutError, KeyError, TypeError, ValueError) as e:
        print(f"  could not read bank data for {customer}, its replies won't be checked: {e!r}")
        return None


# ---------------------------------------------------------------- one voice session

class VoiceSession:
    def __init__(self, http, base, account, language, args):
        self.http, self.base, self.account, self.args = http, base, account, args
        self.language = language
        self.id = uuid.uuid4().hex[:8]
        self.pc = None
        self.dc = None
        self.mic = Microphone()
        self.tasks = []
        self.raw_url = None
        self.turn_seq = 0
        self.changed = asyncio.Event()
        self.closed = False
        self.bot_ready = False
        self.hold = False               # bot said "please wait" and is still working
        self.reset_turn()

    def reset_turn(self):
        self.transcript = ""
        self.t_transcript = None
        self.t_first_reply = None       # first time the bot speaks, may be a "please wait"
        self.t_answer = None            # first time the bot speaks outside a hold
        self.t_stopped = None
        self.bot_speaking = False
        self.bot_text = ""

    async def connect(self):
        acc = self.account
        me, bank = acc["me"], acc["bank"]
        body = {
            "customer_id": bank["customerId"],
            "base_customer_id": me.get("base_customer_id") or bank["customerId"],
            "voiceprint_id": me["customer_id"],
            "is_voice_print": bool(me.get("is_voiceprint_registered")),
            "user_name": bank.get("name") or "User",
            "cust_name": bank.get("name") or "",
            "timezone": "Asia/Calcutta",
            "language": self.language, "lang": self.language,
            "mobile_number": acc["phone"],
            "device_id": acc["device_id"],
            "auth_session_id": f"session-{int(time.time() * 1000)}-{uuid.uuid4().hex[:8]}",
            "raw_mic": True,
        }
        async with self.http.post(self.base + "/start", json={"body": body},
                                  headers=acc["headers"]) as r:
            if r.status != 200:
                raise StepError(f"start_http_{r.status}", (await r.text())[:150])
            info = await r.json()
        session_id = info.get("sessionId") or info.get("session_id")
        if not session_id:
            raise StepError("start_no_session", str(info)[:150])
        self.raw_url = f"{self.base}/sessions/{session_id}/raw-turn"

        servers = [RTCIceServer(urls=s["urls"], username=s.get("username"),
                                credential=s.get("credential"))
                   for s in (info.get("iceConfig") or {}).get("iceServers") or []]
        self.pc = RTCPeerConnection(RTCConfiguration(iceServers=servers))
        self.pc.addTransceiver(self.mic, direction="sendrecv")
        self.pc.addTransceiver("video", direction="sendrecv")   # the app always offers this too
        self.dc = self.pc.createDataChannel("chat", ordered=True)
        self.dc.on("open", self._on_open)
        self.dc.on("message", self._on_message)
        self.dc.on("close", self._on_closed)

        @self.pc.on("connectionstatechange")
        def _():
            if self.pc.connectionState in ("failed", "closed"):
                self._on_closed()

        @self.pc.on("track")
        def _(track):
            self.tasks.append(asyncio.create_task(self._drain(track)))

        await self.pc.setLocalDescription(await self.pc.createOffer())
        await self._send_offer(f"{self.base}/sessions/{session_id}/api/offer")
        await self.wait(lambda: self.bot_ready, CONNECT_TIMEOUT, "bot_not_ready")

    async def _send_offer(self, url):
        offer = {"sdp": self.pc.localDescription.sdp, "type": self.pc.localDescription.type,
                 "pc_id": None, "restart_pc": False, "force_fresh_peer": True}
        for attempt in range(5):        # same retry rule as the web app
            async with self.http.post(url, json=offer, headers=self.account["headers"]) as r:
                text = await r.text()
                if r.status == 200:
                    data = json.loads(text)
                    answer = data if data.get("sdp") else data.get("answer") or data["data"]
                    await self.pc.setRemoteDescription(
                        RTCSessionDescription(sdp=answer["sdp"], type="answer"))
                    return
                if r.status not in (409, 503) or "busy" not in text.lower() or attempt == 4:
                    raise StepError(f"offer_http_{r.status}", text[:150])
            await asyncio.sleep(min(0.25 * 2 ** attempt, 2))

    async def _drain(self, track):
        """Incoming media must be consumed or it piles up in memory."""
        try:
            while True:
                await track.recv()
        except MediaStreamError:
            pass

    def _send(self, message):
        if self.dc and self.dc.readyState == "open":
            self.dc.send(message if isinstance(message, str) else json.dumps(message))

    def _set_mic(self, on):
        self._send({"type": "signalling",
                    "message": {"type": "trackStatus", "receiver_index": 0, "enabled": on}})

    def _on_open(self):
        self._send({"label": "rtvi-ai", "type": "client-ready", "id": uuid.uuid4().hex[:8],
                    "data": {"version": "1.2.0", "about": {"library": "voice-load-test"}}})
        self._set_mic(False)
        self.tasks.append(asyncio.create_task(self._ping()))

    async def _ping(self):
        while not self.closed:
            self._send(f"ping: {int(time.time() * 1000)}")
            await asyncio.sleep(1)

    def _on_closed(self):
        self.closed = True
        self.changed.set()

    def _on_message(self, raw):
        now = time.monotonic()
        try:
            msg = json.loads(raw)
        except (ValueError, TypeError):
            return
        kind, data = msg.get("type"), msg.get("data") or {}
        if self.args.debug and kind not in ("bot-tts-text", "bot-llm-text", "metrics"):
            print(f"    [{self.account['phone'][-4:]}] {kind} {json.dumps(data)[:200]}")

        if kind == "bot-ready":
            self.bot_ready = True
        elif kind == "user-transcription" and data.get("final"):
            self.transcript = (self.transcript + " " + data.get("text", "")).strip()
            self.t_transcript = now
        elif kind == "server-message" and data.get("type") == "ASSISTANT_HOLD":
            self.hold = data.get("active") is not False
            if self.hold and self.bot_speaking:
                self.t_answer = None    # what we are hearing is the "please wait", not the answer
        elif kind == "bot-started-speaking":
            self.bot_speaking = True
            self.t_first_reply = self.t_first_reply or now
            if not self.hold:
                self.t_answer = self.t_answer or now
        elif kind == "bot-stopped-speaking":
            self.bot_speaking = False
            self.hold = False           # same rule as the app: the "please wait" phrase is over
            self.t_stopped = now
        elif kind == "bot-llm-text":
            self.bot_text += data.get("text", "")
        elif kind == "signalling" and (msg.get("message") or {}).get("type") == "peerLeft":
            self.closed = True
        self.changed.set()

    async def wait(self, condition, timeout, category):
        deadline = time.monotonic() + timeout
        while not condition():
            if self.closed:
                raise StepError("session_dropped", f"while waiting: {category}")
            left = deadline - time.monotonic()
            if left <= 0:
                raise StepError(category)
            self.changed.clear()
            try:
                await asyncio.wait_for(self.changed.wait(), min(left, 0.25))
            except asyncio.TimeoutError:
                pass

    def _bot_finished(self):
        return (self.t_answer and not self.bot_speaking and not self.hold and self.t_stopped
                and time.monotonic() - self.t_stopped > SETTLE)

    async def welcome(self):
        await self.wait(self._bot_finished, WELCOME_TIMEOUT, "no_welcome")

    async def ask(self, pcm):
        """Hold to speak, ask, release, wait for the reply. Returns timings in seconds."""
        self.reset_turn()
        self.hold = False
        tail = np.zeros(int(RATE * self.args.trailing_silence), dtype=np.int16)
        self._set_mic(True)
        await asyncio.sleep(0.12)       # the app plays a short beep before listening
        await self.mic.speak(pcm)
        t_end = time.monotonic()
        await self.mic.speak(tail)
        self._set_mic(False)
        self.tasks.append(asyncio.create_task(self._upload_raw(np.concatenate([pcm, tail]))))

        limit = self.args.reply_timeout
        await self.wait(lambda: self.t_transcript or self.t_answer, limit, "no_transcription")
        await self.wait(lambda: self.t_answer, limit, "no_reply")
        await self.wait(self._bot_finished, 90, "reply_never_finished")
        return {
            "stt_s": self.t_transcript - t_end if self.t_transcript else None,
            "first_reply_s": self.t_first_reply - t_end,
            "answer_s": self.t_answer - t_end,
        }

    async def _upload_raw(self, pcm):
        """The app also uploads the untouched mic audio after each question."""
        await asyncio.sleep(0.4)
        self.turn_seq += 1
        n = len(pcm) // 3 * 3
        raw = pcm[:n].reshape(-1, 3).mean(axis=1).astype("<i2").tobytes()
        headers = {**self.account["headers"], "Content-Type": "application/octet-stream",
                   "x-turn-seq": str(self.turn_seq),
                   "x-mic-settings": "echoCancellation=false noiseSuppression=false "
                                     "autoGainControl=false sampleRate=48000"}
        try:
            async with self.http.post(self.raw_url, data=raw, headers=headers) as r:
                if r.status >= 400 and self.args.debug:
                    print(f"    raw-turn upload HTTP {r.status}")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            pass                        # the app also carries on without it

    async def close(self):
        self.closed = True
        for t in self.tasks:
            t.cancel()
        self.mic.stop()
        if self.pc:
            await self.pc.close()


# ---------------------------------------------------------------- load

REPORT_FILES = ("report.html", "junit.xml", "summary.txt", "questions.csv", "sessions.csv")


def clear_old_reports(out):
    """Delete the reports of earlier runs, so only this run's are left. Keeps the audio cache."""
    for old in TARGET.glob("*") if TARGET.is_dir() else []:
        if old.name != "audio":
            shutil.rmtree(old) if old.is_dir() else old.unlink()
    # An --output folder outside target/voice-load may hold other files: delete only ours.
    for name in REPORT_FILES:
        (out / name).unlink(missing_ok=True)



class Results:
    def __init__(self):
        self.sessions, self.turns, self.max_lag = [], [], 0.0
        self.active = self.peak = 0


def describe(error):
    if isinstance(error, StepError):
        return error.category, str(error)
    if isinstance(error, asyncio.TimeoutError):
        return "http_timeout", "HTTP request timed out"
    return type(error).__name__, f"{type(error).__name__}: {error}"


async def virtual_user(number, http, base, account, questions, next_language, args, results, start_at, stop_at):
    await asyncio.sleep(max(0, start_at - time.monotonic()))
    while time.monotonic() < stop_at:
        language = next(next_language)  # fixed for the whole session, as in the app
        session = VoiceSession(http, base, account, language, args)
        row = {"session": session.id, "user": number, "phone": account["phone"], "language": language, "started": datetime.now().isoformat("T", "seconds"),
               "connect_s": None, "welcome_s": None, "turns_ok": 0, "error": ""}
        turn = None
        t0 = time.monotonic()
        results.active += 1
        try:
            await session.connect()
            row["connect_s"] = time.monotonic() - t0
            results.peak = max(results.peak, results.active)
            await session.welcome()
            row["welcome_s"] = session.t_answer - t0
            for kind, text, pcm in pick(questions[language], args.turns):
                if time.monotonic() >= stop_at:
                    break
                turn = {"session": session.id, "user": number, "phone": account["phone"], "language": language, "active_users": results.active,
                        "at": datetime.now().isoformat("T", "seconds"), "kind": kind, "question": text,
                        "heard": "", "reply": "", "stt_s": None, "first_reply_s": None,
                        "answer_s": None, "error": ""}
                results.turns.append(turn)
                turn.update(await session.ask(pcm))
                turn["heard"], turn["reply"] = session.transcript, session.bot_text[:2000]
                row["turns_ok"] += 1
                print(f"  user {number} [{language}]: \"{text}\" -> reply in {turn['answer_s']:.1f}s")
                turn = None
                await asyncio.sleep(args.think_time)
        except asyncio.CancelledError:  # Ctrl+C: an unfinished question is neither pass nor fail
            if turn is not None:
                results.turns.remove(turn)
            raise
        except Exception as e:          # one user's failure must never stop the others
            category, detail = describe(e)
            row["error"] = category
            if turn is not None:
                turn["error"] = category
                turn["heard"], turn["reply"] = session.transcript, session.bot_text[:2000]
            print(f"  user {number} [{language}]: FAILED {detail}")
        finally:
            results.active -= 1
            results.sessions.append(row)
            await session.close()
        await asyncio.sleep(3 if row["error"] else 1)


async def watch_lag(results):
    """If this script itself falls behind, the timings describe this PC and not the bot."""
    while True:
        t = time.monotonic()
        await asyncio.sleep(0.1)
        results.max_lag = max(results.max_lag, time.monotonic() - t - 0.1)


def stats(values):
    values = [v for v in values if v is not None]
    if not values:
        return "no data"
    p50, p95 = np.percentile(values, [50, 95])
    return f"p50 {p50:6.2f}s   p95 {p95:6.2f}s   max {max(values):6.2f}s"


def summarise(results, args):
    sessions, turns = results.sessions, results.turns
    connected = sum(s["connect_s"] is not None for s in sessions)
    good = [t for t in turns if not t["error"]]
    errors = Counter(s["error"] for s in sessions if s["error"])

    def pct(a, b):
        return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "0/0"

    lines = [
        "", "=" * 66,
        f"VOICE LOAD TEST  env={args.env}  users={args.users}  duration={args.duration}s",
        f"Voice address          : {args.voice_url}",
        "=" * 66,
        f"Peak connected users   : {results.peak}",
        f"Sessions connected     : {pct(connected, len(sessions))}",
        f"Questions answered     : {pct(len(good), len(turns))}",
        f"Connect time           : {stats([s['connect_s'] for s in sessions])}",
        f"Speech to text         : {stats([t['stt_s'] for t in good])}",
        f"First bot voice        : {stats([t['first_reply_s'] for t in good])}",
        f"Answer (main number)   : {stats([t['answer_s'] for t in good])}",
        f"Reply check            : {report.tally(turns)}",
        "Errors                 : " + (", ".join(f"{k} x{v}" for k, v in errors.most_common()) or "none"),
    ]
    languages = list(dict.fromkeys(s["language"] for s in sessions))
    if len(languages) > 1:
        lines.append("By language, answer times:")
        for x in languages:
            mine = [t for t in turns if t["language"] == x]
            ok = [t["answer_s"] for t in mine if not t["error"]]
            lines.append(f"  {x}  answered {pct(len(ok), len(mine)):<14} {stats(ok)}")
    if results.max_lag > 0.25:
        lines.append(f"WARNING: this PC fell behind by up to {results.max_lag:.2f}s, so timings may be "
                     "too high. Use fewer users or split them across machines.")
    return "\n".join(lines)


def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()})


async def run(args):
    base = args.base_url
    texts = read_questions(args.questions, args.languages)
    source = Path(args.phones)
    listed = source.read_text(encoding="utf-8-sig").splitlines() if source.is_file() else args.phones.split(",")
    phones = list(dict.fromkeys(p.strip() for p in listed if p.strip() and not p.strip().startswith("#")))
    if args.users > len(phones):
        sys.exit(f"{args.users} users need {args.users} different phones, but only {len(phones)} given. "
                 "The bot allows one voice session per customer: a second one disconnects the first. "
                 "Add more registered test numbers to VB_LOAD_PHONES, or pass them with --phones.")

    out = Path(args.output) if args.output else TARGET / datetime.now().strftime("%Y%m%d-%H%M%S")
    clear_old_reports(out)
    print(f"Preparing questions in {len(texts)} language(s): {', '.join(texts)}...")
    questions = {}
    for x, items in texts.items():
        audio = await asyncio.gather(*(load_question(text, VOICES[x]) for _, text in items))
        questions[x] = [(kind, text, pcm) for (kind, text), pcm in zip(items, audio)]
    next_language = itertools.cycle(questions)      # shared, so sessions spread evenly over languages

    results = Results()
    connector = aiohttp.TCPConnector(limit=0)
    async with aiohttp.ClientSession(connector=connector,
                                     timeout=aiohttp.ClientTimeout(total=30)) as http:
        used = phones[:args.users]
        print(f"Logging in {len(used)} account(s) on {args.env}...")
        try:
            accounts = await asyncio.gather(*(login(http, base, args.bank_url, p, args.otp) for p in used))
        except StepError as e:
            sys.exit(f"Could not log in. {e}")

        print(f"Starting {args.users} user(s) over {args.ramp_up}s, running {args.duration}s. Ctrl+C to stop.")
        begin = time.monotonic()
        lag = asyncio.create_task(watch_lag(results))
        users = [asyncio.create_task(virtual_user(
            i + 1, http, args.voice_url, accounts[i], questions, next_language, args, results,
            begin + args.ramp_up * i / args.users, begin + args.duration)) for i in range(args.users)]
        try:
            await asyncio.gather(*users)
        except asyncio.CancelledError:
            print("\nStopping, closing sessions...")
            await asyncio.gather(*users, return_exceptions=True)
        finally:
            lag.cancel()

    out.mkdir(parents=True, exist_ok=True)
    report.check_all(results.turns, accounts)
    write_csv(out / "sessions.csv", results.sessions)
    write_csv(out / "questions.csv", results.turns)
    summary = summarise(results, args)
    (out / "summary.txt").write_text(summary, encoding="utf-8")
    report.write_html(out / "report.html", f"Voice load test: {args.env}, {args.users} users, "
                      f"{datetime.now():%d %b %Y %H:%M}", summary, results.sessions, results.turns)
    report.write_junit(out / "junit.xml", results.sessions, results.turns)
    print(summary)
    print(f"Reports                : {out}")
    return 0 if any(not t["error"] for t in results.turns) else 1


def parse_args():
    p = argparse.ArgumentParser(description="Voice bot load test",
                                formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument("--users", type=int, default=1, help="virtual users talking at the same time")
    p.add_argument("--duration", type=int, default=60, help="seconds during which new questions are asked")
    p.add_argument("--ramp-up", type=int, default=10, help="seconds over which users are started")
    p.add_argument("--turns", type=int, default=3, help="questions per session before reconnecting")
    p.add_argument("--think-time", type=float, default=2, help="pause between questions, seconds")
    p.add_argument("--env", choices=ENVIRONMENTS, default="stage")
    p.add_argument("--allow-prod", action="store_true", help="required with --env prod")
    p.add_argument("--phones", help="login numbers, one per user: comma-separated, or a text file with one per line; "
                   "by default VB_LOAD_PHONES")
    p.add_argument("--otp", help="OTP used to log in; by default VB_LOAD_OTP")
    p.add_argument("--questions", default=str(HERE / "questions.txt"), help="file with one question per line, under [language] headings")
    p.add_argument("--languages", default="en", help=f"'all' or a comma-separated list from: {', '.join(VOICES)}")
    p.add_argument("--reply-timeout", type=float, default=45, help="seconds to wait for a reply (the app uses 45)")
    p.add_argument("--trailing-silence", type=float, default=1.0, help="seconds the button stays held after speaking")
    p.add_argument("--output", help="folder for the reports; by default a new one in target/voice-load")
    p.add_argument("--debug", action="store_true", help="print every bot event")
    args = p.parse_args()
    if min(args.users, args.duration, args.turns) < 1 or args.ramp_up < 0:
        p.error("--users, --duration and --turns must be at least 1, --ramp-up at least 0")
    wanted = [x.strip().lower() for x in args.languages.split(",") if x.strip()]
    args.languages = list(VOICES) if wanted == ["all"] else list(dict.fromkeys(wanted))
    unknown = [x for x in args.languages if x not in VOICES]
    if unknown or not args.languages:
        p.error(f"--languages must be 'all' or from: {', '.join(VOICES)}")
    if args.env == "prod" and not args.allow_prod:
        p.error("--env prod is the live bot: agree it with the dev/infra team, then add --allow-prod")
    env_file = read_env_file()
    args.base_url, args.voice_url, args.bank_url = addresses(
        args.env, setting(ENVIRONMENTS[args.env], env_file))
    args.phones = args.phones or setting("VB_LOAD_PHONES", env_file)
    args.otp = args.otp or setting("VB_LOAD_OTP", env_file)
    return args


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(asyncio.run(run(parse_args())))
