"""How demo accounts are recognised. Kept tiny so schemas can import it without pulling in the models.

Demo accounts use a reserved address: `.invalid` is guaranteed never to exist (RFC 6761), and the
registration form refuses it, so nobody can make an ordinary account look like (or be purged as) a demo.
"""

DEMO_EMAIL_DOMAIN = "demo.ankur.invalid"


def is_demo_email(email: str) -> bool:
    return (email or "").strip().lower().endswith("@" + DEMO_EMAIL_DOMAIN)
