import os

DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()

BOT_PREFIX = "$"
BOT_NAME = "Nova Ticket"
BOT_VERSION = "1.0.0"

TICKET_CATEGORY_NAME = "🎫 Tickets"
TRANSCRIPTS_CHANNEL_NAME = "ticket-transcripts"
LOG_CHANNEL_NAME = "ticket-logs"

TICKET_CATEGORIES = {
    "general": {
        "label": "General Support",
        "emoji": "🛡️",
        "description": "General help and questions",
        "color": 0x5865F2,
    },
    "billing": {
        "label": "Billing",
        "emoji": "💳",
        "description": "Payment and subscription issues",
        "color": 0x57F287,
    },
    "technical": {
        "label": "Technical",
        "emoji": "🔧",
        "description": "Bugs, errors, and technical problems",
        "color": 0xFEE75C,
    },
    "report": {
        "label": "Report",
        "emoji": "🚨",
        "description": "Report a user or rule violation",
        "color": 0xED4245,
    },
}

STAFF_ROLE_NAME = "Support Staff"
MAX_TICKETS_PER_USER = 3
AUTO_CLOSE_HOURS = 48
