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
    max_total_tokens: int = field(default_factory=lambda: int(_env("PLAYTEST_MAX_TOTAL_TOKENS", "30000000")))
    # Stop once the estimated spend (each model at its own price) passes this many dollars; 0 = no cap.
    max_usd: float = field(default_factory=lambda: float(_env("PLAYTEST_MAX_USD", "0") or 0))
    max_agent_steps: int = field(default_factory=lambda: int(_env("PLAYTEST_MAX_AGENT_STEPS", "40")))
    max_floor_calls: int = field(default_factory=lambda: int(_env("PLAYTEST_MAX_FLOOR_CALLS", "400")))
    negotiation_rounds: int = field(default_factory=lambda: int(_env("PLAYTEST_NEGOTIATION_ROUNDS", "4")))
    # Moderator reviews every impulse (more findings, higher cost). Set 0 to review only at Winter.
    review_impulses: bool = field(default_factory=lambda: _env("PLAYTEST_REVIEW_IMPULSES", "1").lower() in ("1", "true", "yes"))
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
