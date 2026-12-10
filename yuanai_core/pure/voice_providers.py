# -*- coding: utf-8 -*-
"""语音双源音色注册表（T60，2026-12-10 用户立项「在 DeepSeek 语音的基础上
把豆包语音再加上，这样选择会多一点」）

- DeepSeek TTS：2 音色（stella 女 / tide 男，2026-11-14 换源实测）
- 豆包（火山）TTS：12 音色（2026-09-11 e4a1b69 本地直连全量实测有效，
  seed-tts-2.0 配 *_uranus_bigtts 系列）

speaker 约定：带 provider 前缀（`volcano:zh_...` / `deepseek:tide`）精确分流；
裸名自动识别（stella/tide→deepseek、zh_*→volcano）兼容存量 models.json
配置与 .env 旧值；未知裸名回退默认音色（deepseek 回 tide）。
单一事实源：前端音色卡选项经 GET /auth/agent-voices 的 options 下发，不复制。
"""

# provider → 可选音色值（前端按此分组渲染）
VOICE_PROVIDERS = {
    "deepseek": ["stella", "tide"],
    "volcano": [
        "zh_male_shaonianzixin_uranus_bigtts",
        "zh_male_naiqimengwa_uranus_bigtts",
        "zh_male_tiancaitongsheng_uranus_bigtts",
        "zh_male_kailangdidi_uranus_bigtts",
        "zh_male_linjiananhai_uranus_bigtts",
        "zh_male_kailangxuezhang_uranus_bigtts",
        "zh_male_huolixiaoge_uranus_bigtts",
        "zh_male_wenrouxiaoge_uranus_bigtts",
        "zh_male_qingshuangnanda_uranus_bigtts",
        "zh_male_yangguangqingnian_uranus_bigtts",
        "zh_female_xiaohe_uranus_bigtts",
        "zh_female_qingxinnvsheng_uranus_bigtts",
    ],
}

# 音色中文名（历史实测口径，e4a1b69 VOICE_OPTIONS）
_VOICE_LABELS = {
    "stella": "stella（女声）",
    "tide": "tide（男声）",
    "zh_male_shaonianzixin_uranus_bigtts": "少年梓辛（小男孩）",
    "zh_male_naiqimengwa_uranus_bigtts": "奶气萌娃（小男孩）",
    "zh_male_tiancaitongsheng_uranus_bigtts": "天才童声（小男孩）",
    "zh_male_kailangdidi_uranus_bigtts": "开朗弟弟（少年）",
    "zh_male_linjiananhai_uranus_bigtts": "邻家男孩（少年）",
    "zh_male_kailangxuezhang_uranus_bigtts": "开朗学长（男）",
    "zh_male_huolixiaoge_uranus_bigtts": "活力小哥（男）",
    "zh_male_wenrouxiaoge_uranus_bigtts": "温柔小哥（男）",
    "zh_male_qingshuangnanda_uranus_bigtts": "清爽男大（男）",
    "zh_male_yangguangqingnian_uranus_bigtts": "阳光青年（男）",
    "zh_female_xiaohe_uranus_bigtts": "小鹤（女声）",
    "zh_female_qingxinnvsheng_uranus_bigtts": "清新女生（女声）",
}

DEEPSEEK_VOICES = VOICE_PROVIDERS["deepseek"]
VOLCANO_VOICES = VOICE_PROVIDERS["volcano"]

# 各 provider 默认音色（未知裸名回退用）
DEFAULT_VOICES = {
    "deepseek": "tide",
    "volcano": "zh_male_shaonianzixin_uranus_bigtts",
}


def voice_label(value: str) -> str:
    """音色值 → 中文名（未知给原值）"""
    return _VOICE_LABELS.get(value, value)


def voice_options() -> list:
    """前端音色卡选项（分组渲染：provider 组 + 中文名）"""
    return [
        {"provider": p, "value": v, "label": voice_label(v)}
        for p, vs in VOICE_PROVIDERS.items() for v in vs
    ]


def parse_speaker(speaker: str, default_provider: str = "deepseek") -> tuple:
    """speaker → (provider, voice_id)。

    - `volcano:xxx` / `deepseek:xxx`：精确分流（值不在注册表则按裸名再识别）
    - 裸名 stella/tide → deepseek；裸名 zh_*（注册表内）→ volcano（存量配置自愈）
    - 未知裸名 → (default_provider, 该 provider 默认音色)（DeepSeek 只认两档，
      不能透传任意 id；volcano 老配置未经注册表的名字也收敛到默认，管理端可重选）
    """
    s = (speaker or "").strip()
    if not s:
        return default_provider, DEFAULT_VOICES.get(default_provider, "tide")
    if ":" in s:
        prov, _, v = s.partition(":")
        if prov in VOICE_PROVIDERS and v in VOICE_PROVIDERS[prov]:
            return prov, v
        s = v  # 前缀不合法 → 按裸名继续识别
    if s in DEEPSEEK_VOICES:
        return "deepseek", s
    if s in VOLCANO_VOICES:
        return "volcano", s
    return default_provider, DEFAULT_VOICES.get(default_provider, "tide")


def is_valid_speaker(speaker: str) -> bool:
    """严格校验（管理端写配置用）：必须精确落在注册表内"""
    s = (speaker or "").strip()
    if ":" in s:
        prov, _, v = s.partition(":")
        return prov in VOICE_PROVIDERS and v in VOICE_PROVIDERS[prov]
    return s in DEEPSEEK_VOICES or s in VOLCANO_VOICES
