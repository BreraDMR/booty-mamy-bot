"""Settings come from environment variables (or a .env file next to the app)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Telegram
    bot_token: SecretStr
    channel_id: int  # private channel with the videos, e.g. -1001234567890
    admin_ids: Annotated[list[int], NoDecode] = []  # comma separated: 111,222
    log_chat_id: int | None = None  # where error reports go; empty = only stdout

    # Contacts shown in texts and buttons (usernames without @). Real values live only in the server's .env
    support_username: str
    instagram_username: str
    privacy_policy_url: str | None = None
    # Privacy policy controller (GDPR "správce"), filled into the /privacy page. Only in the server's .env, never in git
    privacy_controller_name: str = ""
    privacy_controller_id: str = ""  # IČO
    privacy_controller_address: str = ""
    privacy_controller_email: str = ""

    # Access rules
    paid_days: int = 30
    gift_days: int = 7
    remind_days_before: int = 3
    referral_discount_percent: int = 10
    referral_bonus_days: int = 7
    # Renewal: anyone who has paid before buys 30 days for 550 Kc, no gift days and no referral discount
    renewal_days: int = 30
    renewal_price_czk: int = 550
    renewal_stars_price: int = 0  # Stars price of the renewal, must be set when payment_provider=stars

    # Payments: "stars" (Telegram Stars, XTR), "stripe" (card, CZK) or "test" (fake payments for a test stand, CZK)
    payment_provider: Literal["stars", "stripe", "test"] = "stripe"
    price_czk: int = 990  # whole crowns
    stars_price: int = 0  # price in Stars, must be set when payment_provider=stars
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    webhook_host: str = "0.0.0.0"
    webhook_port: int = 8080
    webhook_path: str = "/stripe/webhook"

    # Runtime
    timezone: str = "Europe/Prague"
    database_path: str = "data/bot.sqlite3"
    backup_dir: str = "data/backups"
    backup_keep: int = 14
    scheduler_interval_seconds: int = 300

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _split_ids(cls, value):
        if value is None or value == "":
            return []
        if isinstance(value, (int, list)):
            return value if isinstance(value, list) else [value]
        return [int(part) for part in str(value).replace(" ", "").split(",") if part]

    @field_validator("log_chat_id", "privacy_policy_url", "stripe_secret_key", "stripe_webhook_secret", mode="before")
    @classmethod
    def _empty_is_none(cls, value):
        return None if value == "" else value

    @field_validator("stars_price", "renewal_stars_price", mode="before")
    @classmethod
    def _empty_is_zero(cls, value):
        return 0 if value == "" else value

    @model_validator(mode="after")
    def _check_provider(self):
        if self.payment_provider == "stars" and self.stars_price <= 0:
            raise ValueError("STARS_PRICE must be > 0 when PAYMENT_PROVIDER=stars")
        if self.payment_provider == "stars" and self.renewal_stars_price <= 0:
            raise ValueError("RENEWAL_STARS_PRICE must be > 0 when PAYMENT_PROVIDER=stars")
        if self.payment_provider == "stripe" and not (self.stripe_secret_key and self.stripe_webhook_secret):
            raise ValueError("STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET are required when PAYMENT_PROVIDER=stripe")
        return self

    @property
    def access_days(self) -> int:
        # The 7 gift days are always part of the purchase, there is no free trial
        return self.paid_days + self.gift_days

    @property
    def base_price(self) -> int:
        """Price in the provider's unit: crowns for Stripe and test mode, Stars for Telegram."""
        return self.stars_price if self.payment_provider == "stars" else self.price_czk

    @property
    def renewal_price(self) -> int:
        return self.renewal_stars_price if self.payment_provider == "stars" else self.renewal_price_czk

    @property
    def currency(self) -> str:
        return "XTR" if self.payment_provider == "stars" else "CZK"
