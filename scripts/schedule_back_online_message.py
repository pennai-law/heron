"""One-shot: schedule a post-exam "back online" announcement.

Template. Edit CHANNEL_NAME, POST_AT, and MESSAGE below, then run once.
To cancel, use the scheduled_message_id printed at the end with
client.chat_deleteScheduledMessage(channel=..., scheduled_message_id=...).
"""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

load_dotenv()

SLACK_BOT_TOKEN = os.environ["SLACK_BOT_TOKEN"]
CHANNEL_NAME = "your-channel-name"  # EDIT: channel the bot belongs to (no leading #)
POST_AT = datetime(2030, 1, 1, 17, 30, tzinfo=ZoneInfo("America/New_York"))  # EDIT: target date/time (ET)

MESSAGE = """:wave: *Hi everyone — your course assistant, back online.*

The exam is behind you — congratulations on finishing.

A few things:

• I'm sticking around in this channel as a resource for course questions. Just `@`-mention me right here.

• I won't be discussing specific exam questions or answers.

• Watch this space for results and any review materials from the instructor.

Thanks for a great semester."""


def main() -> int:
    client = WebClient(token=SLACK_BOT_TOKEN)

    post_at_unix = int(POST_AT.timestamp())
    now = datetime.now(tz=ZoneInfo("America/New_York"))
    if post_at_unix <= int(now.timestamp()):
        print(f"ERROR: post_at is in the past ({POST_AT.isoformat()}); current ET is {now.isoformat()}",
              file=sys.stderr)
        return 1

    channel_arg = f"#{CHANNEL_NAME}"
    print(f"Scheduling to {channel_arg} for {POST_AT.isoformat()} (unix {post_at_unix})...")
    try:
        resp = client.chat_scheduleMessage(
            channel=channel_arg,
            post_at=post_at_unix,
            text=MESSAGE,
        )
    except SlackApiError as e:
        print(f"Slack API error: {e.response['error']}", file=sys.stderr)
        print(f"Full response: {e.response}", file=sys.stderr)
        return 1

    sm_id = resp["scheduled_message_id"]
    channel_id = resp.get("channel", channel_arg)
    print()
    print("Scheduled.")
    print(f"  scheduled_message_id: {sm_id}")
    print(f"  channel:              {channel_id} (#{CHANNEL_NAME})")
    print(f"  post_at:              {POST_AT.isoformat()}")
    print()
    print("To cancel before it posts:")
    print(f"  python -c \"import os; from dotenv import load_dotenv; load_dotenv(); "
          f"from slack_sdk import WebClient; "
          f"WebClient(token=os.environ['SLACK_BOT_TOKEN']).chat_deleteScheduledMessage("
          f"channel='{channel_id}', scheduled_message_id='{sm_id}')\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
