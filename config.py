DEFAULT_AGREEMENT_TARGET = 85

ABSOLUTE_MAX_TIME = 120

TARGET_POLICIES = {
    80: {
        "max_remote_calls": 24,
        "opening_reserve_attempts": 10,
        "opening_recovery_seconds": 12,
        "name": "Fast",
        "time_budget": 45,
        "max_debate_rounds": 1,
        "synthesis_reserve": 14,
    },

    85: {
        "max_remote_calls": 30,
        "opening_reserve_attempts": 12,
        "opening_recovery_seconds": 16,
        "name": "Balanced",
        "time_budget": 75,
        "max_debate_rounds": 1,
        "synthesis_reserve": 18,
    },

    90: {
        "max_remote_calls": 36,
        "opening_reserve_attempts": 15,
        "opening_recovery_seconds": 20,
        "name": "Thorough",
        "time_budget": 90,
        "max_debate_rounds": 2,
        "synthesis_reserve": 20,
    },

    95: {
        "max_remote_calls": 40,
        "opening_reserve_attempts": 15,
        "opening_recovery_seconds": 30,
        "name": "Maximum Consensus",
        "time_budget": 110,
        "max_debate_rounds": 3,
        "synthesis_reserve": 22,
    },
}


MODEL_CATALOG_CACHE_SECONDS = 900

MODEL_COOLDOWN_RATE_LIMIT = 120
MODEL_COOLDOWN_TIMEOUT = 90
MODEL_COOLDOWN_EMPTY = 180
MODEL_COOLDOWN_DEAD = 1800

HISTORY_MAX_MESSAGES = 12
HISTORY_MAX_CHARS_PER_MESSAGE = 7000


WEB_SEARCH_ENGINE = "exa"
WEB_SEARCH_MAX_RESULTS = 6
WEB_SEARCH_MAX_TOOL_CALLS = 1


RESTRICTED_MODEL_IDS = {
    "thinkingmachines/inkling:free",
    "thinkingmachines/inkling-small:free",
}


# openrouter/free is NOT kept in normal model priorities.
# It will only be used as a final emergency fallback.
ROLE_PREFERENCES = {

    "direct": [
        "deepseek/deepseek-v4-flash-0731:free",
        "google/gemma-4-26b-a4b-it:free",
        "qwen/qwen3.8-27b:free",
        "z-ai/glm-5.2:free",
        "nvidia/nemotron-3-super-120b-a12b:free",
    ],

    "council": [
        "deepseek/deepseek-v4-flash-0731:free",
        "nvidia/nemotron-3-super-120b-a12b:free",
        "google/gemma-4-26b-a4b-it:free",
        "qwen/qwen3.8-27b:free",
        "z-ai/glm-5.2:free",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
        "nex-agi/nex-n2.5-mini:free",
    ],

    # Analyzer intentionally starts with models
    # other than DeepSeek.
    "analyzer": [
        "qwen/qwen3.8-27b:free",
        "z-ai/glm-5.2:free",
        "nvidia/nemotron-3-super-120b-a12b:free",
        "google/gemma-4-26b-a4b-it:free",
        "deepseek/deepseek-v4-flash-0731:free",
    ],

    # Final synthesis also has a different first choice.
    "synthesis": [
        "google/gemma-4-26b-a4b-it:free",
        "qwen/qwen3.8-27b:free",
        "z-ai/glm-5.2:free",
        "nvidia/nemotron-3-super-120b-a12b:free",
        "deepseek/deepseek-v4-flash-0731:free",
    ],
}
