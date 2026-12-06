"""Grant or remove the tutor role (operator only; audit S1).

Sign-ups are always learners: the API never lets a caller choose a role. A tutor can share
courses, so the role is given out deliberately by someone with database access:

    cd backend
    uv run python -m scripts.set_role someone@example.com tutor
    uv run python -m scripts.set_role someone@example.com learner

Uses DATABASE_URL like the app (for a hosted database, run it with that environment). Prints
only the email and the role change; nothing else about the account.
"""

import argparse
import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models import User
from app.models.enums import Role


async def set_role(email: str, role: Role) -> str:
    async with SessionLocal() as session:
        user = await session.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            return f"No account with the email {email!r}."
        before = user.role
        user.role = role
        await session.commit()
        return f"{user.email}: {before} → {role}"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("email")
    parser.add_argument("role", choices=[r.value for r in Role])
    args = parser.parse_args(argv)

    async def run() -> str:
        try:
            return await set_role(args.email, Role(args.role))
        finally:
            await engine.dispose()

    print(asyncio.run(run()))


if __name__ == "__main__":
    main()
