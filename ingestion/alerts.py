from __future__ import annotations

import os

import httpx

# Values of price_alerts.channel and which outlets each one uses.
_CHANNEL_OUTLETS = {
    "all": ("slack", "telegram"),
    "slack": ("slack",),
    "telegram": ("telegram",),
    "email": ("slack", "telegram"),  # no email sender yet; fall back to the configured chat outlets
}


async def send_message(text: str, channel: str = "all") -> dict[str, bool]:
    """Post plain text to the Slack webhook and/or Telegram chat configured in the environment."""
    outlets = _CHANNEL_OUTLETS.get((channel or "all").lower(), _CHANNEL_OUTLETS["all"])
    results = {"slack": False, "telegram": False}

    slack_url = os.getenv("SLACK_WEBHOOK_URL", "").strip()
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    async with httpx.AsyncClient(timeout=10.0) as client:
        if slack_url and "slack" in outlets:
            try:
                resp = await client.post(slack_url, json={"text": text})
                results["slack"] = 200 <= resp.status_code < 300
            except httpx.HTTPError:
                results["slack"] = False

        if tg_token and tg_chat_id and "telegram" in outlets:
            try:
                resp = await client.post(
                    f"https://api.telegram.org/bot{tg_token}/sendMessage",
                    json={"chat_id": tg_chat_id, "text": text},
                )
                results["telegram"] = 200 <= resp.status_code < 300
            except httpx.HTTPError:
                results["telegram"] = False

    return results


async def send_alert(title: str, message: str, channel: str = "all") -> dict[str, bool]:
    return await send_message(f"[SmartFare Alert] {title}\n{message}", channel)
