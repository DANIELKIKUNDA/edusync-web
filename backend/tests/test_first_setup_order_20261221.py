"""First installation (1.25.16): the command takes the lock BEFORE re-checking, and refuses in the owner's words."""
import pytest

from edusync.modules.setup.application.first_manager import (AlreadyInitialised, CreateFirstManager, EmailTaken,
                                                              ManagerRoleMissing, create_first_manager)


class Desk:
    def __init__(self, *, done=False, taken=False, role="R"):
        self.done, self.taken, self.role, self.calls = done, taken, role, []
    def lock(self): self.calls.append("lock")
    def completed(self): self.calls.append("completed"); return self.done
    def email_taken(self, email): self.calls.append("email"); return self.taken
    def manager_role(self): self.calls.append("role"); return self.role
    def create_first_manager(self, **k): self.calls.append(("create", k["email"], k["role_id"]))


CMD = CreateFirstManager(email="a@b.cd", full_name="Chef", password_hash="h")


def test_lock_comes_first_then_checks_then_creation():
    d = Desk(); create_first_manager(d, CMD)
    assert d.calls == ["lock", "completed", "email", "role", ("create", "a@b.cd", "R")]


@pytest.mark.parametrize("desk,error", [(Desk(done=True), AlreadyInitialised), (Desk(taken=True), EmailTaken), (Desk(role=None), ManagerRoleMissing)])
def test_each_refusal_creates_nothing(desk, error):
    with pytest.raises(error):
        create_first_manager(desk, CMD)
    assert desk.calls[0] == "lock" and not any(isinstance(c, tuple) for c in desk.calls)
