"""
Warmup email content pool.

Spam filters penalize identical, templated, link-heavy, ALL-CAPS,
or promo-word-heavy content. Warmup emails should look like normal
1-to-1 human correspondence: short, plain-text-leaning, varied,
no tracking pixels, no shouty subject lines, minimal/no links.
"""
import random

SUBJECTS = [
    "Quick question",
    "Following up",
    "Notes from earlier",
    "Circling back on this",
    "One more thing",
    "Update on our side",
    "Thoughts?",
    "Checking in",
    "Small update",
    "Re: our conversation",
]

BODY_SNIPPETS = [
    "Hope you're doing well. Wanted to check in and see how things are going on your end.",
    "Just a quick note — nothing urgent, but wanted to keep this thread moving.",
    "Following up on where we left things. Let me know if you had a chance to look.",
    "Sharing a quick update from our side. Happy to jump on a call if useful.",
    "Wanted to close the loop on this before the week wraps up.",
    "No action needed here, just keeping you posted on progress.",
    "Let me know your thoughts whenever you get a moment — no rush.",
    "Wanted to make sure this didn't slip through the cracks.",
]

SIGNOFFS = [
    "Best,\n{name}",
    "Thanks,\n{name}",
    "Talk soon,\n{name}",
    "Cheers,\n{name}",
    "Regards,\n{name}",
]


def random_subject() -> str:
    return random.choice(SUBJECTS)


def random_body(sender_name: str, recipient_hint: str = "") -> str:
    opener = random.choice(BODY_SNIPPETS)
    signoff = random.choice(SIGNOFFS).format(name=sender_name)
    greeting = f"Hi{(' ' + recipient_hint) if recipient_hint else ''},"
    return f"{greeting}\n\n{opener}\n\n{signoff}"
