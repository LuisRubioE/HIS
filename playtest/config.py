"""Runtime configuration, read from environment variables (Railway service settings)."""
from __future__ import annotations

import os
import secrets
import time
from dataclasses import dataclass, field

MAJORS = ["seljuk", "byzantium", "hre", "normandy", "papacy"]   # impulse order
POWER_NAMES = {
    "seljuk": "Seljuks", "byzantium": "Byzantium (ERE)", "hre": "Holy Roman Empire",
    "normandy": "Normandy", "papacy": "Papacy", "moderator": "Moderator",
}
DEFAULT_RULES_URL = "https://gmtwebsiteassets.s3.us-west-2.amazonaws.com/nnhis/HIS_RULES_2023-Final.pdf"
PRODUCTION_HOSTS = ("hereistand.app", "www.hereistand.app")


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _plus_address(email: str, tag: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local.split('+')[0]}+{tag}@{domain}"


@dataclass
class Config:
    base_url: str = field(default_factory=lambda: _env("CASTLE_BASE_URL", "https://his-staging.up.railway.app").rstrip("/"))
    admin_email: str = field(default_factory=lambda: _env("PLAYTEST_ADMIN_EMAIL"))
    admin_password: str = field(default_factory=lambda: _env("PLAYTEST_ADMIN_PASSWORD"))
    # Optional. Unset: a random password for this run only; existing bot accounts get it reset by the admin.
    bot_password: str = field(default_factory=lambda: _env("PLAYTEST_BOT_PASSWORD"))
    bot_password_random: bool = False
    bot_email_base: str = field(default_factory=lambda: _env("PLAYTEST_BOT_EMAIL_BASE"))
    player_model: str = field(default_factory=lambda: _env("PLAYTEST_PLAYER_MODEL", "claude-sonnet-5-5"))
    moderator_model: str = field(default_factory=lambda: _env("PLAYTEST_MODERATOR_MODEL", "claude-opus-5-5"))
    rules_url: str = field(default_factory=lambda: _env("HIS_RULES_URL", DEFAULT_RULES_URL))
    # Keep every HIS chapter in the agents' context (default: drop those PIP doesn't use).
    his_full: bool = field(default_factory=lambda: _env("PLAYTEST_HIS_FULL").lower() in ("1", "true", "yes"))
    report_language: str = field(default_factory=lambda: _env("PLAYTEST_REPORT_LANGUAGE", "Spanish (Mexican)"))
    # Also the run's identity: if a PIP game with this name already exists the run is skipped,
    # so a redeploy or a restart never launches a second (paid) playtest by accident.
    game_name: str = field(default_factory=lambda: _env("PLAYTEST_GAME_NAME"))
    # Safety limits so a confused run cannot burn money for ever.
    # Weighted like the bill (see Budget.weighted). Turn 1 takes about 8 million (about $11); a whole game, 6 turns, several times that.
    max_total_tokens: int = field(default_factory=lambda: int(_env("PLAYTEST_MAX_TOTAL_TOKENS", "100000000")))
    max_agent_steps: int = field(default_factory=lambda: int(_env("PLAYTEST_MAX_AGENT_STEPS", "40")))
    # Output budget of each model call. These models always think, and the thinking counts against it:
    # 4000 was too little for the moderator's Winter (it ran out while still planning, and never advanced).
    max_output_tokens: int = field(default_factory=lambda: int(_env("PLAYTEST_MAX_OUTPUT_TOKENS", "16000")))
    # Reasoning effort per seat ('' = the model's default: medium on Opus 5.5, high on Sonnet 5.5).
    moderator_effort: str = field(default_factory=lambda: _env("PLAYTEST_MODERATOR_EFFORT", "medium"))
    player_effort: str = field(default_factory=lambda: _env("PLAYTEST_PLAYER_EFFORT"))
    # Continue the game called PLAYTEST_GAME_NAME if it already exists, from the phase it was in.
    resume: bool = field(default_factory=lambda: _env("PLAYTEST_RESUME").lower() in ("1", "true", "yes"))
    max_floor_calls: int = field(default_factory=lambda: int(_env("PLAYTEST_MAX_FLOOR_CALLS", "2500")))
    negotiation_rounds: int = field(default_factory=lambda: int(_env("PLAYTEST_NEGOTIATION_ROUNDS", "4")))
    # Rounds of open (all-to-all) secret talks in each Diplomacy Phase from Turn 2 on.
    diplomacy_rounds: int = field(default_factory=lambda: int(_env("PLAYTEST_DIPLOMACY_ROUNDS", "2")))
    # Play up to this turn (the game lasts six; 1 = only the scripted Turn 1, as the first playtests did).
    last_turn: int = field(default_factory=lambda: max(1, min(6, int(_env("PLAYTEST_LAST_TURN", "6")))))
    # Moderator reviews the action phase in batches of this many impulses (5 = once per round of the
    # five powers; 1 = after every impulse, more findings at a higher cost; 0 = only at Winter).
    review_every: int = field(default_factory=lambda: int(_env("PLAYTEST_REVIEW_EVERY", "5") or 0))
    output_dir: str =field(default_factory=lambda: _env("PLAYTEST_OUTPUT_DIR", "playtest_output"))
    enabled: bool = field(default_factory=lambda: _env("PLAYTEST_ENABLED").lower() in ("1", "true", "yes"))
    allow_production: bool = field(default_factory=lambda: _env("PLAYTEST_ALLOW_PRODUCTION").lower() in ("1", "true", "yes"))
    # Keep the container alive after finishing (only needed if the service restarts on exit).
    idle_after_run: bool = field(default_factory=lambda: _env("PLAYTEST_IDLE_AFTER_RUN").lower() in ("1", "true", "yes"))
    # Testing only: replaces the LLM with a scripted stub (no API calls).
    fake_llm: bool = field(default_factory=lambda: _env("PLAYTEST_FAKE_LLM").lower() in ("1", "true", "yes"))

    def __post_init__(self) -> None:
        if not self.bot_password:
            self.bot_password = secrets.token_urlsafe(24)
            self.bot_password_random = True

    def bot_email(self, seat: str) -> str:
        base = self.bot_email_base or self.admin_email
        return _plus_address(base, f"pipbot-{seat}")

    def validate(self) -> list[str]:
        problems = []
        if not self.enabled:
            problems.append("PLAYTEST_ENABLED is not set to 1 (safety switch).")
        host = self.base_url.split("://", 1)[-1].split("/", 1)[0].lower()
        if host in PRODUCTION_HOSTS and not self.allow_production:
            problems.append(f"Refusing to run against production ({host}). Point CASTLE_BASE_URL at staging.")
        for name, val in [("PLAYTEST_ADMIN_EMAIL", self.admin_email), ("PLAYTEST_ADMIN_PASSWORD", self.admin_password),
                          ("PLAYTEST_GAME_NAME", self.game_name)]:
            if not val:
                problems.append(f"{name} is missing.")
        if self.bot_password and len(self.bot_password) < 6:
            problems.append("PLAYTEST_BOT_PASSWORD must be at least 6 characters.")
        if not self.fake_llm and not os.getenv("ANTHROPIC_API_KEY"):
            problems.append("ANTHROPIC_API_KEY is missing.")
        return problems
