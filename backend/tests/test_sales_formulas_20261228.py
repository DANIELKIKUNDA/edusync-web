"""The formulas a school may buy (owner, 2026-12-28)."""
import pytest

from edusync.modules.school_modules.domain.catalog import PARENTS, ModuleRuleError, formula, modules_at_creation


@pytest.mark.parametrize("finance,pedagogy,parents,name", [
    (True, False, False, "Finance"), (False, True, False, "Pédagogie"), (True, True, False, "Finance + Pédagogie"),
    (True, False, True, "Finance + Portail parents"), (False, True, True, "Pédagogie + Portail parents"), (True, True, True, "Système complet")])
def test_every_formula_is_given_at_the_creation_and_named(finance, pedagogy, parents, name):
    given, _ = modules_at_creation(finance=finance, pedagogy=pedagogy, parents=parents)
    assert (PARENTS in given) is parents and formula(set(given)) == name


def test_the_parents_portal_is_never_sold_alone_nor_given_unasked():
    with pytest.raises(ModuleRuleError, match="au moins un module"):
        modules_at_creation(finance=False, pedagogy=False, parents=True)
    assert PARENTS not in modules_at_creation(finance=True, pedagogy=True)[0]
