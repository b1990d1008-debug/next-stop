import secrets

ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"  # 去掉了 0 1 i l o，手抄不容易错


def new_id(prefix: str = "", length: int = 7) -> str:
    return prefix + "".join(secrets.choice(ALPHABET) for _ in range(length))
