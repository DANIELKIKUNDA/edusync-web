"""Create the very first Manager Système (command) and say whether the installation is still open (query).

The token and loopback rules stay at the HTTP edge (they depend on the request); the order below is the security
contract: lock first, then re-check inside the lock, so two concurrent requests can never both succeed."""
from __future__ import annotations

from dataclasses import dataclass

from edusync.modules.setup.ports.first_setup import FirstSetupDesk


class AlreadyInitialised(Exception):
    pass


class EmailTaken(Exception):
    pass


class ManagerRoleMissing(Exception):
    pass


@dataclass(frozen=True)
class CreateFirstManager:
    email: str
    full_name: str
    password_hash: str


def setup_completed(desk: FirstSetupDesk) -> bool:
    return desk.completed()


def create_first_manager(desk: FirstSetupDesk, command: CreateFirstManager) -> None:
    desk.lock()
    if desk.completed():
        raise AlreadyInitialised()
    if desk.email_taken(command.email):
        raise EmailTaken()
    role = desk.manager_role()
    if role is None:
        raise ManagerRoleMissing()
    desk.create_first_manager(email=command.email, full_name=command.full_name, password_hash=command.password_hash, role_id=role)
