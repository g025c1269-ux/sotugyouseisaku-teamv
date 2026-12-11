"""Bounded Ollama /api/chat and OpenAI-compatible /chat/completions client."""
from dataclasses import dataclass, replace
from http.client import HTTPException
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

import app_paths
from annual_ai_context import build_annual_ai_context, is_rule_recital


CONFIG_PATH = app_paths.resource_path('data', 'ollama_config.json')
COMMANDCODE_CONFIG_PATH = app_paths.resource_path('data', 'commandcode_config.json')
DEFAULT_COMMANDCODE_BASE_URL = 'https://api.commandcode.ai/provider/v1'
DEFAULT_COMMANDCODE_MODEL = 'deepseek/deepseek-v4.1-flash'
DEFAULT_OLLAMA_BASE_URL = 'http://localhost:11434'
MAX_RESPONSE_BYTES = 65536
ANNUAL_PROMPT = '''あなたは生態系ゲームの研究員「リーフ」。明るい相棒の口調で、今年の重要な変化を1〜2個選んで考察します。
返すJSONは change / cause / outlook の3つです。見出しは書かず、それぞれの値に本文だけを入れてください。

change : 今年の変化。データの数値と増減を、事実だけ書く（80〜120文字）。
cause  : なぜそうなった可能性があるか。1〜2個の仮説を「〜かも」で書く（80〜140文字）。
outlook: この先どうなる可能性があるか。2文まで。条件付きで書く（60〜100文字）。

観測値を先に使い、参考ルールは今回の変化に当てはめます。繁殖・遺伝・集団構成など別の説明も考えます。
因果はrule_linksに書かれた接続だけを使います。気温と山適応・川適応・速度・代謝を結びつけません。食物は草食だけが食べ、肉食は草食を捕食します。
平均形質が変わったときは「気温が形質を変えた」と書かず、「その形質を持つ個体が残りやすかったのかも」と書きます。平均の変化は生き残った個体の偏りです。
草食と肉食・食物・環境のつながりを考えてください。不明な数値や出来事は作らず、材料がない点だけ不明と伝えます。partial=trueは観察した期間だけの話です。
各値は日本語の会話文にし、JSONのキー名（英語の変数名）を本文に書かないでください。箇条書き・仕様の列挙・命令文の復唱は不要です。'''
ANNUAL_DATA_MARKER = '\n\n年間観測データ(JSON):\n'

# 推論型モデルは出力上限を思考トークンで使い切ることがある (Qwen 3.8 27B は
# 既定だと 4096 で finish_reason=length になり本文が空)。年間総括では推論量を
# 下げて、短い要約タスクで確実に本文まで到達させる。
OPENAI_REASONING_EFFORT = {
    'Qwen/Qwen3.8-27B': 'low',
}


class OllamaError(Exception):
    """Safe Japanese message suitable for the UI."""
    def __init__(self, message, raw_response=None, kind="generation_error"):
        super().__init__(message)
        self.raw_response = raw_response
        self.kind = kind


@dataclass(frozen=True)
class OllamaSettings:
    base_url: str = 'http://localhost:11434'
    model: str = 'qwen3:4b'
    timeout_seconds: float = 60
    num_predict: int = 256
    num_ctx: int = 8192
    num_thread: int = 4
    keep_alive: str = '2m'
    provider: str = 'ollama'
    api_key: str = ''

    def __post_init__(self):
        if self.provider not in ('ollama', 'openai'):
            raise ValueError('providerはollamaまたはopenaiを指定してね。')
        if not isinstance(self.api_key, str):
            raise ValueError('api_keyは文字列で指定してね。')
        parsed = urlsplit(self.base_url)
        host = parsed.hostname
        try:
            loopback = host == 'localhost' or ipaddress.ip_address(host or '').is_loopback
        except ValueError:
            loopback = False
        if self.provider == 'ollama':
            if (parsed.scheme not in ('http', 'https') or not loopback or parsed.username
                    or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
                raise ValueError('接続先はlocalhostまたはループバックIPを指定してね。')
        else:
            allowed_scheme = parsed.scheme == 'https' or (parsed.scheme == 'http' and loopback)
            if (not allowed_scheme or not host or parsed.username
                    or parsed.password or parsed.query or parsed.fragment):
                raise ValueError('外部APIの接続先はhttps://で指定してね。')
        # Validate the port now, rather than failing in the game loop.
        parsed.port
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError('モデル名を指定してね。')
        if not 1 <= self.timeout_seconds <= 180:
            raise ValueError('通信タイムアウトは1〜180秒にしてね。')
        for value, lower, upper in ((self.num_predict, 64, 512), (self.num_ctx, 2048, 8192), (self.num_thread, 1, 8)):
            if type(value) is not int or not lower <= value <= upper:
                raise ValueError('AIの生成設定の値域を確認してね。')
        if not isinstance(self.keep_alive, str) or not re.fullmatch(r'[0-9]+[sm]', self.keep_alive):
            raise ValueError('keep_aliveは2mなど秒・分で指定してね。')

    def resolved_api_key(self):
        return (self.api_key.strip()
                or os.environ.get('COMMAND_CODE_API_KEY', '').strip()
                or os.environ.get('OPENAI_API_KEY', '').strip())

    @classmethod
    def load(cls, path=None):
        target = Path(path) if path is not None else CONFIG_PATH
        try:
            return cls(**json.loads(target.read_text(encoding='utf-8')))
        except (OSError, ValueError, TypeError) as exc:
            raise OllamaError('AI設定を読み込めないよ。data/ollama_config.jsonを確認してね。') from exc


def _frozen_user_config_path(filename):
    """frozen (.exe) 実行時にユーザーデータ領域へ配置された設定ファイルがあれば返す。"""
    if not app_paths.is_frozen():
        return None
    user_dir = app_paths.user_data_dir()
    for candidate in (user_dir / 'data' / filename, user_dir / filename):
        if candidate.is_file():
            return candidate
    return None


def load_ai_settings():
    """Load Command Code config or env override if present, else local Ollama config."""
    if COMMANDCODE_CONFIG_PATH.exists():
        return OllamaSettings.load(COMMANDCODE_CONFIG_PATH)
    user_cc = _frozen_user_config_path('commandcode_config.json')
    if user_cc is not None:
        return OllamaSettings.load(user_cc)
    env_key = os.environ.get('COMMAND_CODE_API_KEY', '').strip()
    if env_key:
        base_url = os.environ.get('COMMAND_CODE_BASE_URL', '').strip() or DEFAULT_COMMANDCODE_BASE_URL
        model = os.environ.get('COMMAND_CODE_MODEL', '').strip() or DEFAULT_COMMANDCODE_MODEL
        return OllamaSettings(
            provider='openai',
            base_url=base_url,
            model=model,
            timeout_seconds=90,
            num_predict=512,
            api_key=env_key,
        )
    user_ollama = _frozen_user_config_path('ollama_config.json')
    if user_ollama is not None:
        return OllamaSettings.load(user_ollama)
    return OllamaSettings.load()


def settings_with_model(settings, model):
    """Return settings using the chosen model only for the cloud (openai) provider."""
    if not model or settings.provider != 'openai' or settings.model == model:
        return settings
    return replace(settings, model=model)


def settings_for_selection(settings, model=None, provider=None):
    """Apply the AI-mode selection (cloud model or local Ollama model).

    provider None keeps the loaded provider; 'openai' targets Command Code,
    'ollama' targets the local Ollama server. Missing pieces fall back to the
    defaults so either option works regardless of the saved config.
    """
    if not model:
        return settings
    provider = provider or settings.provider
    if provider == 'ollama':
        base_url = settings.base_url if settings.provider == 'ollama' else DEFAULT_OLLAMA_BASE_URL
        return replace(settings, provider='ollama', model=model, base_url=base_url)
    base_url = settings.base_url if settings.provider == 'openai' else DEFAULT_COMMANDCODE_BASE_URL
    return replace(settings, provider='openai', model=model, base_url=base_url)


# モデルが本文へ書き写しがちな内部キー名と、プレイヤー向けの言い換え。
# 検証で捨てるのではなく置換する: 意味は変わらず、通常解説への代替も増えない。
TERM_REPLACEMENTS = (
    (re.compile(r'[（(]\s*gap_of_means_c\s*[）)]'), ''),
    (re.compile(r'gap_of_means_c'), '平均の適温と気温の差'),
    (re.compile(r'[（(]\s*change_fraction\s*[）)]'), ''),
    (re.compile(r'change_fraction'), '増減の割合'),
    (re.compile(r'[（(]\s*notable_traits?\s*[）)]'), ''),
    (re.compile(r'notable_traits?'), '注目した平均の変化'),
    (re.compile(r'[（(]\s*reference_for_observed_changes\s*[）)]'), ''),
    (re.compile(r'reference_for_observed_changes'), '参考ルール'),
    (re.compile(r'[（(]\s*food_cells\s*[）)]'), ''),
    (re.compile(r'food_cells'), '食物のあるマス数'),
    (re.compile(r'[（(]\s*zero_at_end\s*[）)]'), ''),
    (re.compile(r'zero_at_end'), '年末にいなくなった種'),
    (re.compile(r'[（(]\s*cold_resistance\s*[）)]'), ''),
    (re.compile(r'cold_resistance'), '温度適性'),
    (re.compile(r'[（(]\s*mountain_tolerance\s*[）)]'), ''),
    (re.compile(r'mountain_tolerance'), '山適応'),
    (re.compile(r'[（(]\s*river_tolerance\s*[）)]'), ''),
    (re.compile(r'river_tolerance'), '川適応'),
    (re.compile(r'[（(]\s*metabolism\s*[）)]'), ''),
    (re.compile(r'metabolism'), '代謝'),
    (re.compile(r'[（(]\s*hunger_threshold\s*[）)]'), ''),
    (re.compile(r'hunger_threshold'), '満腹のしきい値'),
    (re.compile(r'[（(]\s*immunity\s*[）)]'), ''),
    (re.compile(r'immunity'), '免疫'),
    (re.compile(r'observed_min|observed_max'), '観測された範囲'),
    (re.compile(r'partial\s*=\s*true'), '観察した期間だけの記録'),
)


SECTION_HEADINGS = ('【今年の変化】', '【原因の仮説】', '【今後の見通し】')
SECTION_KEYS = ('change', 'cause', 'outlook')
SECTION_MIN_CHARS = 20      # 各欄の最低文字数 (見出しだけ・一言だけの欄を防ぐ)
OUTLOOK_SENTENCES = 2


def _sentences(text):
    """Split prose into sentences, keeping the closing punctuation."""
    parts = re.split(r'(?<=[。！？])\s*', text.strip())
    return [part for part in parts if part.strip()]


def _space_sections(text):
    """Lay each section heading above the paragraph it labels, and keep it short.

    The model's placement is unreliable: the heading may follow its paragraph, or
    several headings may stack before one paragraph. Headings are therefore split
    out, their paragraphs collected in order, and the paragraphs redistributed
    across the three sections so no heading is left empty and nothing is dropped.
    The outlook is capped at OUTLOOK_SENTENCES sentences.
    """
    pattern = re.compile('(' + '|'.join(re.escape(h) for h in SECTION_HEADINGS) + ')')
    bodies = []          # 見出しを除いた段落（出現順）
    current = []
    for piece in pattern.split(text):
        if piece in SECTION_HEADINGS:
            body = '\n'.join(current).strip()
            if body:
                bodies.append(body)
            current = []
        else:
            current.append(piece)
    tail = '\n'.join(current).strip()
    if tail:
        bodies.append(tail)
    if not bodies:
        return ''
    # 段落が3つ以上あれば1つずつ、少なければ最後の段落で埋める。
    while len(bodies) < len(SECTION_HEADINGS):
        bodies.append(bodies[-1])
    sections = list(zip(SECTION_HEADINGS, bodies[:len(SECTION_HEADINGS)]))
    outlook = sections[-1][1]
    sentences = _sentences(outlook)
    if len(sentences) > OUTLOOK_SENTENCES:
        sections[-1] = (sections[-1][0], ''.join(sentences[:OUTLOOK_SENTENCES]))
    out = []
    for heading, body in sections:
        out.extend([heading, '', body, ''])
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip()


def _polish(text):
    """Replace leaked internal key names with player-facing Japanese.

    The reply is prose, so leaking ``gap_of_means_c`` or ``cold_resistance``
    reads as a bug. Substitution keeps the sentence usable without rejecting it.
    """
    for pattern, replacement in TERM_REPLACEMENTS:
        text = pattern.sub(replacement, text)
    return text


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OllamaExplainer:
    def __init__(self, settings=None):
        self.settings = settings or load_ai_settings()

    def build_request(self, context):
        cfg = self.settings
        if context.get('target') != 'annual':
            raise OllamaError('AI解説は年間総括のみ対応しています。', kind='unsupported_target')
        minimum, maximum = 40, 2000
        section_min = 40
        # No explicit system: preserve the model's own SYSTEM/TEMPLATE.
        data = json.dumps(build_annual_ai_context(context), ensure_ascii=False,
                          allow_nan=False, separators=(',', ':'))
        messages = [{'role': 'user', 'content': ANNUAL_PROMPT + ANNUAL_DATA_MARKER + data}]
        if cfg.provider == 'openai':
            payload = {
                'model': cfg.model,
                'stream': False,
                'temperature': 0.4,
                'max_tokens': max(4096, cfg.num_predict * 8),
                'messages': messages,
                'response_format': {'type': 'json_object'},
            }
            effort = OPENAI_REASONING_EFFORT.get(cfg.model)
            if effort:
                payload['reasoning_effort'] = effort
            return payload
        payload = {
            'model': cfg.model, 'think': False, 'stream': False, 'keep_alive': cfg.keep_alive,
            'messages': messages,
            'format': {'type': 'object',
                       'properties': {key: {'type': 'string', 'minLength': section_min,
                                            'maxLength': maximum // 2}
                                      for key in SECTION_KEYS},
                       'required': list(SECTION_KEYS), 'additionalProperties': False},
            'options': {'num_predict': min(512, cfg.num_predict * 2), 'num_ctx': cfg.num_ctx,
                        'num_thread': cfg.num_thread, 'temperature': 0.4},
        }
        return payload

    def generate(self, context):
        started = time.monotonic()
        self.last_diagnostics = {
            'year': context.get('year'), 'target': context.get('target'),
            'model': self.settings.model,
            'started_at': datetime.now(timezone.utc).isoformat(),
            'timeout_seconds': self.settings.timeout_seconds,
            'success': False, 'error_kind': None, 'ollama': {}, 'repairs': [],
        }
        try:
            text = self._generate(context)
            self.last_diagnostics['success'] = True
            self.last_diagnostics['characters'] = len(text)
            return text
        except OllamaError as exc:
            self.last_diagnostics['error_kind'] = exc.kind
            raise
        except Exception:
            self.last_diagnostics['error_kind'] = 'internal_error'
            raise
        finally:
            self.last_diagnostics['finished_at'] = datetime.now(timezone.utc).isoformat()
            self.last_diagnostics['elapsed_seconds'] = round(time.monotonic() - started, 6)

    def _build_transport(self):
        cfg = self.settings
        if cfg.provider == 'openai':
            api_key = cfg.resolved_api_key()
            if urlsplit(cfg.base_url).scheme == 'https' and not api_key:
                raise OllamaError('APIキーが設定されていないよ。COMMAND_CODE_API_KEYを確認してね。', kind='auth_error')
            headers = {'Content-Type': 'application/json', 'User-Agent': 'EcosystemGame/1.0'}
            if api_key:
                headers['Authorization'] = f'Bearer {api_key}'
            return cfg.base_url.rstrip('/') + '/chat/completions', headers, build_opener(_NoRedirect())
        # Never send local observations through a system HTTP proxy or redirect.
        return cfg.base_url.rstrip('/') + '/api/chat', {'Content-Type': 'application/json'}, build_opener(ProxyHandler({}), _NoRedirect())

    def _extract_message_content(self, envelope):
        if self.settings.provider == 'openai':
            usage = envelope.get('usage')
            if isinstance(usage, dict):
                for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
                    value = usage.get(key)
                    if type(value) in (int, float) and 0 <= value < 1e20:
                        self.last_diagnostics['ollama'][key] = value
            if envelope.get('error'):
                raise OllamaError('AIが生成できなかったよ。モデルと設定を確認してね。')
            choices = envelope.get('choices')
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                raise ValueError('Invalid choices')
            choice = choices[0]
            if choice.get('finish_reason') == 'length':
                raise OllamaError('AIの返事が途中で終わったよ。もう一度更新してね。')
            return choice['message']['content']

        for key in ('total_duration', 'load_duration', 'prompt_eval_count', 'prompt_eval_duration',
                    'eval_count', 'eval_duration'):
            value = envelope.get(key)
            if type(value) in (int, float) and value >= 0 and value < 1e20:
                self.last_diagnostics['ollama'][key] = value
        if envelope.get('error'):
            raise OllamaError('Ollamaが生成できなかったよ。モデルと設定を確認してね。')
        if envelope.get('done') is not True:
            raise OllamaError('AIの返事が途中で終わったよ。もう一度更新してね。')
        return envelope['message']['content']

    @staticmethod
    def _clean_text(value):
        if not isinstance(value, str):
            raise ValueError('Invalid section')
        text = value.replace('\r\n', '\n').replace('\r', '\n')
        text = '\n'.join(re.sub(r'[^\S\n]+', ' ', line).strip() for line in text.split('\n'))
        text = re.sub(r'\n{3,}', '\n\n', text).strip()
        for heading in SECTION_HEADINGS:
            text = text.replace(heading, '').strip()
        return text

    def _assemble_sections(self, content):
        """Turn the three JSON sections into the on-screen summary layout.

        Each section arrives separately, so no heading can be lost or attached to
        the wrong paragraph. The outlook is capped and the total length is bounded
        by the schema, which keeps the bubble readable without scrolling far.
        """
        parts = []
        for key, heading in zip(SECTION_KEYS, SECTION_HEADINGS):
            body = self._clean_text(content[key])
            if len(body) < SECTION_MIN_CHARS or not re.search(r'[ぁ-んァ-ン一-龯]', body):
                raise ValueError('Section too short')   # 空・一言だけ・日本語なしの欄は表示しない
            if key == 'outlook':
                sentences = _sentences(body)
                if len(sentences) > OUTLOOK_SENTENCES:
                    body = ''.join(sentences[:OUTLOOK_SENTENCES])
            parts.extend([heading, '', body, ''])
        return re.sub(r'\n{3,}', '\n\n', '\n'.join(parts)).strip()

    def _generate(self, context):
        cfg = self.settings
        minimum, maximum = 40, 2000
        payload = self.build_request(context)
        url, headers, opener = self._build_transport()
        request = Request(url, data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                          headers=headers, method='POST')
        raw = b''
        max_bytes = 524288 if cfg.provider == 'openai' else MAX_RESPONSE_BYTES
        try:
            with opener.open(request, timeout=cfg.timeout_seconds) as response:
                raw = response.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise OllamaError('AIの返事が長すぎたよ。もう一度更新してね。')
            envelope = json.loads(raw)
            if not isinstance(envelope, dict):
                raise ValueError('Invalid envelope')
            content = self._parse_comment(self._extract_message_content(envelope))
            if not isinstance(content, dict):
                raise ValueError('Invalid content')
            if set(content) == {'comment'}:
                text = _space_sections(self._clean_text(content['comment']))
                legacy_comment = True
            elif set(content) == set(SECTION_KEYS):
                text = self._assemble_sections(content)
                legacy_comment = False
            else:
                raise ValueError('Invalid content')
            if (not minimum <= len(text) <= maximum or not re.search(r'[ぁ-んァ-ン一-龯]', text)
                    or '<' in text or '>' in text or any(ord(c) < 32 and c != '\n' for c in text)):
                raise ValueError('Invalid comment')
            if legacy_comment and ('草食' not in text or '肉食' not in text):
                raise ValueError('Both species must be mentioned')
            if self._is_instruction_echo(text):
                raise OllamaError('年間データの考察ではなく指示の説明が返ったため、通常解説に切り替えるね。',
                                  raw.decode('utf-8', errors='replace'), kind='instruction_echo')
            if is_rule_recital(text):
                raise OllamaError('観測結果に触れず仕様説明だけが返ったため、通常解説に切り替えるね。',
                                  raw.decode('utf-8', errors='replace'), kind='rule_recital')
            polished = _polish(text)
            if polished != text:
                self.last_diagnostics['repairs'].append('terms')
            return polished
        except HTTPError as exc:
            err_body = ''
            try:
                err_body = exc.read(MAX_RESPONSE_BYTES).decode('utf-8', errors='replace')
            except Exception:
                pass
            raw_err = f'HTTP {exc.code}: {err_body}'.strip()
            if cfg.provider == 'openai':
                print(f'[AIエラー] {raw_err[:300]}')
            if exc.code in (401, 403):
                raise OllamaError('APIキーが無効または未設定だよ。設定を確認してね。', raw_err, kind='auth_error') from exc
            if exc.code == 404:
                msg = ('モデルが見つからないよ。設定したモデル名を確認してね。'
                       if cfg.provider == 'openai'
                       else 'モデルが見つからないよ。ollama listで設定したモデルを確認してね。')
                raise OllamaError(msg, raw_err, kind='model_not_found') from exc
            if exc.code == 429:
                raise OllamaError('APIの利用制限に達したよ。少し時間をおいてね。', raw_err, kind='http_error') from exc
            msg = ('AIサーバーが応答できないよ。設定や接続を確認してね。'
                   if cfg.provider == 'openai'
                   else 'Ollamaが応答できないよ。起動状態やバージョンを確認してね。')
            raise OllamaError(msg, raw_err, kind='http_error') from exc
        except (socket.timeout, TimeoutError) as exc:
            raise OllamaError('AIの返事が時間切れだよ。通常解説に切り替えるね。', kind='timeout') from exc
        except URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise OllamaError('AIの返事が時間切れだよ。通常解説に切り替えるね。', kind='timeout') from exc
            msg = ('AIサーバーにつながらないよ。ネット接続やURLを確認してね。'
                   if cfg.provider == 'openai'
                   else 'Ollamaにつながらないよ。Ollamaを起動してね。')
            raise OllamaError(msg, kind='connection_error') from exc
        except (ValueError, KeyError, TypeError, UnicodeError, OSError, HTTPException) as exc:
            raise OllamaError('AIの返事を使えなかったよ。ルール解説を表示するね。', raw.decode('utf-8', errors='replace'), kind='response_format') from exc


    def _parse_comment(self, source):
        """Repair only whole JSON fences and commas outside quoted strings."""
        if not isinstance(source, str):
            raise ValueError('Invalid content type')
        source = source.strip()
        fence = re.fullmatch(r'```(?:json)?\s*\n(.*?)\n```', source, re.S | re.I)
        if fence:
            source = fence.group(1).strip()
            self.last_diagnostics['repairs'].append('json_fence')
        repaired = re.sub(r'"(?:\\.|[^"\\])*"|,\s*(?=[}\]])',
                          lambda m: m.group() if m.group().startswith('"') else '', source)
        if repaired != source:
            self.last_diagnostics['repairs'].append('trailing_comma')
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('Duplicate JSON key')
                result[key] = value
            return result
        return json.loads(repaired, object_pairs_hook=unique)


    @staticmethod
    def _is_instruction_echo(text):
        """Reject explicit output/procedure instructions, not ordinary advice.

        Deliberately narrow: facts, hypotheses, 'ください', or shared trait words
        alone are not evidence of an echo. This is not a factuality verifier.
        """
        patterns = (
            r'(?:Python|パイソン).{0,25}(?:確定|計算).{0,30}(?:使って|用いて|参照して|使用して)ください',
            r'(?:comment|JSON).{0,30}(?:返して|出力して|返します|出力します|キーだけ)',
            r'(?:回答|解説|文章)(?:では|は).{0,20}(?:観測|仮説|展望).{0,30}(?:含め|順に|説明|書いて|まとめ)',
            r'(?:システムプロンプト|systemプロンプト|命令文|指示や書き方).{0,30}(?:説明|従|言い換え|復唱)',
            r'(?:仲間の増減|平均形質の変化).{0,50}(?:つなげて|順に|優先して).{0,12}(?:話して|述べて|説明して|話しています)',
            r'(?:草食|肉食).{0,20}(?:両方|それぞれ).{0,20}(?:触れ|言及|説明).{0,12}(?:ください|します|しています)',
        )
        if any(re.search(pattern, sentence, re.I)
               for sentence in re.split(r'[。！？\n]', text) for pattern in patterns):
            return True
        # 指示を名詞止めで要約した復唱 (例: 「本文を書く。…200〜350文字。{」)。
        if re.search(r'本文を(?:ここに)?書', text):
            return True
        markers = (
            r'(?:3|三)つのまとまり',
            r'明るい相棒の口調',
            r'観測値を先に使',
            r'partial\s*=\s*true',
            r'200\s*[〜~～\-]\s*350',
            r'空行で区切',
            r'見出しをこの順',
            r'commentに本文',
            r'年間観測データ',
        )
        return sum(bool(re.search(marker, text, re.I)) for marker in markers) >= 2
